"""Icon and category for a part in the parts grid: stored values first, else a guess from the number / name."""

from __future__ import annotations

from apex_station.ui.hmi.icons import PART_ICONS

GUESS = [  # (substring in part number or name, lower case) -> (icon, category)
    ("brg", ("bearing", "Motion")), ("bearing", ("bearing", "Motion")), ("gear", ("gear", "Motion")),
    ("spr", ("spring", "Motion")), ("spring", ("spring", "Motion")),
    ("blt", ("bolt", "Fasteners")), ("bolt", ("bolt", "Fasteners")), ("screw", ("bolt", "Fasteners")),
    ("nut", ("nut", "Fasteners")), ("wsh", ("washer", "Fasteners")), ("washer", ("washer", "Fasteners")),
    ("sns", ("sensor", "Electrical")), ("sensor", ("sensor", "Electrical")), ("rly", ("relay", "Electrical")),
    ("relay", ("relay", "Electrical")), ("fus", ("fuse", "Electrical")), ("fuse", ("fuse", "Electrical")),
    ("cbl", ("cable", "Electrical")), ("cable", ("cable", "Electrical")), ("pcb", ("electronics", "Electrical")),
    ("board", ("electronics", "Electrical")), ("grp", ("pad", "Gripper")), ("pad", ("pad", "Gripper")),
    ("tool", ("tool", "Tools")),
]


def part_style(part: dict) -> tuple[str, str]:
    """(icon key, category) for a parts-table row."""
    icon = str(part.get("icon") or "")
    cat = str(part.get("category") or "")
    if icon in PART_ICONS and cat:
        return icon, cat
    text = f"{part.get('part_number', '')} {part.get('name', '')}".lower()
    g_icon, g_cat = next((v for k, v in GUESS if k in text), ("box", "Other"))
    return (icon if icon in PART_ICONS else g_icon), (cat or g_cat)
