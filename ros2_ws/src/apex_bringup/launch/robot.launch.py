"""Real TurtleBot 4 on the lab router: localization + Nav2 (on the station laptop) + the APEx stack.

    # Room 101 (default): the team's merged map + the route layout (stations 1-3, drop-off, dock)
    ros2 launch apex_bringup robot.launch.py
    # the old lab.yaml loop with a map aligned by align_map:
    ros2 launch apex_bringup robot.launch.py site:=lab map:=$HOME/apex_maps/room101_lab.yaml \
        keepout_mask:=<share>/maps/apex_lab_keepout.yaml
    #    ... cell:=sim to use the cell simulator until the PLC is connected (default),
    #        cell:=plc for the real FlexBase PLC (network_lab.yaml address), tilt:=none (default)
    #        while the tilt tray is being built - damaged parts use the manual return - and
    #        tilt:=robot once tilt_platform runs on the robot.

**UNTESTED on the real robot** - written from the TurtleBot 4 Jazzy launch files; see
docs/TURTLEBOT_STATUS.md for the bring-up checklist. Uses ``use_sim_time:=false``, the
orchestrator's Nav2 adapter, and sets the initial pose at the dock (site room101: the dock stop pose in
``maps/apex_lab/zones.yaml`` = ``Connor_Room101/blueprint/room101_dock.yaml``) - the robot must start on
its dock. With site:=lab the map must be aligned to the lab.yaml frame (align_map).

DDS: unless FASTRTPS_DEFAULT_PROFILES_FILE is already set, the nodes started here use
``config/fastdds_lab_laptop.xml`` (UDP only on the laptop's lab address 192.168.0.2 + shared memory).
Without it the robot sends every /tf and /scan sample to each of the laptop's three addresses, once per
subscribing process, and its Wi-Fi saturates under Nav2 (2026-12-01: TF arrived in bursts and Nav2's
bring-up timed out). ``dds_profile:=''`` turns this off; export the same variable in the terminals for
RViz, the ros2 CLI and the station HMI.
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, IncludeLaunchDescription, LogInfo, OpaqueFunction,
                            SetEnvironmentVariable, TimerAction)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration

from apex_bringup.nav2_params import localization_params, merged_params


def _dds_profile(context, *args, **kwargs):
    """Point Fast DDS at the lab-laptop profile for every node started by this launch (unless set already)."""
    profile = LaunchConfiguration("dds_profile").perform(context)
    current = os.environ.get("FASTRTPS_DEFAULT_PROFILES_FILE", "")
    if current:
        return [LogInfo(msg=f"DDS profile from the environment: {current}")]
    if not profile:
        return [LogInfo(msg="DDS profile: none (all laptop interfaces - may saturate the robot's Wi-Fi)")]
    return [SetEnvironmentVariable("FASTRTPS_DEFAULT_PROFILES_FILE", profile),
            LogInfo(msg=f"DDS profile: {profile}")]


def _setup(context, *args, **kwargs):
    share = get_package_share_directory("apex_bringup")
    tb4_nav = get_package_share_directory("turtlebot4_navigation")
    ns = LaunchConfiguration("namespace")
    cell = LaunchConfiguration("cell").perform(context)
    keepout = LaunchConfiguration("keepout").perform(context) == "true"
    site = LaunchConfiguration("site").perform(context)
    # the robot starts on its dock: AMCL's initial pose (Room 101: zones.yaml dock; lab: lab.yaml dock)
    if site == "room101":
        from apex_bringup.site import Site
        dock = next(z for z in Site.load().zones.values() if z.kind == "dock").stop
    else:
        from apex_bringup.lab_model import LabModel
        d = LabModel.load().poses["dock"]
        dock = (d.x, d.y, d.yaw)
    overrides = [os.path.join(share, "config", "nav2_overrides.yaml")]
    if site == "room101":                 # 20 cm stop zone + slowdown zone, lidar + OAK-D depth
        overrides.append(os.path.join(share, "config", "nav2_room101.yaml"))
    if keepout:
        overrides.append(os.path.join(share, "config", "nav2_keepout.yaml"))
    # real robot only: Collision Monitor without base-shift correction (Create 3 odom arrives late; RA-23)
    overrides.append(os.path.join(share, "config", "nav2_robot.yaml"))
    nav2_params = merged_params(os.path.join(tb4_nav, "config", "nav2.yaml"), overrides)
    keepout_servers = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(share, "launch", "keepout.launch.py")),
        launch_arguments=[("use_sim_time", "false"), ("mask", LaunchConfiguration("keepout_mask"))],
        condition=IfCondition(LaunchConfiguration("keepout")))
    localization = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(tb4_nav, "launch", "localization.launch.py")),
        launch_arguments=[("use_sim_time", "false"), ("namespace", ns), ("map", LaunchConfiguration("map")),
                          ("params", str(localization_params(os.path.join(tb4_nav, "config", "localization.yaml"),
                                                             dock, overrides=[os.path.join(share, "config", "nav2_robot.yaml")])))])
    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(tb4_nav, "launch", "nav2.launch.py")),
        launch_arguments=[("use_sim_time", "false"), ("namespace", ns), ("params_file", str(nav2_params))])
    apex = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(share, "launch", "apex.launch.py")),
        launch_arguments=[("network", "lab"), ("use_sim_time", "false"), ("nav_backend", "nav2"), ("site", site),
                          ("cell_sim", "true" if cell == "sim" else "false"),
                          ("backend", "sim" if cell == "sim" else "logix"),
                          ("tilt", LaunchConfiguration("tilt")), ("namespace", ns)])
    return [localization, TimerAction(period=4.0, actions=[keepout_servers]), TimerAction(period=5.0, actions=[nav2]),
            TimerAction(period=10.0, actions=[apex])]


def generate_launch_description() -> LaunchDescription:
    share = get_package_share_directory("apex_bringup")
    return LaunchDescription([
        DeclareLaunchArgument("site", default_value="room101", choices=["room101", "lab"],
                              description="room101 = Room 101 map + route layout (stations 1-3) | lab = old loop"),
        DeclareLaunchArgument("map", default_value=os.path.join(get_package_share_directory("apex_mapping"),
                                                                "Connor_Room101", "maps", "room101_merged.yaml"),
                              description="map yaml - Room 101 merged map (the route layout is in its frame)"),
        DeclareLaunchArgument("cell", default_value="sim", choices=["sim", "plc"],
                              description="sim = apex_cell_sim until the PLC is connected; plc = real FlexBase"),
        DeclareLaunchArgument("tilt", default_value="none", choices=["sim", "robot", "none"],
                              description="none = no tilt tray yet (manual damaged-part return) | robot = "
                                          "tilt_platform runs on the TurtleBot | sim = simulated tray on this PC"),
        DeclareLaunchArgument("keepout", default_value="true", choices=["true", "false"],
                              description="Nav2 keepout filter with keepout_mask (default: Room 101 preferred-path "
                                          "mask + FlexBase keepout, same frame as the default map)"),
        DeclareLaunchArgument("keepout_mask", default_value=os.path.join(share, "maps", "apex_lab",
                                                                         "preferred_path_mask.yaml"),
                              description="keepout mask in the same frame as map:="),
        DeclareLaunchArgument("namespace", default_value=""),
        DeclareLaunchArgument("dds_profile", default_value=os.path.join(share, "config", "fastdds_lab_laptop.xml"),
                              description="Fast DDS profile for the nodes started here (used when FASTRTPS_DEFAULT_PROFILES_FILE is not set); '' = none"),
        OpaqueFunction(function=_dds_profile),
        OpaqueFunction(function=_setup),
    ])
