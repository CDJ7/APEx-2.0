"""NavPort implementation on the real Nav2 / TurtleBot 4 stack (TurtleBot4Navigator).

TurtleBot4Navigator's ``startToPose`` / ``startThroughPoses`` / ``dock`` / ``undock`` block
until done, so this adapter uses only the non-blocking calls (``goThroughPoses``,
``goToPose``, ``isTaskComplete``, ``getResult``, ``cancelTask``, ``dock_send_goal``,
``undock_send_goal``) and runs them on ONE worker thread that owns the navigator node.
The job machine only enqueues commands and reads cached state, so a slow Nav2 call never
stalls the 10 Hz job loop (heartbeats keep flowing to the PLC).

Before every goal the worker waits (up to ``loc_wait_s``) until AMCL's ``map -> odom`` is fresh again
(:mod:`apex_orchestrator.localization_watch`): right after an undock the lidar is only just restarting
(TurtleBot 4 power saver) and a goal sent then fails at once (real robot, 2026-12-01).

Needs ROS 2 Jazzy with turtlebot4_navigation, nav2_simple_commander and irobot_create_msgs.
"""

from __future__ import annotations

import math
import queue
import threading
import time
from typing import Any

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid
from nav2_simple_commander.robot_navigator import TaskResult
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import BatteryState
from tf2_msgs.msg import TFMessage
from turtlebot4_navigation.turtlebot4_navigator import TurtleBot4Navigator

from apex_orchestrator.job_machine import NavStatus
from apex_orchestrator.localization_watch import LocalizationWatch

Pose = tuple[float, float, float]


class Nav2Adapter:
    """Thread-safe NavPort over TurtleBot4Navigator."""

    def __init__(self, namespace: str = "", initial_pose: Pose | None = None, logger: Any = None,
                 loc_wait_s: float = 15.0, map_frame: str = "map", odom_frame: str = "odom"):
        self._log = logger
        self._loc = LocalizationWatch()
        self._loc_wait_s = loc_wait_s
        self._map_frame, self._odom_frame = map_frame, odom_frame
        self._nav = TurtleBot4Navigator(namespace=namespace)
        self._nav.create_subscription(PoseWithCovarianceStamped, "amcl_pose", self._on_pose, 10)
        self._nav.create_subscription(BatteryState, "battery_state", self._on_battery, qos_profile_sensor_data)
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self._nav.create_subscription(OccupancyGrid, "global_costmap/costmap", self._on_costmap, latched)
        self._nav.create_subscription(TFMessage, "tf", self._on_tf,
                                      QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE))
        self._costmap: OccupancyGrid | None = None
        self._lock = threading.Lock()
        self._pose: Pose = initial_pose or (0.0, 0.0, 0.0)
        self._battery = 100.0
        self._charging = False
        self._status = NavStatus.IDLE
        self._task = ""                       # "nav" | "dock" | "undock" | ""
        self._ready = False
        self._initial_pose = initial_pose
        self._cmds: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="nav2_adapter", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ NavPort (job machine thread)
    def pose(self) -> Pose:
        with self._lock:
            return self._pose

    def battery_pct(self) -> float:
        with self._lock:
            return self._battery

    def is_docked(self) -> bool:
        return bool(self._nav.is_docked)      # updated by the navigator's dock_status subscription

    def ready(self) -> bool:
        return self._ready

    def start_route(self, waypoints: list[tuple[float, float]], goal: Pose) -> None:
        self._submit("route", (list(waypoints), goal))

    def start_final_approach(self, goal: Pose) -> None:
        self._submit("pose", goal)

    def start_undock(self) -> None:
        self._submit("undock", None)

    def start_dock(self) -> None:
        self._submit("dock", None)

    def status(self) -> NavStatus:
        with self._lock:
            return self._status

    def cancel(self) -> None:
        with self._lock:
            self._status = NavStatus.IDLE
        self._cmds.put(("cancel", None))

    def shutdown(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        self._nav.destroy_node()

    # ------------------------------------------------------------------ internals
    def _submit(self, kind: str, arg: Any) -> None:
        with self._lock:
            self._status = NavStatus.RUNNING      # visible immediately; never a stale SUCCEEDED
        self._cmds.put((kind, arg))

    def _set(self, st: NavStatus) -> None:
        with self._lock:
            self._status = st

    def _on_pose(self, msg: PoseWithCovarianceStamped) -> None:
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        with self._lock:
            self._pose = (p.x, p.y, yaw)

    def _on_tf(self, msg: TFMessage) -> None:
        for t in msg.transforms:
            if t.child_frame_id == self._odom_frame and t.header.frame_id == self._map_frame:
                self._loc.update()                 # AMCL processed a scan

    def _await_localization(self) -> bool | None:
        """Worker thread, before a goal: wait until AMCL's map -> odom is fresh.

        True = fresh (at once in normal driving), False = still stale after ``loc_wait_s`` (the goal is sent
        anyway and Nav2 decides; the log says why it may fail), None = a newer command arrived meanwhile
        (cancel / replacement) - drop this one."""
        if self._loc.is_fresh():
            return True
        age = self._loc.age()
        self._log_info("waiting for fresh localisation before the goal (AMCL map->odom "
                       + ("never seen" if age is None else f"{age:.1f} s old") + "; lidar starting?)")
        mark, start = self._loc.mark(), time.monotonic()
        while not self._stop.is_set() and rclpy.ok():
            rclpy.spin_once(self._nav, timeout_sec=0.1)
            if self._loc.settled_since(mark):
                self._log_info(f"localisation fresh after {time.monotonic() - start:.1f} s - sending the goal")
                return True
            if not self._cmds.empty():
                return None
            if time.monotonic() - start > self._loc_wait_s:
                self._log_warn(f"no fresh localisation (AMCL map->odom) for {self._loc_wait_s:.0f} s - "
                               "sending the goal anyway; check /scan (lidar on?) and AMCL")
                return False
        return None

    def _on_battery(self, msg: BatteryState) -> None:
        with self._lock:
            if not math.isnan(msg.percentage):
                self._battery = float(msg.percentage) * 100.0
            # charging: the power supply says so, or current flows into the battery (BatteryState: + = charging)
            self._charging = (msg.power_supply_status in (BatteryState.POWER_SUPPLY_STATUS_CHARGING,
                                                          BatteryState.POWER_SUPPLY_STATUS_FULL)
                              or (not math.isnan(msg.current) and msg.current > 0.05))

    def is_charging(self) -> bool:
        """True while the dock is charging the battery (checked after every docking)."""
        with self._lock:
            return bool(self._charging) and self.is_docked()

    def _on_costmap(self, msg: OccupancyGrid) -> None:
        with self._lock:
            self._costmap = msg

    def obstacle_on_route(self, points: list[tuple[float, float]], skip_m: float = 0.30,
                          step_m: float = 0.05) -> tuple[float, float] | None:
        """First point along the polyline (from the robot) where the global costmap says the robot's
        centre cannot be: lethal or inscribed (OccupancyGrid 99 / 100). The first ``skip_m`` are skipped
        (the robot's own surroundings). None = the route looks free, or no costmap yet."""
        with self._lock:
            cm = self._costmap
        if cm is None or len(points) < 2:
            return None
        info = cm.info
        res, w, h = info.resolution, info.width, info.height
        ox, oy = info.origin.position.x, info.origin.position.y
        data = cm.data
        walked = 0.0
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            seg = math.hypot(bx - ax, by - ay)
            n = max(1, int(seg / step_m))
            for i in range(n + 1):
                d = walked + seg * i / n
                if d < skip_m:
                    continue
                x, y = ax + (bx - ax) * i / n, ay + (by - ay) * i / n
                cx, cy = int((x - ox) / res), int((y - oy) / res)
                if 0 <= cx < w and 0 <= cy < h and data[cy * w + cx] >= 99:
                    return (x, y)
            walked += seg
        return None

    def _stamped(self, x: float, y: float, yaw: float):
        return self._nav.getPoseStamped([x, y], math.degrees(yaw))

    def _route_poses(self, waypoints: list[tuple[float, float]], goal: Pose) -> list:
        pts = list(waypoints)
        poses = []
        for i, (x, y) in enumerate(pts):
            nx, ny = pts[i + 1] if i + 1 < len(pts) else goal[:2]
            poses.append(self._stamped(x, y, math.atan2(ny - y, nx - x)))
        poses.append(self._stamped(*goal))
        return poses

    def _run(self) -> None:
        self._wait_for_localization()
        if self._stop.is_set():
            return
        self._nav._waitForNodeToActivate("bt_navigator")
        self._ready = True
        while not self._stop.is_set() and rclpy.ok():
            try:
                kind, arg = self._cmds.get_nowait()
                self._execute(kind, arg)
            except queue.Empty:
                pass
            self._poll()

    def _wait_for_localization(self, republish_s: float = 2.0) -> None:
        """AMCL active, then the initial pose (the dock) until AMCL answers with amcl_pose.

        Replaces ``waitUntilNav2Active()``: its initial-pose wait re-publishes every time ``spin_once``
        returns, which was ~500 times a second while AMCL had no odom / scan yet (dry run of
        robot.launch.py without a robot, 2026-11-30: 25 000 initial poses in 50 s). Here it is every
        ``republish_s`` seconds."""
        self._nav._waitForNodeToActivate("amcl")
        last = -math.inf
        while not self._nav.initial_pose_received and not self._stop.is_set() and rclpy.ok():
            now = time.monotonic()
            if self._initial_pose is not None and now - last >= republish_s:
                self._nav.setInitialPose(self._stamped(*self._initial_pose))
                last = now
            rclpy.spin_once(self._nav, timeout_sec=0.2)
            time.sleep(0.05)

    def _execute(self, kind: str, arg: Any) -> None:
        nav = self._nav
        if kind == "cancel":
            if self._task == "nav":
                nav.cancelTask()
            # Create3 dock/undock actions are short; they are allowed to finish.
            self._task = ""
            return
        if self._task == "nav":
            nav.cancelTask()                       # a new command replaces the running one
        self._task = ""
        ok = True
        if kind in ("route", "pose") and self._await_localization() is None:
            return                                 # superseded while waiting; the next command decides
        if kind == "route":
            waypoints, goal = arg
            poses = self._route_poses(waypoints, goal)
            ok = self._send_with_retry(lambda: nav.goThroughPoses(poses))
            self._task = "nav"
        elif kind == "pose":
            pose = self._stamped(*arg)
            ok = self._send_with_retry(lambda: nav.goToPose(pose))
            self._task = "nav"
        elif kind == "undock":
            nav.undock_result_future = None
            nav.undock_send_goal()
            ok = nav.undock_result_future is not None
            self._task = "undock"
        elif kind == "dock":
            nav.dock_result_future = None
            nav.dock_send_goal()
            ok = nav.dock_result_future is not None
            self._task = "dock"
        if not ok:
            self._task = ""
            self._set(NavStatus.FAILED)

    def _send_with_retry(self, send: Any, tries: int = 4, wait_s: float = 0.5) -> bool:
        """Send a Nav2 goal; a rejected goal is re-sent a few times. bt_navigator can reject a goal that
        arrives while the cancel of the previous one is still being processed - a reroute cancels and
        re-sends at once. Without the retry that rejection looked like a failed (blocked) route (Gazebo
        2026-11-30: "failed" 0.1 s after every reroute)."""
        for i in range(tries):
            if send():
                return True
            if i + 1 < tries:
                self._log_warn(f"Nav2 rejected the goal, re-sending ({i + 1}/{tries - 1})")
                time.sleep(wait_s)
        return False

    def _log_info(self, msg: str) -> None:
        if self._log is not None:
            self._log.info(msg)

    def _log_warn(self, msg: str) -> None:
        if self._log is not None:
            self._log.warning(msg)

    def _poll(self) -> None:
        nav = self._nav
        if self._task == "nav":
            if nav.isTaskComplete():
                res = nav.getResult()
                self._task = ""
                self._set(NavStatus.SUCCEEDED if res == TaskResult.SUCCEEDED else NavStatus.FAILED)
            return
        fut = nav.undock_result_future if self._task == "undock" else (
            nav.dock_result_future if self._task == "dock" else None)
        if fut is not None:
            rclpy.spin_until_future_complete(nav, fut, timeout_sec=0.1)
            if fut.done():
                st = fut.result().status if fut.result() else GoalStatus.STATUS_UNKNOWN
                self._task = ""
                self._set(NavStatus.SUCCEEDED if st == GoalStatus.STATUS_SUCCEEDED else NavStatus.FAILED)
            return
        rclpy.spin_once(nav, timeout_sec=0.1)      # keep pose / battery / dock status fresh
