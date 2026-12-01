"""Re-localise AMCL from a rough position: fit the live scan to the map near (X, Y), any heading.

    python3 tools/robot_test/relocalise.py X Y            # print the best fit only
    python3 tools/robot_test/relocalise.py X Y publish    # ... and send it to AMCL on /initialpose

Tries every heading (2 deg) and +/-0.4 m around X, Y, skips positions where the robot body would overlap a wall,
refines the best, prints it with the share of scan points within 10 cm of the map and the best OTHER heading (if
that one is close, the fit is ambiguous - check RViz). Then run scan_check.py. Written 2026-12-01 (test 3.3) when
AMCL was ~10 m off: only the spotter's rough position was known, not the heading.
"""
import math, sys, time, numpy as np, rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy, qos_profile_sensor_data
from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import LaserScan
from geometry_msgs.msg import PoseWithCovarianceStamped
from scipy.ndimage import distance_transform_edt
X0, Y0 = float(sys.argv[1]), float(sys.argv[2]); PUBLISH = len(sys.argv) > 3 and sys.argv[3] == "publish"
rclpy.init(); n = rclpy.create_node("relocalise"); st = {"map": None, "scans": []}
n.create_subscription(OccupancyGrid, "/map", lambda m: st.__setitem__("map", m),
    QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE))
n.create_subscription(LaserScan, "/scan", lambda m: st["scans"].append(m), qos_profile_sensor_data)
pub = n.create_publisher(PoseWithCovarianceStamped, "/initialpose", 10)
t = time.time() + 15
while (st["map"] is None or len(st["scans"]) < 5) and time.time() < t: rclpy.spin_once(n, timeout_sec=0.1)
M = st["map"]; W, H, res = M.info.width, M.info.height, M.info.resolution
ox, oy = M.info.origin.position.x, M.info.origin.position.y
g = np.asarray(M.data).reshape(H, W); dist = distance_transform_edt(g < 50) * res
s = st["scans"][-1]; r = np.asarray(s.ranges, float); a = s.angle_min + np.arange(len(r)) * s.angle_increment
ok = np.isfinite(r) & (r > s.range_min) & (r < 8)
bx = -0.04 + r[ok] * np.cos(a[ok] + math.pi / 2); by = r[ok] * np.sin(a[ok] + math.pi / 2)   # base_link frame
def score(x, y, th):
    ci = int((x - ox) / res); cj = int((y - oy) / res)
    if dist[cj, ci] < 0.22: return 0.0, 9.9            # robot body would overlap a wall
    c, sn = math.cos(th), math.sin(th)
    mx = x + c * bx - sn * by; my = y + sn * bx + c * by
    i = ((mx - ox) / res).astype(int); j = ((my - oy) / res).astype(int)
    inside = (i >= 0) & (i < W) & (j >= 0) & (j < H)
    d = np.full(len(mx), 1.0); d[inside] = dist[j[inside], i[inside]]
    return np.mean(d < 0.10), np.median(d)
best = None
for th in np.radians(np.arange(-180, 180, 2)):
    for dx in np.arange(-0.4, 0.41, 0.1):
        for dy in np.arange(-0.4, 0.41, 0.1):
            f, med = score(X0 + dx, Y0 + dy, th)
            if best is None or f > best[0]: best = (f, med, X0 + dx, Y0 + dy, th)
f, med, x, y, th = best
for th2 in np.radians(np.arange(math.degrees(th) - 2, math.degrees(th) + 2.1, 0.5)):   # refine
    for dx in np.arange(-0.08, 0.081, 0.02):
        for dy in np.arange(-0.08, 0.081, 0.02):
            f2, m2 = score(x + dx, y + dy, th2)
            if f2 > f: f, med, bxx = f2, m2, (x + dx, y + dy, th2)
if 'bxx' in dir(): x, y, th = bxx
print(f"best fit: ({x:.2f}, {y:.2f}) heading {math.degrees(th):.0f} deg - {f*100:.0f}% of points within 10 cm, median {med*100:.1f} cm")
# runner-up heading (ambiguity check: best fit at a heading >30 deg away)
alt = max((score(x, y, t2)[0], t2) for t2 in np.radians(np.arange(-180, 180, 2)) if abs((t2 - th + math.pi) % (2*math.pi) - math.pi) > math.radians(30))
print(f"best other heading: {math.degrees(alt[1]):.0f} deg - {alt[0]*100:.0f}%")
if PUBLISH:
    m = PoseWithCovarianceStamped(); m.header.frame_id = "map"; m.header.stamp = n.get_clock().now().to_msg()
    m.pose.pose.position.x, m.pose.pose.position.y = x, y
    m.pose.pose.orientation.z, m.pose.pose.orientation.w = math.sin(th/2), math.cos(th/2)
    cov = [0.0]*36; cov[0] = cov[7] = 0.05**2; cov[35] = math.radians(3)**2; m.pose.covariance = cov
    for _ in range(3): pub.publish(m); rclpy.spin_once(n, timeout_sec=0.3)
    print("published /initialpose")
