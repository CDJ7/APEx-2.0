#!/usr/bin/env python3
"""Run the Room 101 scenarios in Gazebo + Nav2, one after the other, and collect the results.

    source ros2_ws/install/setup.bash
    python3 tools/run_gazebo_scenarios.py                       # all scenarios -> /tmp/apex_gz_runs
    python3 tools/run_gazebo_scenarios.py blocked_top person --out docs/sim_gazebo

For each scenario it starts (each in its own process group, all stopped afterwards):

1. ``ros2 launch apex_bringup sim.launch.py scenario:=<s> headless:=true`` - Gazebo + TurtleBot 4 +
   AMCL on the Room 101 map + Nav2 with the Room 101 overrides (20 cm stop zone, path mask),
2. ``ros2 launch apex_bringup apex.launch.py receipt_mode:=auto`` (cell simulator, PLC bridge,
   orchestrator with ``site:=room101`` and the Nav2 adapter),
3. ``ros2 run apex_orchestrator gazebo_scenario`` - submits the orders, records events, trajectory and
   stop gaps, writes ``<out>/<s>.json``,

then renders ``<out>/<s>.gif`` + ``.png`` (top-down over the real map) and ``<out>/results.json``.
Logs of every process: ``<out>/logs/<s>_*.log``.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

SCENARIOS = ["normal", "blocked_top", "blocked_bottom", "blocked_both", "blocked_spur", "person", "stop_distance"]
WORLD_OF = {"person": "normal"}         # the person is spawned by the driver


def start(cmd: list[str], log: Path, env: dict) -> subprocess.Popen:
    f = log.open("w")
    return subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, start_new_session=True)


def stop(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    for sig, wait in ((signal.SIGINT, 15), (signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        try:
            os.killpg(p.pid, sig)
        except ProcessLookupError:
            return
        try:
            p.wait(wait)
            return
        except subprocess.TimeoutExpired:
            continue


def cleanup() -> None:
    for pat in ("gz sim", "ruby.*gz", "parameter_bridge", "nav2", "amcl", "map_server", "apex_", "plc_bridge",
                "cell_sim", "orchestrator", "robot_state_publisher", "turtlebot4", "create3", "component_container"):
        subprocess.run(["pkill", "-9", "-f", pat], capture_output=True)
    time.sleep(3)


def run(s: str, out: Path, timeout_s: float, env: dict) -> dict:
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    cleanup()
    procs = [start(["ros2", "launch", "apex_bringup", "sim.launch.py", f"scenario:={WORLD_OF.get(s, s)}",
                    "headless:=true", "rviz:=false", "slow_pc:=true"], logs / f"{s}_sim.log", env)]
    time.sleep(40)                          # Gazebo, robot, AMCL, Nav2 up
    procs.append(start(["ros2", "launch", "apex_bringup", "apex.launch.py", "receipt_mode:=auto", "tilt:=none"],
                       logs / f"{s}_apex.log", env))
    time.sleep(10)
    drv = start(["ros2", "run", "apex_orchestrator", "gazebo_scenario", "--ros-args", "-p", f"scenario:={s}",
                 "-p", f"out_dir:={out}", "-p", f"timeout_s:={timeout_s}", "-p", "use_sim_time:=true"],
                logs / f"{s}_driver.log", env)
    try:
        drv.wait(timeout_s + 120)
    except subprocess.TimeoutExpired:
        stop(drv)
    for p in reversed(procs):
        stop(p)
    cleanup()
    f = out / f"{s}.json"
    if not f.exists():
        return {"scenario": s, "pass": False, "ended": "no result (see logs)"}
    return json.loads(f.read_text())["result"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*", default=SCENARIOS)
    ap.add_argument("--out", default="/tmp/apex_gz_runs")
    ap.add_argument("--timeout", type=float, default=2400.0, help="wall seconds per scenario")
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    results = []
    for s in args.scenarios:
        print(f"=== {s}", flush=True)
        r = run(s, out, args.timeout, env)
        results.append(r)
        print(json.dumps(r), flush=True)
        if not args.no_render and (out / f"{s}.json").exists():
            subprocess.run([sys.executable, str(Path(__file__).with_name("render_gazebo_run.py")),
                            str(out / f"{s}.json")], check=False)
        (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    return 0 if all(r.get("pass") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
