"""Parse Bambu G-code into extrusion segments: obj, layer, z, feature, x0,y0,x1,y1,width,e."""
import sys, re, math, numpy as np, pickle
src, out = sys.argv[1], sys.argv[2]
FEATS = {}
def fid(name):
    return FEATS.setdefault(name, len(FEATS))
rows = []
x = y = 0.0; z = 0.0; layer = -1; obj = -1; feat = fid('none'); width = 0.42
num = re.compile(r'([XYZEIJF])(-?[\d.]+)')
with open(src, 'r', errors='replace') as f:
    for line in f:
        if line.startswith(';'):
            if line.startswith('; Z_HEIGHT:'):
                z = float(line.split(':')[1]); layer += 1
            elif line.startswith('; FEATURE:'):
                feat = fid(line.split(':', 1)[1].strip())
            elif line.startswith('; LINE_WIDTH:'):
                width = float(line.split(':')[1])
            elif line.startswith('; start printing object, unique label id:'):
                obj = int(line.rsplit(':', 1)[1])
            elif line.startswith('; stop printing object'):
                obj = -1
            continue
        c = line[:3]
        if c not in ('G1 ', 'G0 ', 'G2 ', 'G3 '):
            continue
        p = dict((k, float(v)) for k, v in num.findall(line.split(';')[0]))
        nx, ny = p.get('X', x), p.get('Y', y)
        e = p.get('E', 0.0)
        if e > 0 and obj >= 0 and ('X' in p or 'Y' in p):
            if c in ('G2 ', 'G3 ') and ('I' in p or 'J' in p):
                cx, cy = x + p.get('I', 0), y + p.get('J', 0)
                r = math.hypot(x - cx, y - cy)
                a0 = math.atan2(y - cy, x - cx); a1 = math.atan2(ny - cy, nx - cx)
                if c == 'G3 ':
                    while a1 <= a0: a1 += 2 * math.pi
                else:
                    while a1 >= a0: a1 -= 2 * math.pi
                n = max(2, int(abs(a1 - a0) * r / 0.3) + 1)
                pts = [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]
                pts[-1] = (nx, ny)
                for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
                    rows.append((obj, layer, z, feat, ax, ay, bx, by, width, e / n))
            else:
                rows.append((obj, layer, z, feat, x, y, nx, ny, width, e))
        x, y = nx, ny
arr = np.array(rows, dtype=np.float64)
pickle.dump({'seg': arr, 'feats': FEATS}, open(out, 'wb'))
print(len(arr), 'segments; features:', FEATS)
