"""Gazebo Harmonic + TurtleBot 4 + localization + Nav2 in Room 101 (or the original lab layout).

    ros2 launch apex_bringup sim.launch.py                               # Room 101, no obstacles
    ros2 launch apex_bringup sim.launch.py scenario:=blocked_top rviz:=true
    ros2 launch apex_bringup sim.launch.py site:=lab world:=apex_lab_blocked_north     # the old lab.yaml loop

site:=room101 (default): world ``worlds/apex_room101[_<scenario>].sdf`` built from the team's Room 101
map (generate_site.py), localization on that same map (``room101_merged.yaml``, map frame = room
frame), the preferred-path mask (+ FlexBase keepout) as the Nav2 keepout filter mask, the 20 cm stop
zone (``config/nav2_room101.yaml``), robot spawned on the dock (``zones.yaml`` dock stop pose).
Scenarios: ``maps/apex_lab/scenarios.yaml`` (normal, obstacle, blocked_top, blocked_bottom,
blocked_both, blocked_spur, stop_distance).

Why not ``turtlebot4_gz_bringup turtlebot4_gz.launch.py world:=...``? Its sim.launch.py
*overwrites* GZ_SIM_RESOURCE_PATH (so it cannot find our worlds) and the ROS-Gazebo bridge
uses the ``world`` argument as the Gazebo world NAME. So we start Gazebo ourselves with the
same resource/GUI paths plus ours, and include ``turtlebot4_spawn.launch.py`` with
``world:=apex_lab`` (the name inside every generated SDF). The robot starts docked at the
``dock`` pose from lab.yaml. Localization uses our generated map; Nav2 uses TurtleBot 4's
nav2.yaml with config/nav2_overrides.yaml merged on top.
"""

import math
import os
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, GroupAction, IncludeLaunchDescription, OpaqueFunction,
                            SetEnvironmentVariable, TimerAction)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from apex_bringup.lab_model import LabModel
from apex_bringup.nav2_params import localization_params, merged_params

ARGS = [
    DeclareLaunchArgument("site", default_value="room101", choices=["room101", "lab"],
                          description="room101 = Room 101 map + route layout | lab = the original lab.yaml loop"),
    DeclareLaunchArgument("scenario", default_value="normal",
                          description="room101 only: normal | obstacle | blocked_top | blocked_bottom | blocked_both | "
                                      "blocked_spur | stop_distance"),
    DeclareLaunchArgument("world", default_value="",
                          description="site lab: apex_lab | apex_lab_obstacles | apex_lab_blocked_north | "
                                      "apex_lab_blocked_south (room101 picks its world from scenario)"),
    DeclareLaunchArgument("rviz", default_value="false", choices=["true", "false"]),
    DeclareLaunchArgument("nav2", default_value="true", choices=["true", "false"]),
    DeclareLaunchArgument("localization", default_value="true", choices=["true", "false"]),
    DeclareLaunchArgument("model", default_value="standard", choices=["standard", "lite"]),
    DeclareLaunchArgument("namespace", default_value=""),
    DeclareLaunchArgument("slow_pc", default_value="false", choices=["true", "false"],
                          description="true = CPU-only machine: let the OAK-D depth source be up to 5 s old in the "
                                      "Collision Monitor (config/nav2_sim_slow.yaml, simulation only)"),
    DeclareLaunchArgument("headless", default_value="false", choices=["true", "false"],
                          description="true = no Gazebo GUI (server only)"),
    DeclareLaunchArgument("keepout", default_value="true", choices=["true", "false"],
                          description="Nav2 keepout filter: room101 = preferred-path mask + FlexBase keepout, "
                                      "lab = keepout round the FlexBase island"),
]


def _setup(context, *args, **kwargs):
    share = Path(get_package_share_directory("apex_bringup"))
    tb4_gz = get_package_share_directory("turtlebot4_gz_bringup")
    tb4_nav = get_package_share_directory("turtlebot4_navigation")
    create_gz = get_package_share_directory("irobot_create_gz_bringup")
    tb4_desc = get_package_share_directory("turtlebot4_description")
    create_desc = get_package_share_directory("irobot_create_description")
    tb4_gui = get_package_share_directory("turtlebot4_gz_gui_plugins")
    create_plugins = get_package_share_directory("irobot_create_gz_plugins")
    ros_gz_sim = get_package_share_directory("ros_gz_sim")

    lab = LabModel.load(share / "config" / "lab.yaml")
    site_name = LaunchConfiguration("site").perform(context)
    if site_name == "room101":
        from apex_bringup.site import Site
        site = Site.load()
        scenario = LaunchConfiguration("scenario").perform(context)
        world = "apex_room101" if scenario in ("", "normal") else f"apex_room101_{scenario}"
        world_name = "apex_room101"
        dx, dy, dyaw = next(z for z in site.zones.values() if z.kind == "dock").stop
        map_yaml = site.map_path
        mask_yaml = share / "maps" / "apex_lab" / "preferred_path_mask.yaml"
        site_overrides = [share / "config" / "nav2_room101.yaml"]
    else:
        world = LaunchConfiguration("world").perform(context) or "apex_lab"
        world_name = lab.world_name
        d = lab.poses["dock"]
        dx, dy, dyaw = d.x, d.y, d.yaw
        map_yaml = share / "maps" / "apex_lab.yaml"
        mask_yaml = share / "maps" / "apex_lab_keepout.yaml"
        site_overrides = []
    world_file = share / "worlds" / f"{world}.sdf"
    if not world_file.exists():
        raise FileNotFoundError(f"{world_file} - run generate_site / generate_lab and rebuild")
    model = LaunchConfiguration("model").perform(context)
    headless = LaunchConfiguration("headless").perform(context) == "true"

    env = [
        SetEnvironmentVariable("GZ_SIM_RESOURCE_PATH", ":".join([
            str(share / "worlds"), os.path.join(tb4_gz, "worlds"), os.path.join(create_gz, "worlds"),
            str(Path(tb4_desc).parent.resolve()), str(Path(create_desc).parent.resolve())])),
        SetEnvironmentVariable("GZ_GUI_PLUGIN_PATH", ":".join([
            os.path.join(tb4_gui, "lib"), os.path.join(create_plugins, "lib")])),
    ]
    gz_args = f"{world_file} -r -v 3"
    gz_args += " -s" if headless else f" --gui-config {os.path.join(tb4_gz, 'gui', model, 'gui.config')}"
    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(ros_gz_sim, "launch", "gz_sim.launch.py")),
        launch_arguments=[("gz_args", gz_args)])

    spawn = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(tb4_gz, "launch", "turtlebot4_spawn.launch.py")),
        launch_arguments=[("world", world_name), ("namespace", LaunchConfiguration("namespace")),
                          ("rviz", LaunchConfiguration("rviz")), ("model", model),
                          ("x", str(dx)), ("y", str(dy)), ("z", "0.0"),
                          ("yaw", str(dyaw)),
                          ("localization", "false"), ("slam", "false"), ("nav2", "false")])

    localization = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(tb4_nav, "launch", "localization.launch.py")),
        launch_arguments=[("use_sim_time", "true"), ("namespace", LaunchConfiguration("namespace")),
                          ("map", str(map_yaml)),
                          ("params", str(localization_params(os.path.join(tb4_nav, "config", "localization.yaml"),
                                                             (dx, dy, dyaw))))],
        condition=IfCondition(LaunchConfiguration("localization")))

    keepout = LaunchConfiguration("keepout").perform(context) == "true"
    overrides = ([share / "config" / "nav2_overrides.yaml"] + site_overrides
                 + ([share / "config" / "nav2_keepout.yaml"] if keepout else []))
    if LaunchConfiguration("slow_pc").perform(context) == "true":
        overrides.append(share / "config" / "nav2_sim_slow.yaml")
    nav2_params = merged_params(os.path.join(tb4_nav, "config", "nav2.yaml"), overrides)
    keepout_servers = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(share / "launch" / "keepout.launch.py")),
        launch_arguments=[("use_sim_time", "true"), ("mask", str(mask_yaml))],
        condition=IfCondition(LaunchConfiguration("keepout")))
    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(tb4_nav, "launch", "nav2.launch.py")),
        launch_arguments=[("use_sim_time", "true"), ("namespace", LaunchConfiguration("namespace")),
                          ("params_file", str(nav2_params))],
        condition=IfCondition(LaunchConfiguration("nav2")))

    # localization + Nav2 after the robot exists (same idea as turtlebot4_spawn's own delays)
    # The spawn include gets localization:=false nav2:=false (it must not start its own). Launch arguments of
    # an include leak into the parent context unless scoped - without this GroupAction our own
    # localization / nav2 includes below would see "false" and silently never start.
    spawn = GroupAction([spawn], scoped=True)
    # /clock from Gazebo (turtlebot4_gz_bringup's sim.launch.py starts this; we replace that file, so we must
    # too) - without it every use_sim_time node (controllers, odometry TF, AMCL, Nav2) waits forever
    clock_bridge = Node(package="ros_gz_bridge", executable="parameter_bridge", name="clock_bridge", output="screen",
                        arguments=["/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock"])
    return env + [gazebo, clock_bridge, spawn, TimerAction(period=8.0, actions=[GroupAction([localization])]),
                  TimerAction(period=10.0, actions=[GroupAction([keepout_servers])]),
                  TimerAction(period=12.0, actions=[GroupAction([nav2])])]


def generate_launch_description() -> LaunchDescription:
    ld = LaunchDescription(ARGS)
    ld.add_action(OpaqueFunction(function=_setup))
    return ld
