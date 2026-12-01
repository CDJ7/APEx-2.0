"""Is the robot localised? Live /scan vs /map at the current AMCL pose (+ the best small correction).

    python3 tools/robot_test/scan_check.py

Takes 10 scans, puts them on the map through TF (map -> rplidar_link) and measures each point's distance to the
nearest occupied cell. Then tries shifts of +/-0.4 m and +/-10 deg. Good (2026-12-01): ~84 % of points within
10 cm and a best shift of a few cm / 0 deg. A big best shift = AMCL is off by that much: publish the corrected
pose on /initialpose (or RViz 2D Pose Estimate). Points on furniture or people not in the map always miss.
"""
import math, time
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy, qos_profile_sensor_data
from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import LaserScan
from tf2_ros import Buffer, TransformListener
from scipy.ndimage import distance_transform_edt


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


rclpy.init()
n = Node("scancheck")
buf = Buffer(); TransformListener(buf, n)
st = {"map": None, "scans": []}
n.create_subscription(OccupancyGrid, "/map", lambda m: st.__setitem__("map", m),
                      QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE))
n.create_subscription(LaserScan, "/scan", lambda m: st["scans"].append(m), qos_profile_sensor_data)

end = time.time() + 25
pts_all = []
while time.time() < end and len(pts_all) < 10:
    rclpy.spin_once(n, timeout_sec=0.1)
    while st["scans"]:
        s = st["scans"].pop(0)
        try:
            t = buf.lookup_transform("map", s.header.frame_id, rclpy.time.Time())
        except Exception:
            continue
        r = np.asarray(s.ranges, float)
        a = s.angle_min + np.arange(len(r)) * s.angle_increment
        ok = np.isfinite(r) & (r > max(s.range_min, 0.15)) & (r < min(s.range_max, 8.0))
        lx, ly = r[ok] * np.cos(a[ok]), r[ok] * np.sin(a[ok])
        tr, yw = t.transform.translation, yaw_of(t.transform.rotation)
        pts_all.append((lx, ly, tr.x, tr.y, yw))

m = st["map"]
if m is None or not pts_all:
    print("map received:", m is not None, " scans used:", len(pts_all)); raise SystemExit(1)
info = m.info
grid = np.asarray(m.data, np.int16).reshape(info.height, info.width)
occ = grid >= 65
res, ox, oy = info.resolution, info.origin.position.x, info.origin.position.y
dist = distance_transform_edt(~occ) * res  # metres to nearest occupied cell


def score(dx, dy, dyaw):
    ds = []
    for lx, ly, sx, sy, syw in pts_all:
        # rotate the whole scan about the robot's position on the map
        yw = syw + dyaw
        mx = sx + dx + lx * math.cos(yw) - ly * math.sin(yw)
        my = sy + dy + lx * math.sin(yw) + ly * math.cos(yw)
        ci = ((mx - ox) / res).astype(int); cj = ((my - oy) / res).astype(int)
        inside = (ci >= 0) & (ci < info.width) & (cj >= 0) & (cj < info.height)
        d = np.full(mx.shape, 1.0); d[inside] = dist[cj[inside], ci[inside]]
        ds.append(d)
    d = np.concatenate(ds)
    return d


d0 = score(0, 0, 0)
print(f"map {info.width}x{info.height} @ {res:.3f} m, scans used {len(pts_all)}, points {d0.size}")
lx, ly, sx, sy, syw = pts_all[-1]
print(f"lidar pose on map: x={sx:.3f} y={sy:.3f} yaw={math.degrees(syw):.1f} deg")
print(f"AS IS : median {np.median(d0)*100:.1f} cm | within 5 cm {np.mean(d0<0.05)*100:.0f}% | within 10 cm {np.mean(d0<0.10)*100:.0f}% | >30 cm {np.mean(d0>0.30)*100:.0f}%")

best = (np.mean(np.minimum(d0, 0.5)), 0, 0, 0)
for dyaw in np.radians(np.arange(-10, 10.1, 1.0)):
    for dx in np.arange(-0.4, 0.41, 0.05):
        for dy in np.arange(-0.4, 0.41, 0.05):
            c = np.mean(np.minimum(score(dx, dy, dyaw), 0.5))
            if c < best[0]:
                best = (c, dx, dy, dyaw)
# refine
c0, bx, by, byaw = best
for dyaw in byaw + np.radians(np.arange(-1, 1.01, 0.25)):
    for dx in bx + np.arange(-0.05, 0.051, 0.01):
        for dy in by + np.arange(-0.05, 0.051, 0.01):
            c = np.mean(np.minimum(score(dx, dy, dyaw), 0.5))
            if c < best[0]:
                best = (c, dx, dy, dyaw)
_, bx, by, byaw = best
db = score(bx, by, byaw)
print(f"BEST  : shift dx={bx*100:+.0f} cm dy={by*100:+.0f} cm rot={math.degrees(byaw):+.1f} deg -> median {np.median(db)*100:.1f} cm | within 5 cm {np.mean(db<0.05)*100:.0f}% | within 10 cm {np.mean(db<0.10)*100:.0f}%")
