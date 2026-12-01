"""Score print orientations with a voxel support model (robust to 0.2 mm stair artifacts).
A solid voxel is self-supported if a voxel in its 3x3 neighbourhood directly below is solid
(1 mm voxels -> 45 deg rule). Unsupported voxels need a support column down to bed/part."""
import sys, numpy as np, trimesh, manifold3d as m3, shapely
from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import unary_union
from scipy.ndimage import binary_dilation
f = sys.argv[1]; pitch = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
m = trimesh.load(f)
def voxels(mesh):
    man = m3.Manifold(m3.Mesh(np.asarray(mesh.vertices, np.float32), np.asarray(mesh.faces, np.uint32)))
    lo, hi = mesh.bounds; nx, ny, nz = (np.ceil((hi - lo) / pitch).astype(int) + 1)
    gx = lo[0] + (np.arange(nx) + .5) * pitch; gy = lo[1] + (np.arange(ny) + .5) * pitch
    X, Y = np.meshgrid(gx, gy, indexing='ij'); M = np.zeros((nx, ny, nz), bool)
    for k in range(nz):
        z = lo[2] + (k + .5) * pitch
        polys = man.slice(z).to_polygons()
        if not len(polys): continue
        # even-odd fill of the slice loops
        reg = None
        for loop in polys:
            if len(loop) < 3: continue
            pg = Polygon(loop).buffer(0)
            reg = pg if reg is None else reg.symmetric_difference(pg)
        if reg is None or reg.is_empty: continue
        shapely.prepare(reg); M[:, :, k] = shapely.contains_xy(reg, X, Y)
    return M
def support_metrics(R):
    mm = m.copy(); mm.apply_transform(R); mm.apply_translation(-mm.bounds[0])
    M = voxels(mm)
    below = np.zeros_like(M); below[:, :, 1:] = M[:, :, :-1]
    nb = binary_dilation(below, structure=np.ones((3, 3, 1), bool))
    unsup = M & ~nb; unsup[:, :, 0] = False
    # support column under each unsupported voxel down to the first solid voxel or bed
    sup = 0; touching_part = 0
    xs, ys, zs = np.nonzero(unsup)
    for x, y, z in zip(xs, ys, zs):
        col = M[x, y, :z]
        solid = np.nonzero(col)[0]
        top = solid.max() + 1 if len(solid) else 0
        sup += z - top; touching_part += len(solid) > 0
    contact = M[:, :, 0].sum() * pitch ** 2
    return dict(support_cm3=sup * pitch ** 3 / 1000, unsup_area=unsup.sum() * pitch ** 2, on_part=touching_part,
                contact_mm2=contact, size=np.round(mm.extents, 1))
def rot_to_down(n):
    n = n / np.linalg.norm(n); return trimesh.geometry.align_vectors(n, [0, 0, -1])
if __name__ == '__main__':
    cands = {'as printed': np.eye(4)}
    for s in sys.argv[3:]:
        name, vec = s.split('=')
        cands[name] = rot_to_down(np.array([float(t) for t in vec.split(',')]))
    for k, R in cands.items():
        r = support_metrics(R); print(f'{k:28s}', r, flush=True)
