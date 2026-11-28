# Open items of the ROS 2 port

Collected from [`decisions.md`](decisions.md) (D1 to D62) and the comparison with what ROS 1's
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
8. **Wrist F/T sensor (D48, D50 to D52).** At standstill on the robot:
   - the driver works (D48);
   - with D51, the `l_wrist_ft` controller activates;
   - a tare (`/l_wrist_ft/tare`) moved the force offset by [1.17, 0.38, 0.77] N. That is the drift
     `wrench` showed at rest before. That tare was saved to the file; since D52 a tare is no
     longer saved (the file stays at ROS 1's values).

   Still to do once the arm may move: check the stored mass and centre of mass (ROS 1's
   calibration, never checked):
   - Tare in one pose.
   - Read `/l_wrist_ft/wrench` at rest in several clearly different wrist orientations.
   - If it stays within about 0.1 to 0.2 N, they are fine and stay as they are.
   - If the error changes with the orientation, run one calibration (`calibration_start`, 4 to 6
     still poses, `calibration_stop`) and commit `config/l_wrist_ft_params.yaml`.

   No calibration at startup or during the joint calibration. Mass and centre of mass only change
   with the gripper hardware. The offset drifts, most of all while the sensor warms up after power
   on, so tare right before a task that uses the sensor, as in ROS 1.

9. **Changed hardware component (D57).** Started on the robot on 2026-11-28 with the cameras off and
   the motors halted:
   - all controllers were active, and the new outputs available and unclaimed;
   - the log had no errors and the same warnings as the run before;
   - the EtherCAT round trip was about as before (670 to 694 us on average).

   Still to do:
   - Release the motors with it and check that the controllers restart (D26) and the robot moves
     as before.
   - **Loop overruns:** 120 to 145 a minute with all controllers, D34 had about 12. Cause unknown.
     The numbers, and why D57's change is unlikely to be the cause, are in D57. To settle it, run
     the build before D57 for a few minutes under the same conditions.
10. **Forearm and stereo cameras, triggers, projector (D56 to D58).** With `forearm_cameras:=true`
    the trigger controllers are active on the robot, and the right one switches its output (D57).
    **No WGE100 camera was found** (D56), so there are no images yet:
    - On the robot, check that the cameras have power and which switch and port they are cabled to.
      c2's `eth1` is on the same network as its `eth0`. Then run `discover <interface>`
      (wge100_camera) on the computer that is connected to them. If that is not c2's `eth1`, change
      `camera_interface`, and if it is c1, also where the launch files run.
    - `forearm_cameras:=true`: images from both cameras.
    - c2's container needs `ros-jazzy-stereo-image-proc` for the stereo cameras.
    - `stereo_cameras:=true`, **with nobody looking into the projector**: images, disparity and
      points, stamps from the trigger, and the projector. It must go off when its controller stops
      and work again after a motor release (D26).
11. ~~**Prosilica from `pr2.launch.py` (D55).**~~ Done on 2026-11-28 (D55).
12. **Kinect 2 (D59).** Only compiled and started without a sensor. Needs a sensor and its
    calibration.
13. **EEPROM backup with `motorconf_read` (D60).** Built and tested offline only, no EEPROM has been
    read with it yet. With the ROS 1 and ROS 2 drivers stopped and the e-stop pressed:
    - `ros2 run --prefix pr2-rt ethercat_hardware motorconf_read --dump <new directory>` must exit
      with 0. An incomplete dump (exit code 1) is not a backup: find the cause and dump again into
      another new directory.
    - Check that every actuator that `read_only_check` lists is in the dump.
    - Make a second dump. The pages and the manifest must be the same (`diff -r`).
    - `ros2 run ethercat_hardware motorconf_read --compare <directory>`: look into every difference
      and note the result in a new D entry. Exit code 2 means differences, which can be intended.
      **Do not "fix" them with ROS 1's `motorconf`** before the cause is known. An invalid heating
      CRC means that the motor runs without the heating model, perhaps because of the `-p` bug (D60).
    - Keep the dump somewhere safe, also off the robot.
    - Start the driver afterwards and check that it comes up as before, without recalibrating.
14. **Joystick head and torso (D61).** Tested offline only, against a simulated robot. With the e-stop
    within reach:
    - Stop other senders of head and torso references (e.g. Giskard) first: nothing decides between
      them and the joystick.
    - Head (L1 + L2 + right stick), small deflections first: compare the directions with ROS 1 (same
      axes and signs), check that the base stays still and that the head stops and holds on release
      of L2 and of L1.
    - Torso (L1 + button 2 up, button 1 down): direction, and stop on release.
    - Then the head at full deflection (0.3 rad/s, D31 tested steps of 0.2): start, and release L1
      while it moves, for pan and tilt. If it jerks or overshoots, add an acceleration limit to the
      teleop.
    - The slowdown at the limits: pan ±2.7 rad, tilt -0.34 and 1.27 rad, torso 0.013 and 0.3 m. The
      efforts on `controller_state` must not run up to the controllers' clamps there.
    - After an e-stop release the head tilt is beyond its limit (D34): it must still move back in.
15. **Speaker (D62).** Works on c2 at volume 0, also with the commands below from c1. Nobody has heard
    it yet, and it was not started from `pr2.launch.py`. With `pr2.launch.py` running, in a container
    shell on c1 (the volume is from 0 to 1). Wait for each sound to end: a new `say.py`,
    `playbuiltin.py` or action goal cuts off the sound before it.
    - **Speech:** "Hello" must be heard from the robot's speaker and be understandable. Start at 0.3,
      then raise it and note a good volume:

      ```bash
      ros2 run sound_play say.py 'Hello' voice_kal_diphone 0.3
      ```
    - **Built-in sounds:** 2 to 5 must be heard. 1 (`BACKINGUP`) is played at (volume + 0.1) / 2, so
      it is never silent:

      ```bash
      ros2 run sound_play playbuiltin.py 2 0.3
      ```
    - **Loop and stop:** the first command must repeat the sound until the second one stops it. Do not
      use `shutup.py`, it crashes (D62).

      ```bash
      ros2 topic pub --once -w 1 /robotsound sound_play_msgs/msg/SoundRequest "{sound: 3, command: 2, volume: 0.3}"
      ros2 topic pub --once -w 1 /robotsound sound_play_msgs/msg/SoundRequest "{sound: -1, command: 0}"
      ```
    - **Action:** run it twice. The sound must be heard and the goal must end with `SUCCEEDED` both
      times:

      ```bash
      ros2 action send_goal /sound_play sound_play_msgs/action/SoundRequest \
          "{sound_request: {sound: 3, command: 1, volume: 0.3}}"
      ```
    - **Diagnostics:** Devices / Sound must be OK. This does not show that the speaker works: the node
      reports OK even when it cannot open the device (as ROS 1's).
    - **Stop:** after Ctrl-C of `pr2.launch.py`, no `soundplay_node.py` may be left on c2.
    - If nothing is heard: on c2's host, `head -1 /proc/asound/Speaker/pcm0p/sub0/status` must say
      `RUNNING` during a sound (best during the loop). If it does, check the speaker's volume and mute
      (`alsamixer -c Speaker`). If it says `closed`, check that `id ease` in the container lists
      `audio`, and the device name (`aplay -L`).

## To port

What ROS 1 ran on the robot that ROS 2 does not have yet. ROS 1's trajectory controllers and
`point_head_action` (D39), `ethercat_relay` (D46), the command mux on `/base_controller/command`
(D53) and `tf2_buffer_server` (D54) are not ported on purpose.

1. **`laser_tilt_controller` (D35, D39).** A `LaserScannerTrajController` from
   `pr2_default_controllers`. Nothing at IAI commanded it under ROS 1. Its joint is now commanded
   and calibrated (D47).
2. ~~**Joystick torso and head (D32).**~~ Ported in D61, as velocity references; the robot test is
   item 14 above.
3. ~~**`sound_play`** (on c2 in ROS 1).~~ Ported in D62; the robot test is item 15 above.
4. **`runtime_logger`.** ROS 1 recorded `/diagnostics` and `/motor_trace/*` to `/hwlog`.
5. **Tools:**
   - **`motorconf`: half ported (D60).** Reading is done (`motorconf_read`, robot test: item 13
     above). **Writing (`-p` for one board, `-U` for the heating config of all boards) is not
     ported.** `motorconf.cpp` is still the ROS 1 code and is not built. It is only needed to
     replace a board or to change its motor configuration. Still to do:
     - First do item 13: without a complete dump there is nothing to restore from.
     - Write a separate program, so that `motorconf_read` stays without write code. Use the parser
       in `motorconf_data`, and D60's safeguards: off by default, one selected board, only pages
       4093 and 4095, the interface lock, a dump first, a confirmation and a read-back.
     - Fix the `-p` bug: write `heating_config` (with CRC and enforce flag), not
       `config.heating_config_`. Return an error when something fails, and refuse names that are too
       long.
     - Decide whether it should also restore pages 4093 and 4095 from a dump. Never write page 4094.
     - Test in this order: offline with a fake EEPROM (only pages 4093 and 4095 may be written); a
       dry run compared with the dump; the first write on a spare or replacement board, with a
       read-back of all three pages. Then check the names and values, and move the changed joint
       supervised, with low effort and the e-stop within reach.

     Until then there is only ROS 1's `motorconf` (built in pr2_fixes, not tried for this port). It
     has the `-p` bug and takes no interface lock, so stop both drivers and make a dump first. `-U`
     after `-p` should write the missing CRC, but it rewrites the heating config of **all** boards it
     recognizes, so look at the `--compare` result first.
   - `fingertip_pressure` (D4): not ported.
6. **Cameras:**
   - the Orbbec (`2bc5:0402`) on c2 and the Astra in the robot description (ROS 1's `add-astra`
     branch, D37);
   - ~~optional, because they were off in ROS 1: prosilica, the forearm and stereo cameras,
     kinect2~~: ported (D55 to D59), off by default; kinect2 is only started by hand. The tests
     still to do on the robot are items 9 to 12 above.
7. **Optional, because they were off in ROS 1:** `wifi_ddwrt`, `network_detector`,
   `wifi_monitor.py`, `nvidia_temp.py` (D44).
