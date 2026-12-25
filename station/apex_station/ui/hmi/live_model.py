"""Turn the status snapshot + order database into what the HMI shows (pure Python, unit tested).

* :func:`alarms` - active alarms (ISA-18.2 style: alarm = needs an operator response) from the snapshot;
* :func:`robot_text` - the robot's state in plain words;
* :func:`reroute_text` - "Top path blocked by a static object - rerouting via the bottom path";
* :func:`obstacles_for_map` - simulated test obstacles with their class (real robot: not classified yet).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

STEP_TEXT = {
    "IDLE": "Idle", "WAIT_PLC_ACK": "Waiting for the cell", "UNDOCKING": "Undocking",
    "NAV_TO_TRANSFER": "Driving to the drop-off", "FINAL_APPROACH": "Lining up under the chute",
    "WAIT_IN_POSITION": "In position at the drop-off", "LOADING": "Loading parts",
    "LOAD_SHORTFALL": "Load shortfall - operator needed", "NAV_TO_STATION": "Driving to {dest}",
    "AWAIT_RECEIPT": "At {dest} - waiting for receipt", "NAV_TO_RETURN": "Bringing damaged parts to {ret}",
    "RETURN_DUMP": "Emptying the return tray", "AWAIT_RETURN_CONFIRM": "At {ret} - take the damaged parts off",
    "NAV_TO_DOCK": "Driving to the dock", "DOCKING": "Docking", "CHARGE_CHECK": "Checking it charges",
    "FAULT": "Stopped - fault", "RESUME_WAIT": "Fault cleared - waiting for Resume", "OFFLINE": "No status",
}

STEP_BADGE = {                              # (text, status colour key)
    "IDLE": ("Idle", "offline"), "FAULT": ("Fault", "alarm"), "LOAD_SHORTFALL": ("Needs you", "warn"),
    "AWAIT_RECEIPT": ("At station", "warn"), "AWAIT_RETURN_CONFIRM": ("Needs you", "warn"),
    "RESUME_WAIT": ("Needs you", "warn"), "OFFLINE": ("Offline", "offline"), "CHARGE_CHECK": ("Docked", "ok"),
    "LOADING": ("Loading", "accent"), "NAV_TO_STATION": ("In transit", "accent"),
}

SIDE_WORDS = {"top": "top", "bottom": "bottom", "left": "left", "right": "right", "spur": "spur"}


@dataclass
class Alarm:
    key: str
    severity: str               # alarm | warn
    source: str                 # Robot | Cell | KUKA | Link | Tray
    text: str


def alarms(st: dict[str, Any], stale: bool = False) -> list[Alarm]:
    """Active alarms from one status snapshot. Read-only: nothing here can change safety state."""
    out: list[Alarm] = []
    job, cell, arm, robot = (st.get(k, {}) or {} for k in ("job", "cell", "arm", "robot"))
    if not st.get("connected") or stale:
        out.append(Alarm("link", "alarm", "Link", "No status from the orchestrator"))
        return out
    if job.get("step") == "FAULT":
        out.append(Alarm(f"job:{job.get('fault_code')}", "alarm", "Robot",
                         f"{job.get('fault_code')}: {job.get('fault_text') or 'job fault'}"))
    if cell.get("connected") is False:
        out.append(Alarm("plc", "alarm", "Cell", "PLC not connected"))
    if cell.get("safety_ok") is False and cell.get("connected"):
        out.append(Alarm("safety", "alarm", "Cell", "Cell safety not OK (read-only - reset at the cell)"))
    if cell.get("job_fault") or cell.get("fault_code"):
        out.append(Alarm(f"cell:{cell.get('fault_code')}", "alarm", "Cell",
                         f"PLC fault {cell.get('fault_code')}: {cell.get('fault_text') or ''}".strip()))
    if arm.get("fault"):
        out.append(Alarm("kuka", "alarm", "KUKA", "KUKA reports a fault"))
    if robot.get("tray_fault"):
        out.append(Alarm("tray", "alarm", "Tray", str(robot.get("tray_fault"))))
    bat = robot.get("battery")
    if isinstance(bat, (int, float)) and bat < 20 and not robot.get("charging"):
        out.append(Alarm("battery", "warn", "Robot", f"Battery low ({bat:.0f} %)"))
    return out


def return_place(site: Any) -> str:
    """Where damaged parts are taken off, in words: the return spot's label (Room 101: "the drop-off")."""
    name = getattr(site, "return_spot", None)
    z = site.zones.get(name) if name and site is not None else None
    if z is None:
        return "the station"
    text = z.label.split(" (")[0]
    return f"the {text.lower()}" if z.kind in ("dropoff", "return_bin") else text


def robot_text(st: dict[str, Any], dest: str = "", ret: str = "the return spot") -> tuple[str, str, str]:
    """(headline, badge text, badge colour key) for the robot; ``ret`` = :func:`return_place`."""
    job = st.get("job", {}) or {}
    step = job.get("step", "OFFLINE") if st.get("connected") else "OFFLINE"
    head = STEP_TEXT.get(step, step.replace("_", " ").title()).format(dest=dest or "the station", ret=ret)
    badge, key = STEP_BADGE.get(step, ("Working", "accent"))
    return head, badge, key


OPPOSITE = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}


def _sides(label: str) -> list[str]:
    return [s for s in label[4:].split("-") if s] if label.startswith("via ") else []


def nice_route(label: str, avoid: str | None = None) -> str:
    """Short wording for a route label. With ``avoid`` (the blocked side): 'via the bottom path' when the new
    route takes the opposite side; otherwise the main sides ('via the top path', 'via the bottom and top paths')."""
    sides = _sides(label)
    if not sides:
        return label
    if avoid and OPPOSITE.get(avoid) in sides:
        return f"via the {OPPOSITE[avoid]} path"
    main = [s for s in sides if s in ("top", "bottom")] or sides
    if len(main) == 1:
        return f"via the {main[0]} path"
    return "via the " + ", ".join(main[:-1]) + f" and {main[-1]} paths"


def route_steps(label: str) -> str:
    """'via right-bottom-left-top' -> 'Right → bottom → left → top'."""
    sides = _sides(label)
    return " → ".join(sides).capitalize() if sides else label


def edge_side(edge_id: str) -> str:
    """'top_e' -> 'Top path'; 's2_spur' -> 'Station 2 spur'."""
    head = edge_id.split("_")[0]
    if head in SIDE_WORDS and head != "spur":
        return f"{head.title()} path"
    if head.startswith("s") and head[1:].isdigit():
        return f"Station {head[1:]} spur"
    if head == "dock":
        return "Dock spur"
    return edge_id


def reroute_text(blocked_edges: Iterable[str], cause: str, new_route: str | None) -> str:
    edges = list(blocked_edges)
    where = edge_side(edges[0]) if edges else "Path"
    side = edges[0].split("_")[0] if edges else None
    if new_route:
        return f"{where} blocked by {cause} - rerouting {nice_route(new_route, side)}"
    return f"{where} blocked by {cause} - no clear route, robot stopped"


def obstacles_for_map(link: Any) -> list[dict[str, Any]]:
    """Simulated test obstacles (the built-in simulation knows exactly what it placed)."""
    names = list(getattr(link, "obstacles", []) or [])
    site = getattr(link, "site", None)
    table = getattr(site, "obstacles", {}) if site is not None else {}
    out = []
    for n in names:
        b = table.get(n)
        if b is None:
            continue
        kind = "person" if "person" in n else "static"
        out.append({"x": (b.xmin + b.xmax) / 2, "y": (b.ymin + b.ymax) / 2, "kind": kind,
                    "size": (b.xmax - b.xmin, b.ymax - b.ymin),
                    "label": ("Person" if kind == "person" else "Static object") + f" · {n.replace('_', ' ')}"})
    return out


def obstacle_cause(link: Any, simulation: bool) -> str:
    """What the blocking object is, as far as we know (vision / Part 4 not running yet)."""
    if simulation:
        names = list(getattr(link, "obstacles", []) or [])
        if any("person" in n for n in names):
            return "a person"
        return "a static object" if names else "an object"
    return "an object (not classified - vision not active)"
