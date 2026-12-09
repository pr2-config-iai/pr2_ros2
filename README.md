# pr2_ros2

The ROS 2 Jazzy setup of the IAI PR2, ported from ROS 1 Noetic. This repository is the
workspace-level repository:

- [`pr2_ros2.repos`](pr2_ros2.repos): the repositories and branches that make up the workspace (our
  forks in `pr2-config-iai`, branch `ros-jazzy-main` each, D2).
- [`pr2_ros2_bringup`](pr2_ros2_bringup): the launch files, configuration, map and helper scripts
  that bring up the robot.
- [`scripts/distrobox_env.bash`](scripts/distrobox_env.bash): the shell environment for the ROS 2
  containers.
- [`docs/decisions.md`](docs/decisions.md): every decision of the port and why (D1, D2, ... are
  cited throughout).
- [`docs/open_items.md`](docs/open_items.md): what is still to test on the robot and what is still
  to port.

## Overview

ROS 1 stays installed on both robot computers. ROS 2 runs next to it in a container on each one
(D1). The home directory is shared, so both containers use the same workspace.

| Machine | Container | What runs there |
|---|---|---|
| c1 (`pr2a`) | distrobox `ubuntu2404` (Ubuntu 24.04) | EtherCAT motor chain under ros2_control (1 kHz realtime loop), calibration, all controllers, gripper actions, joystick, power board, torso IMU, EKF, diagnostics, computer monitor, Prosilica, forearm and stereo cameras |
| c2 (`pr2b`) | `ubuntu2404b` (docker, started over ssh) | base Hokuyo (and the tilt Hokuyo), map server and amcl, head Kinect, battery servers, computer monitor, speaker |
| any other computer | | dashboard, RViz, your own nodes: they need `ROS_DOMAIN_ID=1` |

On c1, one launch file starts everything, c2's part included (D34, D35).

The robot is in ROS domain 1 and discovery covers the subnet (D25), so the robot is kept apart from
the other ROS 2 machines on the network, which use domain 0.

## Setup

c1 and c2 are already set up. These steps are for a new or recreated container.

### 1. Containers

- **c1:** a distrobox container `ubuntu2404`
  (`distrobox create --name ubuntu2404 --image ubuntu:24.04`) with ROS 2 Jazzy
  (`ros-jazzy-desktop` from the ROS apt repository), `vcstool`,
  `python3-rosdep` and `python3-colcon-common-extensions`. The realtime loop gets its capabilities
  from a setuid launcher, which is installed in step 4 (D11).
- **c2:** a container `ubuntu2404b` with the same packages. `pr2.launch.py` starts it and runs its
  part there through `ssh pr2b docker exec` (D35). This needs:
  - ssh from c1 to `pr2b` with a key and no prompt (BatchMode);
  - the container's user in the group `audio`, for the speaker: `sudo usermod -aG audio ease`, in
    the container (D62).

  After c2 boots, the container can come up with a read-only `/home`, because docker started before
  the NFS mount. Fix: `distrobox stop ubuntu2404b` (D35).

### 2. Shell environment

`~/.bashrc` is shared with the host, and distrobox copies the host's environment into the container.
For a clean Jazzy environment with the workspace and domain 1 in container shells (D13, D15, D16,
D25), add this at the end of `~/.bashrc`. Adjust the path to the workspace:

```bash
if [ -n "$CONTAINER_ID" ] && [ -f ~/workspace/ros2_ws/src/pr2_ros2/scripts/distrobox_env.bash ]; then
  source ~/workspace/ros2_ws/src/pr2_ros2/scripts/distrobox_env.bash
fi
```

Wrap host-only lines that fail in the container, such as sourcing ROS 1, in
`if [ -z "$CONTAINER_ID" ]; then ... fi`. This is already done on c1.

### 3. Workspace

In a new container shell:

```bash
mkdir -p ~/workspace/ros2_ws/src && cd ~/workspace/ros2_ws/src
git clone -b ros-jazzy-main https://github.com/pr2-config-iai/pr2_ros2.git
vcs import < pr2_ros2/pr2_ros2.repos
cd ~/workspace/ros2_ws
rosdep install --from-paths src --ignore-src -y     # in both containers
colcon build
```

Run `rosdep install` in **both** containers: each one needs the dependencies of what runs there.
`rosdep` installs most of them. Check these in particular:

- c1: `ros-jazzy-robot-localization`, `ros-jazzy-stereo-image-proc` (stereo cameras, D71);
- c2: `ros-jazzy-urg-node`, `ros-jazzy-nav2-amcl`, `ros-jazzy-nav2-map-server`,
  `ros-jazzy-nav2-lifecycle-manager`, `libfreenect-dev`, `ros-jazzy-camera-info-manager`,
  `ros-jazzy-image-proc`, `ros-jazzy-depth-image-proc`, `ros-jazzy-image-transport-plugins`, and the
  speaker's `festival`, `festvox-kallpc16k` and the GStreamer packages listed in D62;
- both: `sysstat` and `ntpsec-ntpdate`, for the computer monitors (D44).

Build on one machine only. The build is shared through the home directory.

### 4. Realtime launcher (c1, once per container)

```bash
~/workspace/ros2_ws/src/pr2_ethercat_drivers/pr2_ros2_control/tools/install_pr2_rt.sh   # needs sudo
```

This installs `pr2-rt`/`pr2-rt-exec`, which give the realtime loop `CAP_NET_RAW`, `CAP_IPC_LOCK` and
`CAP_SYS_NICE` without `setcap` after each build (D11).

### 5. Sounds (optional)

The launch plays its sounds from `~/pr2_sounds/`, with a folder per cue: `waiting/` (elevator music
until the robot is ready), `ding/`, `ready/` and `shutdown/` (a scream on Ctrl-C). It draws one file
at random from each folder (D64, D67, D70). The free sounds are in
[`pr2_ros2_bringup/sounds`](pr2_ros2_bringup/sounds). See its README for what to copy where. A
missing folder means no sound for that cue (the ready cue falls back to a bell).

### Another computer (dashboard, RViz)

You only need Jazzy, a build of the packages you use (for the dashboard: `rqt_pr2_dashboard`,
`pr2_msgs` and `pr2_power_board`), and:

```bash
export ROS_DOMAIN_ID=1
```

After changing it, run `ros2 daemon stop` once.

## Usage

### Starting the robot

On c1, in a container shell (`distrobox enter ubuntu2404`):

```bash
ros2 launch pr2_ros2_bringup pr2.launch.py
```

What happens:

1. The motor chain comes up read-only and halted. Power board, diagnostics, IMU, EKF and c2's part
   start too. The speaker plays elevator music.
2. `calibrate_pr2.py` calibrates the joints whose motor boards have no offset, which is the case
   only after a power cycle. Otherwise nothing moves (D47). **After a power cycle the arms, torso,
   head and casters move:** keep the space around the robot clear.
3. The controllers are loaded and take over from the calibration's hold controllers in one switch
   (D69).
4. The log prints `PR2 is ready`, or names the controllers that did not start. Then a ding plays,
   followed by the ready sound.
5. The motors stay halted until the **e-stop is released**. Releasing it switches the breakers on,
   restarts the controllers and resets the motors (D18, D26).

Ctrl-C stops everything, c2's part included.

Before releasing the e-stop after the arms were moved by hand, check that every joint is inside its
soft limits. Otherwise the safety code pushes it back hard (`~/pr2_limit_check.py` on c1;
open_items 9).

### Common variants

```bash
ros2 launch pr2_ros2_bringup pr2.launch.py -s                         # all arguments
ros2 launch pr2_ros2_bringup pr2.launch.py silent:=true               # no sound cues
ros2 launch pr2_ros2_bringup pr2.launch.py prosilica:=true            # Prosilica (off by default)
ros2 launch pr2_ros2_bringup pr2.launch.py forearm_cameras:=true      # forearm cameras and triggers
ros2 launch pr2_ros2_bringup pr2.launch.py stereo_cameras:=true       # stereo cameras, projector (do not look into it)
ros2 launch pr2_ros2_bringup pr2.launch.py force_calibration:=true    # calibrate even if the boards have offsets
ros2 launch pr2_ros2_bringup pr2.launch.py commanding_enabled:=false start_controllers:=false   # read-only
ros2 launch pr2_ros2_bringup pr2.launch.py start_controllers:=false teleop:=false \
    commanded_joints:=head_pan_joint,head_tilt_joint max_effort_fraction:=0.6       # one group, for tests
ros2 launch pr2_ros2_bringup pr2.launch.py hokuyos:=false localization:=false kinect:=false \
    batteries:=false computer_monitor:=false sound:=false                           # without c2
```

Without c2, its part can be started by hand on c2 with
`ros2 launch pr2_ros2_bringup c2.launch.py`.

### Interfaces

The topics and actions match ROS 1 wherever the robot had them.

| What | Interface |
|---|---|
| Arms, torso, head | velocity controllers `r_arm_velocity_controller`, `l_arm_velocity_controller`, `torso_velocity_controller`, `head_velocity_controller`. Velocity references go on `/<controller>/reference` (`control_msgs/MultiDOFCommand`). They hold zero velocity until the first reference, and again 0.2 s after the last one (D40). ROS 1's trajectory controllers and `point_head_action` are not ported (D39) |
| Base | `/base_controller/command` (`geometry_msgs/Twist`), odometry from `base_odometry`. There is no command mux (D53) |
| Grippers | actions `/r_gripper_controller/gripper_action` and `/l_gripper_controller/gripper_action`, or `/<side>_gripper_controller/command` |
| Joint states, TF | `/joint_states` (all 45 joints), `robot_state_publisher`. The EKF publishes `odom_combined` -> `base_footprint` (D36, D43), amcl publishes `map` -> `odom_combined` |
| Localization | set the initial pose with RViz's "2D Pose Estimate". RViz's Map display needs Durability Policy *Transient Local* (D36) |
| Base laser | `/base_scan` (40 Hz) |
| Head Kinect | under `/kinect_head` (ROS 1's topics). Its point clouds reach other machines at only about 3 Hz: use the images across machines (D37) |
| Torso IMU | `/torso_lift_imu/data` |
| Left wrist F/T | `/l_wrist_ft/wrench` (external wrench) and `wrench_unbiased`. **Tare before each use:** `/l_wrist_ft/tare` (in memory only, D52). Calibration: open_items 8 |
| Power, batteries | `/power_state`, `/power_board/state` |
| Speaker | `ros2 run sound_play say.py 'Hello' voice_kal_diphone 1.0`, `ros2 run sound_play playbuiltin.py 2 1.0`. Stop a loop with `ros2 topic pub --once -w 1 /robotsound sound_play_msgs/msg/SoundRequest "{sound: -1, command: 0}"`, not with `shutup.py`, which crashes (D62) |
| Cameras | Prosilica, forearm and stereo cameras on c1, with ROS 1's topic names (D55 to D58, D71) |

The **joystick** is the DS4 on `/dev/input/js0`:

- **Base:** hold L1 (deadman). The right stick drives, the left stick turns, R1 goes faster.
- **Head:** hold L1 and L2, then pan and tilt with the right stick.
- **Torso:** hold L1, then button 2 moves up and button 1 moves down.
- **Grippers:** button 0 opens and button 3 closes, both grippers at once, without a deadman.

### Dashboard and diagnostics

Run this anywhere in domain 1:

```bash
ros2 run rqt_pr2_dashboard rqt_pr2_dashboard
```

The dashboard has the motors (Reset motors / Halt motors), the breakers, the runstops, the battery
and the aggregated diagnostics, as in ROS 1 (D14, D38).

### Things to know

- **Do not calibrate with ROS 1** while the right wrist roll flag has gaps: ROS 1's search can set
  it off by 80 to 143° (D47). ROS 2's calibration handles this.
- **Do not run `motorconf_read --dump`** (D63). To replace a motor board, see D68.
- Start or stop nothing (`ros2` commands included) during a fast base goal. Starting processes can
  stall the EKF and the odometry for about 0.34 s (open_items 4).
- The motor chain under ros2_control, its own launch file and test tools are documented in
  [`pr2_ethercat_drivers/pr2_ros2_control`](https://github.com/pr2-config-iai/pr2_ethercat_drivers/tree/ros-jazzy-main/pr2_ros2_control).

## Status

Everything that ROS 1 started on the robot runs under ROS 2, except the items in "To port" of
[`docs/open_items.md`](docs/open_items.md): `laser_tilt_controller`, `runtime_logger`,
`fingertip_pressure` and the Orbbec/Astra. That file also lists the tests that are still open on
the robot.

| Part | State |
|---|---|
| EtherCAT, ros2_control, commanding | ported. `/joint_states` match ROS 1. Arms (30 % effort), torso and head (60 %) under velocity control, base and grippers as in ROS 1 (D20 to D34, D40). More loop overruns than in D34, cause unknown (open_items 9) |
| Calibration | ported, run on the robot after a power cycle (D47, D68, D69) |
| Dashboard, diagnostics, power board, e-stop auto restart | ported, verified (D14, D17, D18, D46) |
| Base Hokuyo, localization, EKF, torso IMU | verified while driving (D35, D36, D41 to D43). Tilt Hokuyo driver not yet run |
| Head Kinect | ported, registered point cloud at 10 Hz (D37) |
| Batteries, computer monitors | ported (D38, D44). Some checks still open (open_items 5, 6) |
| Speaker, sound cues | verified (D62, D64, D67, D70) |
| Left wrist F/T sensor | verified, with a force correction (D48 to D52, D65) |
| Joystick | base, grippers, head and torso, verified (D32, D33, D61) |
| Prosilica | verified, 2448x2050 at 2 Hz (D55) |
| Forearm cameras | on c1's `eth0`. forearm_r streams at 25 Hz, forearm_l gives no image yet (D71) |
| Stereo cameras, projector | verified on the robot: images, disparity, the projector including off and motor release. Point clouds not yet checked (D58, D71) |
| Kinect 2, motorconf | dropped (D63, D66) |
| Orbbec/Astra | not started |

## Known issues on the ROS 1 side

- **The ROS 1 realtime loop does not use the `ethercat_hardware` built in `pr2_fixes`.**
  - `pr2-grant` gives the `pr2_ethercat` copy file capabilities, so the dynamic loader ignores
    `LD_LIBRARY_PATH`.
  - The binary's RPATH only contains `/opt/ros/noetic/lib`, so it loads the stock Noetic
    `libethercat_hardware.so`.
  - Seen in ROS 1's diagnostics (2026-11-20): `Timeout (us): 20000` and `Max PD Retries: 5`,
    instead of the 5000 µs / 40 retries from the "Change timeouts" commit `e861fde`.
  - Other `pr2_fixes` libraries that `pr2_ethercat` links directly are likely affected the same
    way. Controllers are not: they are loaded by full path.
