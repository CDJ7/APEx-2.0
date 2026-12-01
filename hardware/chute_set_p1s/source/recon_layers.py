"""Rebuild each object's per-layer solid cross-section from its toolpaths.
Region = union of every model extrusion (buffered by half its line width), with
enclosed voids filled unless an outer-wall-type loop runs along them (real holes)."""
import pickle, sys, numpy as np
from shapely.geometry import LineString, Polygon, MultiPolygon
from shapely.ops import unary_union
import shapely
d = pickle.load(open(sys.argv[1], 'rb')); s = d['seg']; FT = d['feats']
EXCL = [FT[k] for k in ('Support', 'Support interface', 'Brim', 'Custom', 'none')]
OUTER = [FT[k] for k in ('Outer wall', 'Overhang wall') if k in FT]
out = {}
for o in np.unique(s[:, 0]).astype(int):
    so = s[(s[:, 0] == o) & ~np.isin(s[:, 3], EXCL)]
    layers = {}
    for L in np.unique(so[:, 1]).astype(int):
        sl = so[so[:, 1] == L]; z = sl[0, 2]
        # union of all model extrusion segments, buffered by half width (+ small overlap)
        geoms = shapely.buffer(shapely.linestrings(np.stack([sl[:, [4, 5]], sl[:, [6, 7]]], axis=1)), sl[:, 8] / 2 + 0.06, cap_style='round', quad_segs=2)
        mat = unary_union(geoms).buffer(-0.06)
        # outer-wall paths: these trace every air boundary (outside and real holes)
        so_out = sl[np.isin(sl[:, 3], OUTER)]
        outer_lines = unary_union(shapely.linestrings(np.stack([so_out[:, [4, 5]], so_out[:, [6, 7]]], axis=1))) if len(so_out) else None
        polys = []
        for p in (mat.geoms if isinstance(mat, MultiPolygon) else [mat]):
            if p.is_empty: continue
            keep = []
            for ring in p.interiors:
                hole = Polygon(ring)
                # real hole if an outer wall runs inside ~0.35 mm of its boundary
                if outer_lines is not None and hole.area > 0.05:
                    near = outer_lines.intersection(hole.exterior.buffer(0.35)).length
                    if near > 0.5 * hole.exterior.length:
                        keep.append(ring)
            polys.append(Polygon(p.exterior, keep))
        reg = unary_union(polys).simplify(0.03)
        layers[L] = (z, reg)
    out[o] = layers
    tot = sum(r.area * 0.2 for z, r in layers.values()) / 1000
    print(o, len(layers), 'layers, solid volume %.2f cm3' % tot, flush=True)
pickle.dump(out, open(sys.argv[2], 'wb'))
