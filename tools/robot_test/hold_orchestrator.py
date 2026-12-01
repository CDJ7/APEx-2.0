"""Hold the APEx orchestrator for manual Nav2 tests (ROBOT_TEST_PLAN §2, §3).

    python3 tools/robot_test/hold_orchestrator.py        # start BEFORE robot.launch.py

Waits for the orchestrator's /apex/operator service and sends `stop` the moment it appears (= HMI STOP, F12):
the job machine goes to FAULT (OPERATOR_STOP) and sends no goals. Without it, an idle robot that is off the
dock is sent back to the dock 5 s after Nav2 comes up (idle_dock_s) - which fights manual goals. Reset only
with the robot back on the dock (HMI Reset, then Resume). Needs the workspace sourced (apex_interfaces).
"""
import time
import rclpy
from apex_interfaces.srv import Operator

rclpy.init()
n = rclpy.create_node("test_hold_orchestrator")
cli = n.create_client(Operator, "/apex/operator")
deadline = time.time() + 1200
while not cli.wait_for_service(timeout_sec=0.5):
    if time.time() > deadline:
        print("gave up waiting for /apex/operator", flush=True)
        raise SystemExit(1)
t0 = time.time()
fut = cli.call_async(Operator.Request(action="stop", operator_name="manual Nav2 test (section 2)"))
rclpy.spin_until_future_complete(n, fut, timeout_sec=10)
r = fut.result()
print(time.strftime("%H:%M:%S"), "stop sent:", r.ok if r else None, r.message if r else "no answer", flush=True)
