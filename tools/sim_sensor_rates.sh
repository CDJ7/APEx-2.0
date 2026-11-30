#!/usr/bin/env bash
# Lower the TurtleBot 4 / Create 3 simulated sensor rates for machines WITHOUT a GPU.
#
#   tools/sim_sensor_rates.sh slow       # lidar 10 Hz, depth camera 10 Hz, cliff + IR 5 Hz,
#                                        # simulated wheel controller accepts commands up to 2.0 s old
#   tools/sim_sensor_rates.sh restore    # put the installed originals back
#
# Gazebo renders the RPLIDAR, the 4 cliff and 7 IR sensors (gpu_lidar, 62 Hz each) and the OAK-D
# (rgbd camera, 30 Hz). Without a GPU (software OpenGL, e.g. a cloud VM) that runs the simulation at
# ~1-2 % of real time. The real RPLIDAR A1 turns at 8-10 Hz, so 10 Hz is still realistic for Nav2 and
# the Collision Monitor. This edits the INSTALLED description packages of the active ROS environment
# (backups *.orig next to them) - never the repository, never the robot. Not needed with a GPU.
#
# Simulated wheel controller (irobot_create_control/config/control.yaml, Gazebo ros2_control diff drive):
# it drops every velocity command whose stamp is more than cmd_vel_timeout (0.5 s) behind the sim clock.
# On a CPU-only PC the commands reach it 0.5-1.5 s late (Gazebo run 2026-11-30: 278 drop warnings in one
# scenario, median 0.93 s), so the simulated robot stood still for minutes and Nav2 "failed to make
# progress" in the narrowest corridor. "slow" raises it to 2.0 s IN THE SIMULATION ONLY - the real
# Create 3 runs its own firmware and never reads this file; the Collision Monitor still stops on fresh
# lidar data (sim-only relaxation, same as the depth source_timeout in config/nav2_sim_slow.yaml).
set -euo pipefail
P="${CONDA_PREFIX:-/opt/ros/jazzy}/share"
files=("$P/turtlebot4_description/urdf/sensors/rplidar.urdf.xacro"
       "$P/turtlebot4_description/urdf/sensors/oakd.urdf.xacro"
       "$P/irobot_create_description/urdf/sensors/cliff_sensor.urdf.xacro"
       "$P/irobot_create_description/urdf/sensors/ir_intensity.urdf.xacro"
       "$P/irobot_create_control/config/control.yaml")
case "${1:-}" in
  slow)
    for f in "${files[@]}"; do [ -f "$f.orig" ] || cp "$f" "$f.orig"; cp "$f.orig" "$f"; done
    sed -i 's/update_rate="62.0"/update_rate="10.0"/' "${files[0]}"
    sed -i 's#<update_rate>30</update_rate>#<update_rate>10</update_rate>#' "${files[1]}"
    sed -i 's/update_rate:=62.0/update_rate:=5.0/; s/update_rate="62.0"/update_rate="5.0"/; s/\(name="update_rate" *value=\)"62"/\1"5"/' "${files[2]}" "${files[3]}"
    sed -i 's/cmd_vel_timeout: 0.5$/cmd_vel_timeout: 2.0/' "${files[4]}"
    grep -n "update_rate\|cmd_vel_timeout" "${files[@]}" | grep -v '\${' ;;
  restore)
    for f in "${files[@]}"; do [ -f "$f.orig" ] && mv "$f.orig" "$f"; done; echo restored ;;
  *) echo "usage: $0 slow|restore"; exit 2 ;;
esac
