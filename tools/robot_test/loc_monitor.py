"""Live localisation monitor: every 2 s, how far the scan must be moved to fit the map (ROBOT_TEST_PLAN §3.7, §4).

    python3 tools/robot_test/loc_monitor.py [SECONDS]        # default 600; one line every 2 s

For each scan it takes AMCL's pose (map -> lidar), drops returns nearer than 0.7 m (boxes, people, the robot
itself) and searches +/-0.6 m and +/-20 deg for the shift that puts most scan points within 10 cm of a map wall.
"correction" = that shift: a few cm is normal; a correction that GROWS while driving means AMCL is drifting
(2026-12-02, test 3.7: 42 cm / 8 deg by the boxes before the fix in nav2_robot.yaml). "best fit" low everywhere =
the room differs from the map there. Read-only: subscribes to /map, /scan and TF, publishes nothing.
Start it a few seconds BEFORE a goal (several new nodes at once can stall the robot's data, §6).
Written 2026-12-02.
"""
import sys, math, time, numpy as np, rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy, qos_profile_sensor_data
from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import LaserScan
from tf2_ros import Buffer, TransformListener
from scipy.ndimage import distance_transform_edt
rclpy.init(); n = rclpy.create_node("livefit"); st = {}
n.create_subscription(OccupancyGrid, "/map", lambda m: st.__setitem__("map", m), QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE))
n.create_subscription(LaserScan, "/scan", lambda m: st.__setitem__("scan", m), qos_profile_sensor_data)
buf = Buffer(); TransformListener(buf, n)
while "map" not in st or "scan" not in st: rclpy.spin_once(n, timeout_sec=0.1)
M = st["map"]; W, H, res = M.info.width, M.info.height, M.info.resolution; ox, oy = M.info.origin.position.x, M.info.origin.position.y
dist = distance_transform_edt(np.array(M.data).reshape(H, W) < 50) * res
end = time.time() + (float(sys.argv[1]) if len(sys.argv) > 1 else 600.0); nxt = 0
while time.time() < end:
    rclpy.spin_once(n, timeout_sec=0.05)
    if time.time() < nxt: continue
    s = st["scan"]
    try:
        tf = buf.lookup_transform("map", s.header.frame_id, rclpy.time.Time.from_msg(s.header.stamp))
        b = buf.lookup_transform("map", "base_link", rclpy.time.Time.from_msg(s.header.stamp)).transform
    except Exception: continue
    nxt = time.time() + 2.0
    tq = tf.transform; q = tq.rotation; yaw = math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
    bq = b.rotation; byaw = math.degrees(math.atan2(2*(bq.w*bq.z+bq.x*bq.y), 1-2*(bq.y*bq.y+bq.z*bq.z)))
    a = s.angle_min + np.arange(len(s.ranges))*s.angle_increment; rr = np.array(s.ranges); ok = np.isfinite(rr) & (rr > 0.7) & (rr < 8)
    lx = rr[ok]*np.cos(a[ok]+yaw); ly = rr[ok]*np.sin(a[ok]+yaw); cx, cy = tq.translation.x, tq.translation.y
    sh = np.arange(-0.6, 0.61, 0.05); best = (0, 0, 0, 0)
    for dr in np.radians(np.arange(-20, 21, 1)):
        c, si = math.cos(dr), math.sin(dr); rx = c*lx - si*ly; ry = si*lx + c*ly
        X = np.clip(((cx + rx[None,None,:] + sh[:,None,None] - ox)/res).astype(int), 0, W-1)
        Y = np.clip(((cy + ry[None,None,:] + sh[None,:,None] - oy)/res).astype(int), 0, H-1)
        sc = (dist[Y, X] < 0.10).mean(axis=2); i, j = np.unravel_index(sc.argmax(), sc.shape)
        if sc[i, j] > best[0]: best = (sc[i, j], sh[i], sh[j], math.degrees(dr))
    err = math.hypot(best[1], best[2])
    print(time.strftime("%H:%M:%S"), f"base ({b.translation.x:6.2f},{b.translation.y:5.2f}) {byaw:6.1f} | correction {100*err:3.0f} cm (dx {best[1]:+.2f} dy {best[2]:+.2f}) rot {best[3]:+3.0f} deg | best fit {100*best[0]:3.0f}%", flush=True)
