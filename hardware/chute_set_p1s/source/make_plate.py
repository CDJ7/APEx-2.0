"""Lay out the optimized parts on one P1S plate and write a standard 3MF (mm) that Bambu Studio opens,
plus a merged plate STL for slicer tests. Positions keep clear of the P1S bed exclusion zone
(0..18 x 0..28 mm, front-left) and leave room for a 5 mm brim."""
import sys, zipfile, numpy as np, trimesh
IN, OUT = sys.argv[1], sys.argv[2]
BED = 256.0
# name, file, (x, y) of the part's min corner on the bed
LAYOUT = [
    ('Funnel_Body',       'Funnel_Body_P1S.stl',       (20.0, 10.0)),
    ('Chute_Section',     'Chute_Section_P1S.stl',     (146.0, 14.0)),
    ('Funnel_Clip',       'Funnel_Clip_P1S.stl',       (214.0, 14.0)),
    ('Chute_Connector_1', 'Chute_Connector_1_P1S.stl', (146.0, 140.0)),
    ('Chute_Connector_2', 'Chute_Connector_1_P1S.stl', (190.0, 140.0)),
    ('Chute_Connector_3', 'Chute_Connector_1_P1S.stl', (146.0, 176.0)),
    ('Chute_Connector_4', 'Chute_Connector_1_P1S.stl', (190.0, 176.0)),
]
objs = []
for name, f, (x, y) in LAYOUT:
    m = trimesh.load(f'{IN}/{f}')
    m.apply_translation([x - m.bounds[0][0], y - m.bounds[0][1], -m.bounds[0][2]])
    objs.append((name, m))
# checks: inside the bed, outside the exclusion zone, 10 mm clearance between footprints (brim room)
for name, m in objs:
    lo, hi = m.bounds
    assert lo[0] >= 5 and lo[1] >= 5 and hi[0] <= BED - 5 and hi[1] <= BED - 5 and hi[2] <= 256, name
    assert not (lo[0] < 18 and lo[1] < 28), name
for i, (a, ma) in enumerate(objs):
    for b, mb in objs[i + 1:]:
        A, B = ma.bounds, mb.bounds
        gap = max(B[0][0] - A[1][0], A[0][0] - B[1][0], B[0][1] - A[1][1], A[0][1] - B[1][1])
        assert gap >= 10, (a, b, gap)
trimesh.util.concatenate([m for _, m in objs]).export(f'{OUT}/APEx_chute_plate_P1S.stl')

# --- standard 3MF: one object per part, mm units, positions baked into the build transforms ---
def mesh_xml(oid, name, m):
    v = '\n'.join(f'<vertex x="{a:.6f}" y="{b:.6f}" z="{c:.6f}"/>' for a, b, c in m.vertices)
    t = '\n'.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in m.faces)
    return f'<object id="{oid}" name="{name}" type="model"><mesh><vertices>\n{v}\n</vertices><triangles>\n{t}\n</triangles></mesh></object>'
res, items = [], []
for i, (name, m) in enumerate(objs, start=1):
    c = m.bounds.mean(0); c[2] = 0                      # local origin at footprint centre, on the bed
    local = m.copy(); local.apply_translation(-c)
    res.append(mesh_xml(i, name, local))
    items.append(f'<item objectid="{i}" transform="1 0 0 0 1 0 0 0 1 {c[0]:.4f} {c[1]:.4f} {c[2]:.4f}"/>')
model = ('<?xml version="1.0" encoding="UTF-8"?>\n'
         '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
         '<metadata name="Title">APEx chute set - P1S manufacturing-ready</metadata>\n'
         '<metadata name="Application">APEx DfAM pipeline (manifold3d/trimesh)</metadata>\n'
         f'<resources>\n{chr(10).join(res)}\n</resources>\n<build>\n{chr(10).join(items)}\n</build>\n</model>\n')
ct = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
rels = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
with zipfile.ZipFile(f'{OUT}/APEx_chute_plate_P1S.3mf', 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr('[Content_Types].xml', ct); z.writestr('_rels/.rels', rels); z.writestr('3D/3dmodel.model', model)
for name, m in objs:
    print(f'{name:18s} bed x {m.bounds[0][0]:6.1f}-{m.bounds[1][0]:6.1f}  y {m.bounds[0][1]:6.1f}-{m.bounds[1][1]:6.1f}  h {m.bounds[1][2]:6.1f}')
