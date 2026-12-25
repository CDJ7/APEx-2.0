"""ROS 2 node ``apex_orchestrator``: runs the job state machine at 10 Hz.

Inputs / outputs
    /apex/plc/tags          (sub, std_msgs/String JSON)    PLC tags from apex_plc_bridge
    /apex/plc/write_tag     (client, apex_interfaces/WriteTag)  the ONLY way this node writes the PLC
    /apex/job_status        (pub, JobStatus, 2 Hz)
    /apex/job_events        (pub, JobEvent)                 every state-machine event
    /apex/submit_job, /apex/confirm_receipt, /apex/confirm_return,
    /apex/resolve_shortfall, /apex/operator                 (services, apex_interfaces)

Navigation backends (parameter ``nav_backend``)
    nav2       TurtleBot 4 + Nav2 (Gazebo or the real robot) through :class:`Nav2Adapter`
    kinematic  the headless stand-in (no Gazebo, no Nav2) - checks the ROS wiring anywhere

Tilt tray (parameter ``tilt_backend``)
    ros        the ``tilt_platform`` node (on the robot, or simulated on the station PC)
    inprocess  simulated tray inside this node (with ``nav_backend:=kinematic``)
    none       no tray: damaged parts are returned with the manual operator step

Job IDs start above the PLC's last ``Job_ID``/``Job_Ack`` so a restarted orchestrator can
never be "acknowledged" by a stale Job_Ack from before the restart.
"""

from __future__ import annotations

import json
import time
from typing import Any

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from apex_interfaces.msg import JobEvent, JobStatus
from apex_interfaces.srv import ConfirmReceipt, ConfirmReturn, Operator, ResolveShortfall, SubmitJob, WriteTag
from apex_bringup.lab_model import LabModel
from apex_bringup.paths import config_file
from apex_orchestrator.config import load_job_config
from apex_orchestrator.job_machine import Job, JobMachine, OrderLine
from apex_orchestrator.site_setup import load_site
from apex_orchestrator.sim_nav import KinematicNav


class RosPlcPort:
    """PlcPort over the bridge: cached tag reads, asynchronous allow-listed writes."""

    def __init__(self, node: Node, stale_s: float = 1.5):
        self.node = node
        self.stale_s = stale_s
        self.tags: dict[str, Any] = {}
        self.connected = False
        self.last_rx = 0.0
        node.create_subscription(String, "/apex/plc/tags", self._on_tags, 10)
        self.cli = node.create_client(WriteTag, "/apex/plc/write_tag")

    def _on_tags(self, msg: String) -> None:
        data = json.loads(msg.data)
        self.connected = bool(data.get("connected"))
        if self.connected:
            self.tags = data.get("tags", {})
            self.last_rx = time.monotonic()

    def have_tags(self) -> bool:
        return bool(self.tags)

    def read_all(self) -> dict[str, Any]:
        if not self.connected or time.monotonic() - self.last_rx > self.stale_s:
            raise ConnectionError("no fresh PLC data from apex_plc_bridge")
        return dict(self.tags)

    def write(self, name: str, value: Any) -> None:
        if not self.cli.service_is_ready():
            raise ConnectionError("apex_plc_bridge write service not available")
        req = WriteTag.Request(name=name, value_json=json.dumps(value))
        fut = self.cli.call_async(req)
        fut.add_done_callback(lambda f, n=name: self._done(n, f))

    def _done(self, name: str, fut) -> None:
        res = fut.result()
        if res is None or not res.ok:
            self.node.get_logger().error(f"PLC write {name} failed: {res.message if res else fut.exception()}")


class OrchestratorNode(Node):
    def __init__(self) -> None:
        super().__init__("apex_orchestrator")
        lab_file = self.declare_parameter("lab_file", str(config_file("lab.yaml"))).value
        job_file = self.declare_parameter("job_config", str(config_file("job_timeouts.yaml"))).value
        nav_backend = self.declare_parameter("nav_backend", "nav2").value
        namespace = self.declare_parameter("robot_namespace", "").value
        obstacles = list(self.declare_parameter("kinematic_obstacles", [""]).value)
        tilt_backend = self.declare_parameter("tilt_backend", "ros").value
        # room101 = Room 101 route graph + zones (stations 1-3, drop-off, dock; map frame = room frame)
        # lab     = the original lab.yaml loop round the FlexBase (lab frame)
        site_name = self.declare_parameter("site", "room101").value
        receipt_mode = self.declare_parameter("receipt_mode", "").value      # "" = job_timeouts.yaml
        # station heartbeat to the PLC: "wall" = steady clock (real PLC, apex_cell_sim next to Gazebo) |
        # "node" = this node's clock (tests that run the cell simulator faster than real time)
        hb_clock = self.declare_parameter("heartbeat_clock", "wall").value

        self.lab = LabModel.load(lab_file)
        timeouts, policy, router_cfg = load_job_config(job_file)
        if receipt_mode:
            policy.receipt_mode = receipt_mode
        self.site = load_site(site_name, router_cfg)
        poses = dict(self.site.poses)
        dock = self.site.dock_pose
        if nav_backend == "nav2":
            from apex_orchestrator.nav2_adapter import Nav2Adapter   # needs the TurtleBot 4 stack
            self.nav = Nav2Adapter(namespace, initial_pose=dock, logger=self.get_logger())
        elif nav_backend == "kinematic":
            self.nav = KinematicNav(*dock, dock_xy=dock[:2], staging_xy=self.site.staging,
                                    barriers=self.site.barriers([o for o in obstacles if o]),
                                    stop_distance=0.20 if site_name == "room101" else 0.0)
        else:
            raise ValueError(f"nav_backend must be nav2 or kinematic, not {nav_backend!r}")
        self.nav_backend = nav_backend
        self.plc = RosPlcPort(self)
        router = self.site.router
        self.tilt = None
        if tilt_backend == "ros":
            from apex_tilt.ros_port import RosTiltPort
            self.tilt = RosTiltPort(self)
        elif tilt_backend == "inprocess":
            from apex_tilt.port import InProcessTilt
            self.tilt = InProcessTilt()
        elif tilt_backend != "none":
            raise ValueError(f"tilt_backend must be ros, inprocess or none, not {tilt_backend!r}")
        self.machine = JobMachine(self.nav, self.plc, router, poses, timeouts, policy, on_event=self._on_event,
                                  tilt=self.tilt, in_zone=self.site.in_zone,
                                  heartbeat_clock=time.monotonic if hb_clock == "wall" else None,
                                  return_bin=self.site.return_is_bin)
        self._next_id = 0
        self._started = False

        self.pub_status = self.create_publisher(JobStatus, "/apex/job_status", 10)
        self.pub_events = self.create_publisher(JobEvent, "/apex/job_events", 50)
        self.create_service(SubmitJob, "/apex/submit_job", self._srv_submit)
        self.create_service(ConfirmReceipt, "/apex/confirm_receipt", self._srv_receipt)
        self.create_service(ConfirmReturn, "/apex/confirm_return", self._srv_return)
        self.create_service(ResolveShortfall, "/apex/resolve_shortfall", self._srv_shortfall)
        self.create_service(Operator, "/apex/operator", self._srv_operator)
        # tick on the STEADY clock: with use_sim_time the job machine still reads simulated time for its
        # timeouts, but the loop (and the PLC heartbeat in it) keeps running when Gazebo is slow or stalls
        try:
            from rclpy.clock import Clock, ClockType
            steady = Clock(clock_type=ClockType.STEADY_TIME)
        except ImportError:                     # rclpy stand-in in the tests
            steady = None
        self.create_timer(0.1, self._tick, clock=steady)
        self.create_timer(0.5, self._publish_status)
        self.get_logger().info(f"orchestrator up: site={site_name}, nav_backend={nav_backend}, "
                               f"receipt={policy.receipt_mode}, poses={sorted(poses)}")

    # ------------------------------------------------------------------ loop
    def _now(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def _tick(self) -> None:
        now = self._now()
        if not self._started:
            # wait for the first PLC data (and Nav2) before the machine may judge heartbeats
            nav_ready = getattr(self.nav, "ready", lambda: True)()
            if not (self.plc.have_tags() and nav_ready):
                self.get_logger().info("waiting for PLC tags and Nav2...", throttle_duration_sec=5.0)
                return
            t = self.plc.tags
            self._next_id = max(int(t.get("Job_ID", 0)), int(t.get("Job_Ack", 0))) + 1
            self._started = True
            self.get_logger().info(f"ready; first job id {self._next_id}")
        if isinstance(self.nav, KinematicNav):
            self.nav.update(now)
        if hasattr(self.tilt, "update"):
            self.tilt.update(now, moving=self.nav.status().value == "running")
        self.machine.tick(now)

    def _on_event(self, kind: str, job: Job | None, data: dict[str, Any]) -> None:
        msg = JobEvent(kind=kind, job_id=job.job_id if job else 0, data_json=json.dumps(data, default=str))
        msg.stamp = self.get_clock().now().to_msg()
        self.pub_events.publish(msg)

    def _publish_status(self) -> None:
        s = self.machine.snapshot()
        m = JobStatus()
        m.stamp = self.get_clock().now().to_msg()
        m.job_id = int(s["job_id"])
        m.step = s["step"] if self._started else "STARTING"
        m.step_age_s = float(s["since_s"])
        m.destination = s["destination"]
        m.route_direction = s["route"]
        m.parts_expected = int(s["expected"])
        m.parts_counted = int(s["counted"])
        m.queue = [int(q) for q in s["queue"]]
        m.fault_code, m.fault_text = s["fault_code"], s["fault_text"]
        x, y, yaw = self.nav.pose()
        m.robot_x, m.robot_y, m.robot_yaw = float(x), float(y), float(yaw)
        m.battery_pct = float(self.nav.battery_pct())
        m.docked = bool(self.nav.is_docked())
        m.route_xy = [float(v) for p in s["route_xy"] for v in p]
        m.blocked_xy = [float(v) for p in s["blocked_xy"] for v in p]
        m.tilt_state = s.get("tilt", "")
        self.pub_status.publish(m)

    # ------------------------------------------------------------------ services
    def _guard(self, res: Any, fn) -> Any:
        try:
            fn()
            res.ok, res.message = True, "ok"
        except (ValueError, RuntimeError, KeyError) as exc:
            res.ok, res.message = False, str(exc)
        return res

    def _srv_submit(self, req: SubmitJob.Request, res: SubmitJob.Response) -> SubmitJob.Response:
        if not self._started:
            res.accepted, res.message = False, "orchestrator not ready (waiting for PLC/Nav2)"
            return res
        job = Job(self._next_id, int(req.order_id), req.destination,
                  [OrderLine(ln.part_number, int(ln.part_code), int(ln.quantity)) for ln in req.lines])
        try:
            self.machine.submit(job)
            self._next_id += 1
            res.accepted, res.job_id, res.message = True, job.job_id, "queued"
        except ValueError as exc:
            res.accepted, res.message = False, str(exc)
        return res

    def _srv_receipt(self, req: ConfirmReceipt.Request, res: ConfirmReceipt.Response) -> ConfirmReceipt.Response:
        lines = [{"ok": r.ok, "damaged": r.damaged, "missing": r.missing} for r in req.lines]
        return self._guard(res, lambda: self.machine.confirm_receipt(int(req.job_id), lines))

    def _srv_return(self, req: ConfirmReturn.Request, res: ConfirmReturn.Response) -> ConfirmReturn.Response:
        return self._guard(res, lambda: self.machine.confirm_return(int(req.job_id), int(req.count)))

    def _srv_shortfall(self, req: ResolveShortfall.Request, res: ResolveShortfall.Response):
        return self._guard(res, lambda: self.machine.resolve_shortfall(int(req.job_id), req.action))

    def _srv_operator(self, req: Operator.Request, res: Operator.Response) -> Operator.Response:
        who = req.operator_name or "operator"
        actions = {
            "stop": lambda: self.machine.stop(who),
            "reset": lambda: self.machine.reset_fault(who),
            "resume": lambda: self.machine.resume(who),
            "cancel": lambda: self.machine.cancel(int(req.job_id)),
            "tray_home": lambda: self.machine.tray_home(who),
        }
        if req.action not in actions:
            res.ok, res.message = False, f"action must be one of {sorted(actions)}"
            return res
        return self._guard(res, actions[req.action])


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    node = OrchestratorNode()
    # Own executor: with nav_backend nav2 the TurtleBot4Navigator runs on the adapter's worker thread and uses
    # rclpy's GLOBAL executor (spin_until_future_complete / spin_once) - spinning this node on the global
    # executor too fails with "Executor is already spinning" (found in the first Gazebo run).
    from rclpy.executors import SingleThreadedExecutor    # here, not at import time (tests use an rclpy stand-in)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.machine.nav.cancel()
        if hasattr(node.nav, "shutdown"):
            node.nav.shutdown()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
