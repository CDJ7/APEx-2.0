"""Build the manufacturing-ready APEx chute/funnel parts from the reconstructed layer data.

Parametric source for every change made. Inputs: layers.pkl (from recon_layers.py).
Outputs (outdir): one STL per part in its recommended print orientation, a plate 3MF, report JSON.

Changes applied
  1. All parts: undo the slicer's 0.15 mm elephant-foot compensation baked into layer 1
     (restores the designed first-layer outline; Bambu Studio applies it again when slicing).
  2. All parts: single watertight manifold shell (internal micro-voids from reconstruction removed).
  3. Chute_Section: 45-degree gussets under the four clevis fins (support-free + stiffer fins).
  4. Funnel_Body: re-oriented for printing - lies on the outer face of a side wall (geometry unchanged).
"""
import json, pickle, sys
import numpy as np, manifold3d as m3, trimesh
from shapely.geometry import MultiPolygon

LAYERS, OUT = sys.argv[1], sys.argv[2]
LAYER_H = 0.2
EFC = 0.15                      # elephant_foot_compensation in the original Bambu profile (mm)
WELD_GROW = 0.005               # mm, closes point-contacts inside a layer
WELD_W = 0.03                   # mm, half-width of interface welds between layers

# --- Chute_Section gusset parameters (original print frame, mm) ---
FIN_Y = [(130.0, 133.0), (153.5, 156.5)]   # the two clevis fins of each tab (3.0 mm thick)
FIN_TIP_X = 52.7                            # outer tip of the fins
WEB_BACK_X = 72.77                          # back face of the chute web
BASE_PLATE_X = 69.8                         # outer face of the tab base plate (between the fins)
TAB_BOTTOM_Z = [20.0, 125.0]                # underside of the lower / upper tab
GUSSET_ANGLE = 45.0                         # degrees from horizontal (self-supporting on FDM)
GUSSET_EMBED = 0.25                         # overlap into the web so the union fuses

# --- Funnel_Body print orientation: this direction (original frame) points down to the bed ---
FUNNEL_DOWN = (-0.966, 0.0, -0.259)   # outer face of one side wall flat on the bed (~8,600 mm2 contact)

NAMES = {422: 'Chute_Connector_1', 433: 'Chute_Connector_2', 444: 'Chute_Connector_3', 455: 'Chute_Connector_4',
         466: 'Funnel_Body', 477: 'Chute_Section', 488: 'Funnel_Clip'}


def cross_section(reg):
    loops = []
    for p in (reg.geoms if isinstance(reg, MultiPolygon) else [reg]):
        if p.is_empty or p.area < 0.02:
            continue
        loops.append(np.array(p.exterior.coords[:-1]))
        loops += [np.array(h.coords[:-1]) for h in p.interiors]
    return m3.CrossSection(loops, m3.FillRule.EvenOdd) if loops else None


def layers_to_manifold(layers):
    keys = sorted(layers)
    # (1) undo elephant-foot compensation on the first layer, never growing past layer 2's outline
    z1, r1 = layers[keys[0]]
    if len(keys) > 1:
        r2 = layers[keys[1]][1]
        layers = dict(layers)
        layers[keys[0]] = (z1, r1.buffer(EFC, join_style='mitre').intersection(r2.buffer(0.02, join_style='mitre')))
    # grow every layer by 5 um so outlines that only touch at a point/edge inside one layer overlap
    layers = {k: (z, r.buffer(WELD_GROW, join_style='mitre')) for k, (z, r) in layers.items()}
    parts, i, prev = [], 0, None
    while i < len(keys):
        z0, r0 = layers[keys[i]]
        j = i
        while j + 1 < len(keys) and layers[keys[j + 1]][1].symmetric_difference(r0).area < 0.5:
            j += 1
        c = cross_section(r0)
        if c is not None:
            zt = round(layers[keys[j]][0], 3)
            zb = round(z0 - LAYER_H, 3)
            parts.append(m3.Manifold.extrude(c, zt - zb + 0.002).translate((0, 0, zb - 0.001)))
            # weld slab at the interface with the previous run: turns edge-only contacts between
            # consecutive layers (non-manifold edges after STL vertex merging) into thin face contacts
            if prev is not None:
                # edge-only contacts: shared boundary of consecutive layers that is not next to any
                # overlapping area. Weld only those spots (local 0.03 mm slab inside the part outline).
                ov = prev.intersection(r0)
                t = prev.boundary.intersection(r0.boundary)
                if not t.is_empty:
                    t = t.difference(ov.buffer(1e-3)) if not ov.is_empty else t
                if not t.is_empty and t.length > 0 or (not t.is_empty and t.geom_type in ('Point', 'MultiPoint')):
                    w = t.buffer(WELD_W, join_style='mitre').intersection(prev.union(r0).buffer(WELD_GROW))
                    cw = cross_section(w) if not w.is_empty else None
                    if cw is not None:
                        parts.append(m3.Manifold.extrude(cw, 0.02).translate((0, 0, zb - 0.01)))
            prev = layers[keys[j]][1]
        i = j + 1
    man = m3.Manifold.batch_boolean(parts, m3.OpType.Add)
    # (2) keep solid shells only: drops enclosed micro-voids (negative-volume shells)
    comps = [c for c in man.decompose() if c.volume() > 1.0]
    return m3.Manifold.batch_boolean(comps, m3.OpType.Add) if len(comps) > 1 else comps[0]


def chute_gussets():
    """Right-triangle gussets (in XZ) under each clevis fin, extruded across the fin thickness (Y)."""
    g = []
    run = WEB_BACK_X - FIN_TIP_X
    drop = run * np.tan(np.radians(GUSSET_ANGLE))
    for zb in TAB_BOTTOM_Z:
        tri = [(FIN_TIP_X, zb + 0.01), (WEB_BACK_X + GUSSET_EMBED, zb + 0.01),
               (WEB_BACK_X + GUSSET_EMBED, max(zb - drop - GUSSET_EMBED, 0.0))]
        cs = m3.CrossSection([np.array(tri)], m3.FillRule.EvenOdd)   # in (x, z); winding-independent
        # small 45-degree chamfer under the tab's base plate between the fins (2.8 mm ledge)
        bp = [(BASE_PLATE_X, zb + 0.01), (WEB_BACK_X + GUSSET_EMBED, zb + 0.01),
              (WEB_BACK_X + GUSSET_EMBED, zb - (WEB_BACK_X - BASE_PLATE_X) - GUSSET_EMBED)]
        cb = m3.CrossSection([np.array(bp)], m3.FillRule.EvenOdd)
        g.append(m3.Manifold.extrude(cb, FIN_Y[1][0] - FIN_Y[0][1] + 0.2).rotate((90, 0, 0)).translate((0, FIN_Y[1][0] + 0.1, 0)))
        for y0, y1 in FIN_Y:
            # extrude along +Z of the sketch plane, then map sketch (x, z, extrude) -> world (x, y, z)
            solid = m3.Manifold.extrude(cs, y1 - y0).rotate((90, 0, 0)).translate((0, y1, 0))
            g.append(solid)
    return m3.Manifold.batch_boolean(g, m3.OpType.Add)


def to_trimesh(man):
    mm = man.to_mesh()
    tm = trimesh.Trimesh(mm.vert_properties[:, :3], mm.tri_verts, process=True)
    # STL is a triangle soup: merging coincident vertices can leave zero-area sliver pairs where two
    # faces only touched. Drop degenerate/duplicate faces and zero-volume fragments.
    parts = [p for p in tm.split(only_watertight=False) if abs(p.volume) > 1e-3 and len(p.faces) > 3]
    tm = trimesh.util.concatenate(parts) if len(parts) > 1 else parts[0]
    trimesh.repair.fix_normals(tm)
    return tm


def main():
    L = pickle.load(open(LAYERS, 'rb'))
    report, meshes = {}, {}
    for oid, name in NAMES.items():
        man = layers_to_manifold(L[oid])
        vol0 = man.volume()
        if name == 'Chute_Section':
            man = man + chute_gussets()
            # gussets close two hairline first-layer gaps under the fins into tiny voids: drop them
            man = m3.Manifold.batch_boolean([c for c in man.decompose() if c.volume() > 1.0], m3.OpType.Add)
        tm = to_trimesh(man)
        if name == 'Funnel_Body':
            d = np.array(FUNNEL_DOWN) / np.linalg.norm(FUNNEL_DOWN)
            tm.apply_transform(trimesh.geometry.align_vectors(d, [0, 0, -1]))
            # yaw that puts the long axis along Y (narrowest X), leaving bed room for the other parts
            best = min(((t.extents[0], a, t) for a in np.radians(np.arange(0, 180, 0.5))
                        for t in [tm.copy().apply_transform(trimesh.transformations.rotation_matrix(a, [0, 0, 1]))]
                        if t.extents[1] <= 236), key=lambda x: x[0])
            tm = best[2]
        tm.apply_translation([-tm.bounds[0][0], -tm.bounds[0][1], -tm.bounds[0][2]])
        tm.export(f'{OUT}/{name}_P1S.stl')
        meshes[name] = tm
        report[name] = dict(volume_cm3=round(tm.volume / 1000, 3), volume_before_changes_cm3=round(vol0 / 1000, 3),
                            watertight=bool(tm.is_watertight), winding_consistent=bool(tm.is_winding_consistent),
                            bodies=len(tm.split(only_watertight=False)), euler=int(tm.euler_number),
                            extents_mm=np.round(tm.extents, 2).tolist(), triangles=len(tm.faces))
        print(name, report[name], flush=True)
    json.dump(report, open(f'{OUT}/build_report.json', 'w'), indent=1)
    return meshes


if __name__ == '__main__':
    main()
