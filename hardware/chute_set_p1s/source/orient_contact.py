"""Exact first-layer contact (section 0.15 mm above the lowest point) for many orientations."""
import sys, json, numpy as np, trimesh
f, N, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
m = trimesh.load(f)
i = np.arange(N) + .5; phi = np.arccos(1 - 2 * i / N); th = np.pi * (1 + 5 ** .5) * i
dirs = np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]
res = []
for d in dirs:
    R = trimesh.geometry.align_vectors(d, [0, 0, -1]); t = m.copy(); t.apply_transform(R)
    zmin = t.bounds[0][2]; a = {}
    for h in (0.15, 0.6):
        s = t.section(plane_origin=[0, 0, zmin + h], plane_normal=[0, 0, 1])
        a[h] = 0.0 if s is None else sum(p.area for p in s.to_2D()[0].polygons_full)
    res.append(dict(down=d.round(4).tolist(), contact_0p15=round(a[0.15], 1), contact_0p6=round(a[0.6], 1), height=round(t.extents[2], 1)))
json.dump(res, open(out, 'w'))
for r in sorted(res, key=lambda r: -r['contact_0p15'])[:15]: print(r)
