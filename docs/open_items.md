# Open items of the ROS 2 port

Collected from [`decisions.md`](decisions.md) (D1 to D51) and the comparison with what ROS 1's
`robot.launch`, `pr2.launch` and `pr2-c2.launch` (pr2_fixes) start. Strike an item when it is
done and note where (a D entry or a commit). Open development work that ROS 1 never had (velocity
feedforward, tuning) is not listed here; it is in D28, D30 and D31.

## To test on the running robot

Ported and tested offline or only partly on the robot.

1. **Calibration (D47).** Not run on the robot yet. The checklist is at the end of D47. In short:
   - a relaunch without a power cycle must not recalibrate;
   - after a power cycle, a supervised full calibration;
   - an interrupted calibration;
   - `calibrate_pr2.py --recalibrate`;
   - the wrist roll flag measurement, then the fix.
2. **IMU and EKF while driving (D42, D43).** The IMU driver was tested on the robot. In the EKF,
   only standstill was tested. Still to do:
   - Turn the base in place, e.g. 90° with the joystick.
   - Check the sign and rate of the yaw in `/odometry/filtered` against the odometry and the IMU.
   - Check that the filtered yaw follows the IMU while turning and `imu_standstill_gate` passes
     the messages through.
   - Ideally, the same turn under ROS 1 for comparison.
3. **Localization while driving (D36).** amcl was checked at standstill only. Drive a round in the
   map and check that `map` -> `odom_combined` stays consistent.
4. **EKF at 100 Hz with Giskard (D41).** Repeat the base goals that overshot by 9 to 11 mm at
   30 Hz, and check the overshoot.
5. **Computer monitors from `pr2.launch.py` with c2 (D44).** Tested only node by node and on c1
   alone. Check that the Computers group is complete with c2 running.
6. **Batteries (D38):**
   - the depth-1 `power_state` change was built after the robot test and not run;
   - the dashboard's battery display was not checked;
   - port 3's IBPS reports no batteries: check whether the pack is missing or disconnected.
7. **Tilt Hokuyo driver (D35).** `tilt_laser:=true` has not been run. Only the base laser was
   verified.
8. **Wrist F/T sensor (D48, D50, D51).** The driver was read at standstill (D48). The `l_wrist_ft`
   controller (D50) has not run on the robot yet; the checklist is at the end of D50: the tare at
   rest, then `/l_wrist_ft/wrench` in other poses and a recalibration once the arm may move.

## To port

What ROS 1 ran on the robot that ROS 2 does not have yet. ROS 1's trajectory controllers and
`point_head_action` (D39) and `ethercat_relay` (D46) are not ported on purpose.

1. ~~**Wrist F/T sensor (D4).** ROS 1 ran `/etc/ros/noetic/ft.launch` (left gripper, ft12396, wg035
   parameters) and `wrist_ft_sensor_cleaner`. The robot's `ft*.yaml` must first be converted to
   the new parameter layout of `ethercat_hardware` (D4).~~ Ported in D48; the robot test is item 8
   above.
2. **`laser_tilt_controller` (D35, D39).** A `LaserScannerTrajController` from
   `pr2_default_controllers`. Nothing at IAI commanded it under ROS 1. Its joint is now commanded
   and calibrated (D47).
3. **Joystick torso and head (D32).** IAI's DS4 teleop moved the torso with buttons 2 (up) and
   1 (down), and the head while button 6 was held. Both went through `torso_controller` and
   `head_traj_controller`, which are not ported (D39). The ROS 2 teleop only holds the base at 0
   while button 6 is held. Under velocity control both need a new design.
4. **Command mux on `/base_controller/command` (D32).** ROS 1 had one between teleop and
   navigation.
5. **`sound_play`** (on c2 in ROS 1).
6. **`tf2_buffer_server`** (buffer size 120 s in ROS 1). Only needed if a consumer uses the
   action-based tf.
7. **`runtime_logger`.** ROS 1 recorded `/diagnostics` and `/motor_trace/*` to `/hwlog`.
8. **Tools: `motorconf`, `fingertip_pressure` (D4).**
9. **Cameras:**
   - the Orbbec (`2bc5:0402`) on c2 and the Astra in the robot description (ROS 1's `add-astra`
     branch, D37);
   - optional, because they were off in ROS 1: prosilica, the forearm and stereo cameras, kinect2.
10. **Optional, because they were off in ROS 1:** `wifi_ddwrt`, `network_detector`,
    `wifi_monitor.py`, `nvidia_temp.py` (D44).
