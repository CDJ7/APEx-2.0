"""Localisation along a recorded run, from a CLOSED bag (ROBOT_TEST_PLAN §5.2: how test 3.7 run 1 was explained).

    python3 tools/robot_test/bag_loc_fit.py BAG HH:MM:SS HH:MM:SS [STEP_S] [--map MAP.yaml]   # local wall clock

The map: --map (e.g. ros2_ws/src/apex_mapping/Connor_Room101/maps/room101_merged.yaml - the one the robot
localises on), otherwise the live /map (robot.launch.py running). Needs a bag with /tf, /tf_static and /scan
(the §0.3 recording). For one scan every STEP_S it prints AMCL's base pose, the share of far (> 0.7 m) scan points
within 10 cm of a map wall as AMCL placed them, and the best correction (+/-0.6 m, +/-25 deg) - same idea as
loc_monitor.py. A bag being recorded cannot be read: stop the recorder (Ctrl-C) and start a new one first.
Written 2026-12-02.
"""
import sys, math, time, datetime, numpy as np, rclpy, rosbag2_py
from rclpy.serialization import deserialize_message
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from rclpy.duration import Duration
from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage
from tf2_ros import BufferCore
from scipy.ndimage import distance_transform_edt


def wall_clock(hms: str) -> float:
    return datetime.datetime.combine(datetime.date.today(), datetime.time.fromisoformat(hms)).timestamp()


args = sys.argv[1:]
map_yaml = None
if "--map" in args:
    i = args.index("--map"); map_yaml = args[i + 1]; del args[i:i + 2]
bag = args[0]
t0s, t1s = wall_clock(args[1]), wall_clock(args[2])
step = float(args[3]) if len(args) > 3 else 2.0
rclpy.init()
if map_yaml:                              # map file: occupied = darker than occupied_thresh (map_server "trinary")
    import yaml
    from pathlib import Path
    from PIL import Image
    meta = yaml.safe_load(Path(map_yaml).read_text())
    img = np.asarray(Image.open(Path(map_yaml).parent / meta["image"]).convert("L"), dtype=float) / 255.0
    occ = (img if meta.get("negate", 0) else 1.0 - img) > meta.get("occupied_thresh", 0.65)
    occ = occ[::-1]                       # image row 0 = top; grid row 0 = bottom (origin)
    H, W = occ.shape; res = float(meta["resolution"]); ox, oy = float(meta["origin"][0]), float(meta["origin"][1])
    dist = distance_transform_edt(~occ) * res
else:
    n = rclpy.create_node("bag_loc_fit"); st = {}
    n.create_subscription(OccupancyGrid, "/map", lambda m: st.__setitem__("map", m), QoSProfile(
        depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE))
    t = time.time() + 10
    while "map" not in st and time.time() < t:
        rclpy.spin_once(n, timeout_sec=0.1)
    if "map" not in st:
        sys.exit("no /map - give --map MAP.yaml or start robot.launch.py")
    M = st["map"]; W, H, res = M.info.width, M.info.height, M.info.resolution
    ox, oy = M.info.origin.position.x, M.info.origin.position.y
    dist = distance_transform_edt(np.array(M.data).reshape(H, W) < 50) * res

r = rosbag2_py.SequentialReader()
r.open(rosbag2_py.StorageOptions(uri=bag, storage_id="mcap"), rosbag2_py.ConverterOptions("cdr", "cdr"))
r.set_filter(rosbag2_py.StorageFilter(topics=["/tf", "/tf_static", "/scan"]))
buf = BufferCore(Duration(seconds=900)); last = -1e9; scans = []
while r.has_next():                       # all transforms first, then the scans (a scan can arrive before its TF)
    topic, data, ts = r.read_next(); ts *= 1e-9
    if topic == "/tf_static":
        for tr in deserialize_message(data, TFMessage).transforms: buf.set_transform_static(tr, "bag")
    elif topic == "/tf":
        if t0s - 30 < ts < t1s + 5:
            for tr in deserialize_message(data, TFMessage).transforms: buf.set_transform(tr, "bag")
    elif t0s <= ts <= t1s and ts - last >= step:
        last = ts; scans.append((ts, data))


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


for ts, data in scans:
    s = deserialize_message(data, LaserScan); stamp = rclpy.time.Time.from_msg(s.header.stamp)
    try:
        tq = buf.lookup_transform_core("map", s.header.frame_id, stamp).transform
        b = buf.lookup_transform_core("map", "base_link", stamp).transform
    except Exception:
        continue
    yaw = yaw_of(tq.rotation)
    a = s.angle_min + np.arange(len(s.ranges)) * s.angle_increment; rr = np.array(s.ranges)
    ok = np.isfinite(rr) & (rr > 0.7) & (rr < 8)
    lx = rr[ok] * np.cos(a[ok] + yaw); ly = rr[ok] * np.sin(a[ok] + yaw); cx, cy = tq.translation.x, tq.translation.y
    asis = (dist[np.clip(((cy + ly - oy) / res).astype(int), 0, H - 1),
                 np.clip(((cx + lx - ox) / res).astype(int), 0, W - 1)] < 0.10).mean()
    sh = np.arange(-0.6, 0.61, 0.05); best = (0, 0, 0, 0)
    for dr in np.radians(np.arange(-25, 26, 1)):
        c, si = math.cos(dr), math.sin(dr); rx = c * lx - si * ly; ry = si * lx + c * ly
        X = np.clip(((cx + rx[None, None, :] + sh[:, None, None] - ox) / res).astype(int), 0, W - 1)
        Y = np.clip(((cy + ry[None, None, :] + sh[None, :, None] - oy) / res).astype(int), 0, H - 1)
        sc = (dist[Y, X] < 0.10).mean(axis=2); i, j = np.unravel_index(sc.argmax(), sc.shape)
        if sc[i, j] > best[0]:
            best = (sc[i, j], sh[i], sh[j], math.degrees(dr))
    print(time.strftime("%H:%M:%S", time.localtime(ts)),
          f"base ({b.translation.x:6.2f},{b.translation.y:5.2f}) {math.degrees(yaw_of(b.rotation)):6.1f} deg"
          f" | as placed {100 * asis:3.0f}% | best {100 * best[0]:3.0f}% at dx {best[1]:+.2f} dy {best[2]:+.2f}"
          f" rot {best[3]:+.0f}", flush=True)
