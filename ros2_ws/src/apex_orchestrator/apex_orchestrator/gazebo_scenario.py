"""Drive one Room 101 scenario in Gazebo + Nav2 and record what happened.

    ros2 run apex_orchestrator gazebo_scenario --ros-args -p scenario:=blocked_top -p out_dir:=/tmp/gz_runs

Run it next to ``sim.launch.py scenario:=<same>`` and ``apex.launch.py receipt_mode:=auto`` (the
script ``tools/run_gazebo_scenarios.sh`` starts all three for every scenario). It plays the
station: submits the scenario's orders, then records

* every job event (``/apex/job_events``) and the robot pose the orchestrator uses (AMCL via the
  Nav2 adapter, ``/apex/job_status``) at 2 Hz,
* the ground-truth-free **stop gap**: whenever the robot stands still for 1 s with a scenario
  obstacle (``maps/apex_lab/scenarios.yaml``) within 1 m, the distance from its body (radius 0.19 m)
  to the obstacle box,
* the person scenario: a 0.4 m box is moved across the right edge in front of the robot through
  Gazebo's ``set_pose`` service while it drives to Station 3,

and writes ``<out_dir>/<scenario>.json`` (result, events, trajectory). It ends when every order is
done and the robot is docked and charging, on a fault, or after ``timeout_s``.
"""

from __future__ import annotations

import json
import math
import subprocess
import time
from pathlib import Path

import rclpy
import yaml
from rclpy.node import Node

from apex_bringup.paths import share_dir
from apex_interfaces.msg import JobEvent, JobStatus, OrderLine
from apex_interfaces.srv import SubmitJob

ORDERS = {"normal": ["station_1", "station_2", "station_3"], "obstacle": ["station_2"],
          "blocked_top": ["station_2"], "blocked_bottom": ["station_1"], "blocked_both": ["station_2"],
          "blocked_spur": ["station_2"], "stop_distance": ["station_1"], "person": ["station_3"]}
EXPECT_FAULT = {"blocked_both": "NAV_BLOCKED"}
ROBOT_R = 0.19
WORLD = "apex_room101"


def box_gap(x: float, y: float, b: dict) -> float:
    (cx, cy), (sx, sy) = b["center"], b["size"][:2]
    dx = max(cx - sx / 2 - x, 0.0, x - cx - sx / 2)
    dy = max(cy - sy / 2 - y, 0.0, y - cy - sy / 2)
    return math.hypot(dx, dy) - ROBOT_R


class GazeboScenario(Node):
    def __init__(self) -> None:
        super().__init__("apex_gazebo_scenario")
        self.scenario = self.declare_parameter("scenario", "normal").value
        self.out_dir = Path(self.declare_parameter("out_dir", "/tmp/apex_gz_runs").value)
        self.timeout_s = float(self.declare_parameter("timeout_s", 2400.0).value)
        raw = yaml.safe_load((share_dir() / "maps" / "apex_lab" / "scenarios.yaml").read_text())
        names = raw["scenarios"].get(self.scenario if self.scenario != "person" else "normal", []) or []
        self.obstacles = {n: raw["obstacles"][n] for n in names}
        self.status: JobStatus | None = None
        self.events: list[dict] = []
        self.traj: list[dict] = []
        self.stops: list[dict] = []
        self._still_since = None
        self._last = None
        self.person = None
        self.create_subscription(JobStatus, "/apex/job_status", self._on_status, 10)
        self.create_subscription(JobEvent, "/apex/job_events", self._on_event, 100)
        self.submit = self.create_client(SubmitJob, "/apex/submit_job")
        self.t0 = time.monotonic()

    # ------------------------------------------------------------------ callbacks
    def _sim_t(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def _on_status(self, m: JobStatus) -> None:
        self.status = m
        t = self._sim_t()
        self.traj.append({"t": round(t, 2), "x": round(m.robot_x, 3), "y": round(m.robot_y, 3),
                          "yaw": round(m.robot_yaw, 3), "step": m.step, "counted": m.parts_counted,
                          "route": [list(p) for p in zip(m.route_xy[::2], m.route_xy[1::2])],
                          "person": list(self.person) if self.person else None})
        # stop detection: still for >= 1 s near an obstacle
        if self._last is not None:
            moved = math.hypot(m.robot_x - self._last[0], m.robot_y - self._last[1])
            if moved < 0.01 and m.step.startswith("NAV_TO"):
                self._still_since = self._still_since or t
            else:
                self._still_since = None
        self._last = (m.robot_x, m.robot_y)
        obs = dict(self.obstacles)
        if self.person:
            obs["person"] = {"center": list(self.person), "size": [0.4, 0.4, 1.7]}
        if self._still_since is not None and t - self._still_since >= 1.0:
            gaps = {n: box_gap(m.robot_x, m.robot_y, b) for n, b in obs.items()}
            near = {n: g for n, g in gaps.items() if g < 1.0}
            if near and (not self.stops or t - self.stops[-1]["t"] > 5.0):
                n, g = min(near.items(), key=lambda kv: kv[1])
                self.stops.append({"t": round(t, 1), "obstacle": n, "gap_m": round(g, 3),
                                   "x": round(m.robot_x, 3), "y": round(m.robot_y, 3)})
                self.get_logger().info(f"stopped {g:.3f} m from {n}")
        if self.scenario == "person":
            self._move_person(m, t)

    def _on_event(self, m: JobEvent) -> None:
        self.events.append({"t": round(self._sim_t(), 2), "kind": m.kind, "job": m.job_id,
                            "data": json.loads(m.data_json or "{}")})
        self.get_logger().info(f"{m.kind:<20} job={m.job_id} {m.data_json}")

    # ------------------------------------------------------------------ person
    def _move_person(self, m: JobStatus, t: float) -> None:
        if self.person is None:
            if m.step == "NAV_TO_STATION" and abs(m.robot_x - 17.8) < 0.15 and 3.9 < m.robot_y < 4.4:
                self._p_t0, self._p_y = t, m.robot_y + 0.9
                self.person = (18.6, self._p_y)
                self._spawn_person()
            return
        px = 18.6 - (t - self._p_t0) * 0.5
        if px < 16.6:
            px = 16.6
        self.person = (px, self._p_y)
        self._gz(f"/world/{WORLD}/set_pose", "gz.msgs.Pose", "gz.msgs.Boolean",
                 f'name: "person", position: {{x: {px}, y: {self._p_y}, z: 0.85}}')

    def _spawn_person(self) -> None:
        sdf = ('<sdf version="1.8"><model name="person"><static>true</static><link name="l">'
               '<collision name="c"><geometry><box><size>0.4 0.4 1.7</size></box></geometry></collision>'
               '<visual name="v"><geometry><box><size>0.4 0.4 1.7</size></box></geometry>'
               '<material><ambient>0.55 0.27 0.68 1</ambient><diffuse>0.55 0.27 0.68 1</diffuse></material>'
               '</visual></link></model></sdf>')
        x, y = self.person
        self._gz(f"/world/{WORLD}/create", "gz.msgs.EntityFactory", "gz.msgs.Boolean",
                 f'sdf: {json.dumps(sdf)}, pose: {{position: {{x: {x}, y: {y}, z: 0.85}}}}')

    def _gz(self, service: str, req: str, rep: str, data: str) -> None:
        subprocess.Popen(["gz", "service", "-s", service, "--reqtype", req, "--reptype", rep, "--timeout", "500",
                          "--req", data], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ------------------------------------------------------------------ run
    def run(self) -> int:
        while rclpy.ok() and (self.status is None or self.status.step == "STARTING"):
            rclpy.spin_once(self, timeout_sec=0.5)
            if time.monotonic() - self.t0 > 600:
                self.get_logger().error("orchestrator never became ready")
                return self._finish("not_ready")
        if not self.submit.wait_for_service(timeout_sec=30):
            return self._finish("no_submit_service")
        for i, dest in enumerate(ORDERS[self.scenario], 1):
            fut = self.submit.call_async(SubmitJob.Request(order_id=i, destination=dest, lines=[
                OrderLine(part_number="P-1001", part_code=10, quantity=1)]))
            rclpy.spin_until_future_complete(self, fut, timeout_sec=10)
            self.get_logger().info(f"order {i} -> {dest}: {fut.result()}")
        n = len(ORDERS[self.scenario])
        while rclpy.ok() and time.monotonic() - self.t0 < self.timeout_s:
            rclpy.spin_once(self, timeout_sec=0.2)
            kinds = [e["kind"] for e in self.events]
            if "fault" in kinds:
                return self._finish("fault")
            if kinds.count("job_done") >= n and "charging" in kinds[max(i for i, k in enumerate(kinds)
                                                                        if k == "job_done"):]:
                return self._finish("done")
        return self._finish("timeout")

    def _finish(self, why: str) -> int:
        kinds = [e["kind"] for e in self.events]
        fault = next((e["data"].get("code") for e in self.events if e["kind"] == "fault"), "")
        n = len(ORDERS[self.scenario])
        result = {"scenario": self.scenario, "ended": why, "wall_s": round(time.monotonic() - self.t0, 1),
                  "sim_s": round(self.traj[-1]["t"] - self.traj[0]["t"], 1) if self.traj else 0.0,
                  "delivered": kinds.count("job_done"), "reroutes": kinds.count("rerouting"),
                  "auto_receipts": kinds.count("receipt_auto"), "charging_checked": "charging" in kinds,
                  "fault": fault, "stops": self.stops,
                  "routes": [e["data"].get("direction") for e in self.events if e["kind"] == "route"],
                  "blocked": [e["data"].get("blocked_edges") for e in self.events if e["kind"] == "direction_blocked"]}
        exp = EXPECT_FAULT.get(self.scenario)
        if exp:
            ok = fault == exp
        elif self.scenario == "blocked_spur":
            ok = fault == "NAV_BLOCKED" or (result["delivered"] == n and result["charging_checked"])
        else:
            ok = why == "done" and result["delivered"] == n
        if self.scenario == "person":
            ok = ok and result["reroutes"] == 0
        if self.scenario == "stop_distance":
            gaps = [s["gap_m"] for s in self.stops if s["obstacle"] == "wall_test"]
            ok = ok and bool(gaps)
        result["pass"] = bool(ok)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / f"{self.scenario}.json").write_text(json.dumps(
            {"result": result, "events": self.events, "trajectory": self.traj}, indent=1))
        self.get_logger().info(f"RESULT {json.dumps(result)}")
        return 0 if ok else 1


def main() -> None:
    rclpy.init()
    node = GazeboScenario()
    try:
        code = node.run()
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
    raise SystemExit(code)


if __name__ == "__main__":
    main()
