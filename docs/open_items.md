# Open items of the ROS 2 port

Collected from [`decisions.md`](decisions.md) (D1 to D63) and the comparison with what ROS 1's
`robot.launch`, `pr2.launch` and `pr2-c2.launch` (pr2_fixes) start. Strike an item when it is
done and note where (a D entry or a commit). Open development work that ROS 1 never had (velocity
feedforward, tuning) is not listed here; it is in D28, D30 and D31.

## To test on the running robot

Ported and tested offline or only partly on the robot.

1. **Calibration (D47).** A full calibration with the wrist fix ran on 2026-12-01, without a power
   cycle: the offsets agree with the old ones (right wrist roll within 0.07 degrees; D47 has the
   method and the hazards: **do not release the e-stop to resume a calibration**). Open:
   - ~~a relaunch without a power cycle must not recalibrate~~: done on 2026-12-01 (D47);
   - ~~check the right wrist by eye, then the normal launch with the new offsets and the e-stop
     release~~: done on 2026-12-01 (D47);
   - the back-left caster's offset changed by 1.0 degrees (the others by at most 0.14): compare it again
     after the next calibration;
   - after a power cycle, a supervised full calibration: at the next power cycle that is needed anyway
     (the user's choice, 2026-12-01). The normal launch then starts it by itself: clear the space and
     keep someone at the e-stop. Watch whether the arms go limp before the default controllers start.
     Until a calibration fails, the wrist fix is taken to work;
   - an interrupted calibration;
   - `calibrate_pr2.py --recalibrate`: it also stops `joint_state_broadcaster` and starts the
     controllers again after a failure; decide whether to change that first;
   - ~~the wrist roll flag measurement, then the fix~~: done on 2026-12-01. The right flag has gaps,
     so ROS 1's search can set the right wrist roll wrong by 80 to 143° (D47). **No calibration with
     ROS 1 while the flag has gaps.**
     Still to do: inspect the right flag and sensor.
2. **IMU and EKF while driving (D42, D43).** ~~Turn the base in place and compare the yaw of
   `/odometry/filtered` with the odometry and the IMU, and check `imu_standstill_gate`~~: done on
   2026-12-01 with about 85° left and back. Signs and rates agree, and the filtered yaw follows the
   IMU (numbers in D43). Still to do, if wanted: the same turn under ROS 1 for comparison.
3. ~~**Localization while driving (D36).** Drive a round in the map and check that `map` ->
   `odom_combined` stays consistent.~~ Done on 2026-12-01 (D36): the scan stayed on the walls, no jumps.
4. **EKF at 100 Hz with Giskard (D41).** ~~Repeat the base goals that overshot by 9 to 11 mm at
   30 Hz, and check the overshoot~~: done on 2026-12-01, 6.2 to 7.5 mm (D41). Still open:
   - **The first goal after starting Giskard:** 5 cm left overshot by 37 mm, with the commands at 40
     Hz instead of 82. Find out why. Until then, make the first goal small, with room around.
   - Giskard counts a goal as reached within 10 mm, whatever the speed (0.12 to 0.15 m/s there).
     After the next Giskard start the first goal (5 cm left) was normal: 80 Hz, 3.4 mm overshoot.
   - **Rapid caster rotations with gripper goals for the whole chain from `map`** (the user sees them
     more often there). Scripts on c1: `~/libs/pr2_park_and_reach.py` (arms to the park pose, then
     `r_gripper_tool_frame` to a pose in `base_footprint`) and `~/libs/pr2_caster_analysis.py`. First
     run on the robot (2026-12-01): not reproduced (D41). Next: small gripper goals, where the base
     commands stay slow.
   - **Giskard's rate on the robot (D41):** it reached 80 Hz in park and the reach, with the arm velocity
     limit removed from the test script and cheaper input code in Giskard (75b22dd14b), but 23% of the
     reach's cycles took more than 12.5 ms. For more room, `pr2_velocity.py` now runs at 70 Hz (14.3 ms
     per cycle, 0.5 s braking, 53bd382c6b); the commands of two small goals went out at 70 to 72 Hz. Both commits are on the local
     branch `pr2-velocity-config`, not pushed. Further steps if needed: the pose updates (3.5 ms, mostly
     CasADi), then the CPU governor. Tools: `~/libs/pr2_velocity_profiled.py` (on the robot, instead of
     `pr2_velocity.py`, with the same settings; writes `~/libs/giskard_profiles/`); on their own ROS
     domain only, `~/libs/pr2_giskard_profile.py` and `~/libs/pr2_fake_robot.py`.
   - **Rapid caster rotations: shelved (2026-12-01, the user's choice) until they happen in a demo.**
     Not seen in three whole-chain reaches nor in 5 cm gripper goals forward and back (70 Hz; left and
     right were not run). If they happen: press the e-stop, note the time and the goal, keep the
     launch log, and record joints and base commands (`~/pr2_overrun_test/release_recorder.py` and
     `turn_recorder.py`, analysis with `~/libs/pr2_caster_analysis.py`). Not confirmed: the first
     command of both small goals was the same size in x, y and yaw (0.0007); the wanted direction then
     turned by 55 to 63 degrees at the back-left caster while the base started. The only commanded
     jumps over 45 degrees were at 0.13 cm/s or less, at the end.
   - **Park without the limit:** the rolls overshot by 0.035 to 0.038 rad at 74 Hz and by 0.007 to 0.011
     rad at 80 Hz (one run each, from slightly different starts).
   - **Stalls of about 0.34 s (2026-12-01):** the EKF, the IMU and the odometry topic stalled together
     for recorders on c1 at 14:55:48 and several times at 15:12:49 to 15:12:58. Both times several
     `ros2` commands were being started, the first time also an analysis of a large recording. There
     was none during the turn and the drive (15:01 to 15:11), with only the recorders running. A gap
     in single topics also came when recorders started (15:12:21). So starting or stopping ROS
     processes is the likely trigger, e.g. through DDS discovery, but this is not proven. The
     realtime loop kept its 1000 Hz and the longest EtherCAT round trip did not change, with 250 to
     550 overruns a minute in that minute (10 s windows).
     At 0.19 m/s the base covers about 6 cm in 0.34 s. Start everything first, then move, and start
     or stop nothing (no `ros2` commands either) during a goal. To look into: the cause.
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
   - ~~Release the motors with it and check that the controllers restart (D26)~~: done on 2026-12-01.
     The 7 controllers with commands restarted, then the motors came on, all 33 boards were OK and the
     offsets unchanged. Only the head tilt moved, from 1.456 to 1.318 rad (the safety code, as in
     D34). Before it, both wrist flexes (0.08 rad, soft limit -0.1) and the right upper arm roll were
     moved back inside their soft limits by hand: at the old wrist positions the safety code would
     have pushed with up to 10 Nm. Check the limits before a release (`~/pr2_limit_check.py` on c1).
   - ~~Check that the robot moves as before~~: checked by joystick on 2026-12-01 for the head, both
     grippers and, only briefly (about 2 cm and 0.8° in total), the base. The user reports that
     driving and the head work. No errors in the log, all 33 boards OK, offsets unchanged. The torso
     worked too (item 14). The arms have not been moved: make their first Giskard goal small and slow.
   - **Loop overruns:** 120 to 190 a minute with all controllers, D34 had about 12. D57 does not
     explain them: the build before it had 192 a minute and the current one 146 (2026-12-01, the
     numbers are in D57). The user's choice (2026-12-01): go on with the tests. The 5 ms stalls are
     dropped packets, a physical layer issue (D28). That does not explain the many overruns just
     over 1 ms, whose cause is unknown. Later: compare with D34's conditions, e.g. without the nodes
     added since then.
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
13. ~~**EEPROM backup with `motorconf_read` (D60).**~~ Dropped (D63): the dump fails on the robot.
    **Do not run `motorconf_read --dump`.** There is no EEPROM backup.
14. **Joystick head and torso (D61).** Both work on the robot (2026-12-01, user's report and a
    recording of the joints, not of the joystick). Head: pan -0.64 to 0.50 rad, tilt 1.318 to 0.12 rad, so
    it moves back in from beyond its limit. After the moves it held within 3 mrad. The base stood
    still in the 7 head movements apart from driving. Averaged over 0.1 s, pan reached 0.39 and tilt
    0.43 rad/s, above the commanded maximum of 0.3, but the user saw no jerk and calls it very
    smooth: no acceleration limit needed. Torso: 0.272 to 0.299 m and back at 10 mm/s, up with about
    2900 to 3800 N, down with about -900 to -1800 N, and it holds after stopping. Starts reach the
    6000 N clamp for a moment (p 1e6 x 0.01 m/s is 10000 N). Near the upper limit it slowed down
    and the effort stayed at about 2100 to 3300 N, so it did not run up to the clamp.
    Not checked: the directions against ROS 1, the release of L2 and of L1 separately, full
    deflection on purpose, the head's limits and the torso's lower limit. The full list, with the
    e-stop within reach:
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
    - ~~After an e-stop release the head tilt is beyond its limit (D34): it must still move back in.~~
      Done.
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
   - ~~**`motorconf`**~~: dropped (D63). Reading (`motorconf_read`, D60) does not work on the robot and
     writing is not ported. If a board has to be replaced, there is ROS 1's `motorconf` (built in
     pr2_fixes, not tried for this port). It writes to the EEPROM, has the `-p` bug (D60) and takes no
     interface lock, so stop both drivers first. There is no backup to restore from. `-U` after `-p`
     should write the missing CRC, but it rewrites the heating config of **all** boards it recognizes.
   - `fingertip_pressure` (D4): not ported.
6. **Cameras:**
   - the Orbbec (`2bc5:0402`) on c2 and the Astra in the robot description (ROS 1's `add-astra`
     branch, D37);
   - ~~optional, because they were off in ROS 1: prosilica, the forearm and stereo cameras,
     kinect2~~: ported (D55 to D59), off by default; kinect2 is only started by hand. The tests
     still to do on the robot are items 9 to 12 above.
7. **Optional, because they were off in ROS 1:** `wifi_ddwrt`, `network_detector`,
   `wifi_monitor.py`, `nvidia_temp.py` (D44).
