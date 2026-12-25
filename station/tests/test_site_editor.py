"""Station editor core: proposals and checks, add / rename / recolour / move / remove, history + undo.

Runs on copies of route_graph.yaml, zones.yaml and station.yaml in a temp folder - the package files and
the room map are never written."""

import filecmp
import shutil
from pathlib import Path

import pytest
import yaml

from apex_station.core.site_editor import EditError, SiteEditor

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "ros2_ws" / "src" / "apex_bringup" / "maps" / "apex_lab"
FILES = {"route_graph.yaml": SITE, "zones.yaml": SITE, "station.yaml": ROOT / "station" / "config"}


@pytest.fixture()
def ed(tmp_path):
    for f, d in FILES.items():
        shutil.copy2(d / f, tmp_path / f)
    return SiteEditor(tmp_path / "station.yaml", tmp_path / "history", tmp_path / "route_graph.yaml",
                      tmp_path / "zones.yaml")


def _same_as_package(tmp: Path) -> bool:
    return all(filecmp.cmp(tmp / f, d / f, shallow=False) for f, d in FILES.items())


def test_existing_stations_pass_the_checks(ed):
    assert [s.zone for s in ed.stations()] == ["station_1", "station_2", "station_3"]
    for s in ed.stations():
        p = ed.propose(*s.stop[:2], zone=s.zone)
        assert p.ok, (s.zone, p.issues)
        assert p.clearance_m >= ed.need


@pytest.mark.parametrize("xy, why", [((11.0, 2.0), "Too close to the main path"),
                                     ((15.6, 4.0), "keepout"),
                                     ((12.0, 7.4), "mapped object")])
def test_bad_spots_are_refused(ed, xy, why):
    p = ed.propose(*xy)
    assert not p.ok
    assert any(why in t for t in p.issues), p.issues
    with pytest.raises(EditError):
        ed.add(p)


def test_add_rename_recolour_move_remove_then_undo_all(ed, tmp_path):
    p = ed.propose(11.0, 1.4)
    assert p.ok and p.zone == "station_4" and p.split_edge == "bottom"
    ed.add(p)
    g = yaml.safe_load((tmp_path / "route_graph.yaml").read_text())
    assert g["edges"]["bottom"]["to"] == "S4_J" and g["edges"]["bottom_2"]["from"] == "S4_J"
    assert g["edges"]["s4_spur"] == {"from": "S4_J", "to": "S4_A", "kind": "spur"}
    for f in ("route_graph.yaml", "zones.yaml"):                  # every comment line kept
        before = [ln for ln in (SITE / f).read_text().splitlines() if ln.strip().startswith("#")]
        after = (tmp_path / f).read_text().splitlines()
        assert all(ln in after for ln in before), f
    assert ed.destinations["Station 4"] == "station_4"
    # the router reaches it
    from apex_orchestrator.graph_router import GraphRouter
    drop = ed.site.zones["dropoff"]
    assert GraphRouter.from_site(ed.site).candidates(drop.stop[:2], ed.site.zones["station_4"].stop[:2], 0.0)

    ed.rename("station_4", "Packing")
    ed.recolour("station_4", "orange")
    assert ed.site.zones["station_4"].label == "Packing (orange)" and ed.destinations["Packing"] == "station_4"
    with pytest.raises(EditError):
        ed.rename("station_4", "Station 2")                      # duplicate name
    with pytest.raises(EditError):
        ed.recolour("station_4", "pink")

    m = ed.propose(10.4, 1.4, zone="station_4")
    assert m.ok and m.name == "Packing" and m.color == "orange"
    ed.move(m)
    assert ed.site.nodes["S4_J"] == (10.4, 2.26)

    ed.remove("station_4")
    assert "station_4" not in ed.site.zones and "Packing" not in ed.destinations
    g = yaml.safe_load((tmp_path / "route_graph.yaml").read_text())
    assert g["edges"]["bottom"] == {"from": "BL", "to": "BR", "kind": "loop",
                                    "note": "y 2.26 as drawn (centre of the free space would be y ~1.8)"}
    assert "S4_J" not in g["nodes"] and "bottom_2" not in g["edges"]

    assert [v.action for v in ed.history()] == ["remove", "move", "recolour", "rename", "add"]
    for _ in range(5):
        ed.undo()
    assert _same_as_package(tmp_path)
    with pytest.raises(EditError):
        ed.undo()


def test_spot_next_to_an_existing_node_reuses_it(ed):
    p = ed.propose(9.0, 1.0)                                       # below BL
    assert p.junction == "BL" and not p.junction_new and p.split_edge is None


def test_failed_verification_restores_the_files(ed, tmp_path, monkeypatch):
    p = ed.propose(11.0, 1.4)
    monkeypatch.setattr(ed, "_verify", lambda expect: (_ for _ in ()).throw(EditError("boom")))
    with pytest.raises(EditError, match="files restored"):
        ed.add(p)
    assert _same_as_package(tmp_path)
    assert ed.history() == []


def test_the_return_spot_cannot_be_removed(ed, tmp_path):
    z = tmp_path / "zones.yaml"
    z.write_text(z.read_text().replace("return_spot: dropoff", "return_spot: station_3"))
    ed.reload()
    with pytest.raises(EditError, match="damaged parts"):
        ed.remove("station_3")


def test_last_station_cannot_be_removed(ed):
    ed.remove("station_1")
    ed.remove("station_2")
    with pytest.raises(EditError):
        ed.remove("station_3")
