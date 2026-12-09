# Decision log: porting the IAI PR2 to ROS 2

Decisions made while porting the PR2 drivers from ROS 1 Noetic to ROS 2 Jazzy, newest at the
bottom. Each entry says what we decided, why, what else we considered, and what follows from it.
Entries are not rewritten later; a decision that changes gets a new entry that supersedes the
old one.

Status values: **accepted**, **open** (still being discussed), **superseded by DNN**.

---

## D1: Run ROS 2 in a distrobox on c1, next to ROS 1

- **Status:** accepted (2026-11-19)
- **Context:** c1 (pr2a) runs Ubuntu 20.04 with ROS 1 Noetic and the PREEMPT_RT kernel that the
  EtherCAT loop needs. ROS 1 must stay usable while we port.
- **Decision:** ROS 2 Jazzy runs in a distrobox container (`ubuntu2404`, Ubuntu 24.04) on c1. The
  host's root filesystem is visible at `/run/host`, `/home/ease` and `/tmp` are shared with the
  host.
- **Alternatives:** upgrading the host OS (would end ROS 1 on the robot); a separate computer
  (EtherCAT is wired to c1).
- **Consequences:** the realtime loop needs capabilities inside the container (see D9, D11).
  Unprivileged host commands cannot be run from the container (`distrobox-host-exec` does not
  work); ROS 1 tools are run through the host's dynamic loader when needed. `~/.bashrc` sources
  ROS 1 in the container too, so `unset ROS_DISTRO ROS_PACKAGE_PATH` before sourcing Jazzy. c2
  (pr2b, Hokuyos) still has to be set up.

## D2: Forks in pr2-config-iai, one `ros-jazzy-main` branch per repo

- **Status:** accepted (2026-11-19)
- **Context:** the ROS 1 sources come from the upstream PR2 repos, partly via older forks in
  code-iai.
- **Decision:**
  - Every repo of the ROS 2 workspace is a fork in **pr2-config-iai** with a `ros-jazzy-main`
    branch, listed in [`pr2_ros2.repos`](../pr2_ros2.repos). `iai_pr2` stays in code-iai, which
    already had a jazzy branch.
  - Only jazzy branches are pushed from the ROS 2 work. The ROS 1 branches belong to the running
    robot and are handled separately.
  - Packages that are not ported yet get an `AMENT_IGNORE` file (the iai_pr2 convention), so the
    workspace always builds.
- **Consequences:** upstream remains as the `upstream` remote in each checkout.

## D3: Take eml from the ROS 1 release, not from Shadow Robot's refactor

- **Status:** accepted (2026-11-19)
- **Context:** the EtherCAT master library `eml` has no maintained upstream. Candidates:
  `ros-gbp/eml-release` (the Noetic release the robot runs) and `shadow-robot/eml` (a standalone
  refactor).
- **Decision:** fork `ros-gbp/eml-release` (`pr2-config-iai/eml-release`), start from tag
  `release/noetic/eml/1.8.15-7` and add an ament_cmake build. Its installed headers are identical
  to the ones the ROS 1 robot uses.
- **Alternatives:** Shadow's refactor moves all headers to `<eml/...>` and reformats every file,
  so any behaviour change would be hidden in the diff, and `ethercat_hardware` would need its
  includes changed in ~25 places.
- **Consequences:** eml is GPL-2.0-or-later; the Beckhoff license PDF is installed with it.

## D4: Port ethercat_hardware in place, staying as close to ROS 1 as possible

- **Status:** accepted (2026-11-19)
- **Decision:**
  - The realtime code paths are unchanged; only the ROS interface moves to rclcpp.
  - ROS 1 private parameters become dotted node parameters (`~l_gripper_motor/enable_ft_sensor` →
    `l_gripper_motor.enable_ft_sensor`); the full mapping is in `ethercat_hardware/CHANGELOG.rst`.
  - All timestamps use one `RCL_SYSTEM_TIME` clock (mixing clock types throws in rclcpp).
  - `pr2_mechanism_msgs` and `pr2_controller_manager` are not ported: ros2_control replaces them.
  - `read_only_check` is added as a hardware test tool (motors halted on every cycle).
- **Consequences:** the robot's `/etc/ros/noetic/ft*.yaml` must be converted to the new parameter
  layout before the F/T sensors are used. `motorconf` and `fingertip_pressure` are not ported yet.
- **Refs:** pr2_ethercat_drivers `bdaf388`, pr2_mechanism `1f8e06a`, eml `bfeee60`.

## D5: Share the ROS 1 interface lock

- **Status:** accepted (2026-11-19)
- **Context:** ROS 1 and ROS 2 run on the same machine and could both try to drive `ecat0`.
- **Decision:** ROS 2 takes the same lock as ROS 1 `pr2_ethercat`: an fcntl write lock on
  `/var/tmp/run/EtherCAT_<interface>.pid`, using the host's file under `/run/host` inside the
  container. Like ROS 1, the file is world-writable and removed on exit
  (`ethercat_hardware::InterfaceLock`).
- **Consequences:** whichever stack starts second refuses to run. To check whether ROS 1 is running,
  look at the lock or for the process `granted` (pr2-grant runs a copy of `pr2_ethercat` under that
  name).
- **Refs:** pr2_ethercat_drivers `4fdc7ff`, `b4d0a63`, `1b1708c`.

## D6: Validate everything against recorded ROS 1 behaviour

- **Status:** accepted (2026-11-20)
- **Decision:** before replacing a piece of ROS 1, record what ROS 1 does on the robot and compare
  the ROS 2 result against it. The first baseline (calibrated, e-stop pressed) is in
  `~/workspace/ros1_baseline/`: a bag with `/joint_states`, `/mechanism_statistics`,
  `/diagnostics`, `/tf`, plus a JSON summary.
- **Consequences so far:** actuator offsets and positions read by ROS 2 match ROS 1 exactly;
  `/joint_states` from ros2_control match for all 45 joints (offline replay: bit-identical).

## D7: ros2_control system wrapping ethercat_hardware and the ported PR2 transmissions

- **Status:** accepted (2026-11-20)
- **Context:** the PR2 has a wrist differential and a gripper linkage with passive finger joints.
  ros2_control's generic transmissions do not cover these.
- **Decision:**
  - A `hardware_interface::SystemInterface`, `pr2_ros2_control/Pr2EthercatSystem`, owns
    `EthercatHardware` and does one EtherCAT exchange per `read()`, as ROS 1 did per cycle.
  - The PR2 transmissions come from `pr2_mechanism_model`, ported unchanged, rather than being
    rewritten.
  - The transmissions stay in the URDF in their ROS 1 form; the plugin reads the full description
    from `/robot_description`, because a hardware component only sees its `<ros2_control>` block.
  - The `<ros2_control>` block lists the same 45 joints ROS 1 published.
- **Alternatives:** rewriting the transmissions as ros2_control transmission plugins (more code,
  and loses the bit-for-bit comparison with ROS 1).
- **Refs:** pr2_mechanism `a3d2bf3`, pr2_ethercat_drivers `af7c418`.

## D8: Calibration, for now, from the offsets stored on the motor boards

- **Status:** accepted (2026-11-20)
- **Context:** ROS 1's calibration controllers find each joint's reference switch and store the
  zero offset on the motor board, where it survives as long as the board keeps power (a computer
  reboot or the e-stop do not clear it).
- **Decision:**
  - The ROS 2 plugin uses the stored offsets and, like ROS 1's calibration controllers at
    startup, sets each joint's reference position from its URDF `<calibration>` edge (rising if
    present, else falling).
  - Joints whose transmission needs calibration (URDF calibration edge, or a gripper) but have no
    stored offset are listed as "Not calibrated" on activation.
  - After a full power cycle, calibrate by running the ROS 1 robot once.
- **Consequences:** a ROS 2 calibration routine is still needed (later step).

## D9: Our own realtime controller manager node

- **Status:** accepted (2026-11-20)
- **Decision:** `pr2_control_node` replaces `ros2_control_node`: same structure, 1 kHz, control
  thread at SCHED_FIFO maximum priority like ROS 1 `pr2_ethercat`, timed on `CLOCK_MONOTONIC`.
- **Why:** the control process needs a raw socket, locked memory and realtime priority. The binary
  that gets those privileges should be one of ours, not a system binary under `/opt/ros`.
- **Consequences:** how the privileges are granted is D11.

## D10: Read-only first, commanding as a separate step

- **Status:** accepted (2026-11-20)
- **Decision:** the first ros2_control milestone exports only state interfaces and halts the motors
  on every cycle; the component reports an error if any actuator reports being enabled. Commanding
  (effort command interfaces, motor reset, joint safety limits) comes next, after a separate
  discussion, and is first tested with the e-stop pressed.

## D11: How the realtime loop gets its privileges

- **Status:** accepted (2026-11-20)
- **Context:** `pr2_control_node` and `read_only_check` need `CAP_NET_RAW` (raw EtherCAT socket),
  `CAP_IPC_LOCK` (`mlockall`) and `CAP_SYS_NICE` (SCHED_FIFO). Until now they got file capabilities
  via `sudo setcap`, which every rebuild removes. File capabilities also put the process in the
  dynamic loader's secure mode, which ignores `LD_LIBRARY_PATH`, so `pr2_control_node` carried an
  absolute RPATH built from the build environment. ROS 1 uses `pr2-grant`: a setuid-root helper that
  copies the program to `/var/tmp/granted`, sets file capabilities (including `CAP_NET_ADMIN`) on the
  copy and runs it.
- **Options:**
  - **A. Our own setuid launcher with ambient capabilities.** A small root-owned helper, installed
    once per container, grants exactly the three capabilities as ambient capabilities, drops root
    and runs the program. It's used as the launch prefix.
    - No `setcap` after builds.
    - Ambient capabilities do not trigger secure mode, so the RPATH workaround can go.
    - Restricted to one group (mode 4750) and absolute paths. Grants fewer privileges than
      `pr2-grant`.
    - Cost: a one-time `sudo` install of a setuid-root binary, repeated if the container is
      recreated.
  - **B. Reuse the host's `pr2-grant`.** No new code, but it also grants `CAP_NET_ADMIN`, we have
    no source for it, it keeps file capabilities (so secure mode and the RPATH workaround stay) and
    its single copy path is shared with ROS 1.
  - **C. Run `sudo setcap` from the build.** Hides sudo inside the build, breaks wherever sudo
    needs a password, and keeps file capabilities.
  - **D. `sudo setpriv` as launch prefix.** sudo strips `LD_LIBRARY_PATH` and other environment
    variables, so the ROS environment breaks.
- **Decision:** A, in `pr2_ros2_control/tools/`:
  - `pr2-rt-exec` (C, setuid root, `/usr/local/bin`, mode 4750, owner group only):
    - limits the bounding set to the three capabilities;
    - sets real, effective and saved uid/gid to the caller's;
    - raises the three as permitted, effective, inheritable and ambient capabilities;
    - execs the program, which must be given by absolute path.
  - `pr2-rt` (shell): resolves the program through `PATH` and carries `LD_LIBRARY_PATH` across in
    another variable, because glibc strips it from setuid programs. `pr2-rt-exec` restores it only
    after root has been dropped.
  - `install_pr2_rt.sh` installs both (one `sudo`).
  - Usage: the launch file's `prefix='pr2-rt'` (launch argument `rt_prefix`);
    `ros2 run --prefix pr2-rt ethercat_hardware read_only_check -i ecat0`.
- **Verified:** a process started through it runs as `ease` with exactly
  `cap_net_raw,cap_ipc_lock,cap_sys_nice` in every set (bounding included), keeps `LD_LIBRARY_PATH`,
  and cannot `sudo`. Read-only run on `ecat0`: SCHED_FIFO 99, `/joint_states` match ROS 1 for all
  45 joints, 0 dropped packets.
- **Consequences:**
  - The binaries carry no RPATH and no file capabilities.
  - Dropping the RPATH workaround also dropped the node's link to the plugin library. That link had
    hidden a plugin-loading problem, see D12.
  - `LD_LIBRARY_PATH` still contains ROS 1 entries (`~/.bashrc`) after the ROS 2 ones, so a library
    missing from ROS 2 could silently be taken from ROS 1 (several libraries share names). Not seen
    so far; the old RPATH excluded them.

## D12: Plugin classes in their own libraries

- **Status:** accepted (2026-11-20)
- **Context:** in ROS 1, `libethercat_hardware` contains both `EthercatHardware` and the device
  driver plugins (WG0X, WG014, ...), and `libpr2_mechanism_model` both `Robot` and the transmission
  plugins. class_loader assigns the plugin factories in a library to the loader that is active when
  the library is loaded. Our hardware component links both core libraries, so they are loaded while
  the hardware_interface loader loads it, and their factories end up owned by that loader. The
  device loader then fails with "no factory for WG014", the transmission loader with "no factory for
  SimpleTransmission". This only worked until now because `pr2_control_node` linked the plugin
  library (for its RPATH, D11), which loaded everything at process start, before any loader existed.
- **Decision:** the plugins move into separate libraries that nothing links:
  `libethercat_hardware_devices` and `libpr2_mechanism_model_transmissions`. The plugin XML files
  point at them. `pr2_ros2_control` recognises gripper transmissions by their URDF type instead of a
  `dynamic_cast`, so it doesn't need to link the transmission library.
- **Alternatives:** keep linking the plugin library into the node, which works only by load-order
  accident and breaks again with any other host process (e.g. a stock `ros2_control_node`).
- **Consequences:** anything that uses a device or transmission class directly (the unit tests)
  links the plugin library.

## D13: The container's shell environment comes from `scripts/distrobox_env.bash`

- **Status:** accepted (2026-11-20)
- **Context:** `~/.bashrc` is shared between the host and the container. Via `~/scripts/env20.setup`
  it sources the ROS 1 workspaces, and distrobox also copies the host shell's whole environment into
  the container. So the container had ROS 1 entries in `LD_LIBRARY_PATH`, `CMAKE_PREFIX_PATH`,
  `PYTHONPATH` etc. (some ROS 1 libraries have the same names as ours, e.g.
  `libethercat_hardware.so`), plus a Qt 5.5 built for the host in `~/local` via `LD_LIBRARY_PATH`,
  `CPATH` and `LDFLAGS=-L~/local/lib`. D1 worked around part of it with `unset ROS_DISTRO
  ROS_PACKAGE_PATH`; D11 noted the leftover `LD_LIBRARY_PATH` entries as a risk.
- **Decision:** `~/.bashrc` sources `env20.setup` only on the host. With `$CONTAINER_ID` set (the
  variable distrobox defines) it sources [`scripts/distrobox_env.bash`](../scripts/distrobox_env.bash)
  instead, which removes the host's entries (`/opt/ros/noetic`, `~/workspace/*/devel`, `~/local`)
  from the path variables, unsets the ROS 1 variables and `LDFLAGS`, and sources Jazzy. The script
  is versioned here; `~/.bashrc` only holds the switch (snippet at the top of the script).
- **Alternatives:** have `pr2-rt` strip the ROS 1 entries for the realtime process only (fixes one
  symptom; builds and every other ROS 2 process keep the polluted environment).
- **Verified:** a new shell inside the container has no ROS 1 or `~/local` entries left; full clean
  rebuild and all tests pass in it. The host branch of `~/.bashrc` is unchanged.
- **Consequences:**
  - Supersedes the `unset ROS_DISTRO ROS_PACKAGE_PATH` step from D1 and resolves the
    `LD_LIBRARY_PATH` risk noted in D11.
  - The workspace overlay (`install/setup.bash`) is still sourced by hand.
  - Shells that were already open in the container keep the old environment until reopened.

## D14: Dashboard and diagnostics keep the ROS 1 interfaces

- **Status:** accepted (2026-11-20)
- **Context:** `rqt_pr2_dashboard` shows motors, breakers, runstops, battery, diagnostics and the
  log. In ROS 1 it is fed by `pr2_dashboard_aggregator` (`/dashboard_agg`), `diag_agg`
  (diagnostic_aggregator with `pr2_bringup/config/pr2_analyzers.yaml`), `power_node2` (power board)
  and `ocean_server`/`power_monitor` (batteries, on c2).
- **Decision:**
  - Port `rqt_pr2_dashboard` (fork in pr2-config-iai) and `pr2_dashboard_aggregator` with the same
    topic and service names as ROS 1. `ethercat_hardware` publishes `~/motors_halted`, which is
    `/pr2_ethercat/motors_halted` as in ROS 1, because ros2_control names the hardware component's
    node after the `<ros2_control>` block (`pr2_ethercat`). Motor reset and halt will be
    `/pr2_ethercat/reset_motors` and `halt_motors`, the dashboard's defaults.
  - `pr2_ros2_bringup/launch/diagnostics.launch.py` starts `diag_agg` and the dashboard aggregator,
    as ROS 1 `pr2.launch` did.
  - The analyzer config only contains groups whose diagnostics ROS 2 publishes (Motors, plus the
    ros2_control controller manager under "Realtime Controllers"). Every expected item nobody
    publishes would hold the dashboard's diagnostics icon at error. The ROS 1 groups come back as
    their drivers are ported.
  - Jazzy's `GenericAnalyzer` only matches items through `startswith`/`contains`/`regex`; `expected`
    and `name` only add "Missing" placeholders. Every expected item must also match one of those.
  - `pr2_power_board` is ported as service definitions only for now, so the dashboard's breaker
    buttons have their service type. The power board driver comes later.
- **Consequences:** until the power board and battery drivers are ported, breakers, runstops and
  battery show as stale. The reset/halt buttons report that the services are missing until the
  commanding step (D10).

## D15: Container shells also source the workspace overlay

- **Status:** accepted (2026-11-20)
- **Decision:** `scripts/distrobox_env.bash` (D13) sources `~/workspace/ros2_ws/install/setup.bash`
  after Jazzy, if it exists, so every container shell can run the PR2 packages directly. Supersedes
  the "overlay is still sourced by hand" consequence of D13.
- **Consequences:** a package removed from the workspace stays on the paths of open shells until
  they are reopened (colcon warns about this when building).

## D16: The container environment script works on any machine

- **Status:** accepted (2026-11-20)
- **Context:** the dashboard machine pr2-ext also runs Jazzy in a distrobox next to its host setup,
  with the workspace in `~/ros2_ws`. The D13 script removed c1's host paths by name, so pr2-ext's
  leftovers (`~/lib/better_pybullet` in `PYTHONPATH`, plus an empty entry, i.e. the current
  directory) got through, and the workspace path was fixed to c1's.
- **Decision:** `scripts/distrobox_env.bash`
  - clears the search paths that only ROS and build setups set (`PYTHONPATH`, `LD_LIBRARY_PATH`,
    `CMAKE_PREFIX_PATH`, `AMENT_PREFIX_PATH`, `PKG_CONFIG_PATH`, `CPATH`, `LIBRARY_PATH`,
    `CMAKE_*_PATH`, `LDFLAGS`) instead of filtering them, since in a container shell they can only
    come from the host;
  - filters only `PATH` (drops `/opt/ros/*`, catkin `devel` and `~/local` entries, empty entries
    and duplicates);
  - finds the workspace from its own location (`<ws>/src/pr2_ros2/scripts/`).
  - Recommended use: source it at the end of `~/.bashrc` when `$CONTAINER_ID` is set, so it cleans
    up after everything host-specific. c1 keeps its existing switch (D13).
- **Consequences:** anything a container shell needs in those variables beyond Jazzy and the
  workspace has to be set after the script. Supersedes the filtering described in D13.

## D16: One motor reset at startup, as in ROS 1, while read-only

- **Status:** accepted (2026-11-20)
- **Context:** every motor board reports a timestamp jump for its first packet (the previous
  timestamp starts at 0), and the boards latch safety faults such as undervoltage from a pressed
  e-stop. ROS 1 `pr2_ethercat` clears both with one motor reset in its first cycle
  (`ec.update(true, false)`). Without it, ROS 2 showed "Timestamp jumped" on every board forever.
- **Decision:** `Pr2EthercatSystem` passes `reset=true` with the first EtherCAT exchange after
  `tryInit()`. Two cycles later every board gets `MODE_SAFETY_RESET` and its error flags are
  cleared. Unlike ROS 1, `halt` stays set on every cycle and the commands keep enable off, so no
  board leaves `MODE_OFF`. This narrows D10 ("nothing is sent") to "nothing that enables a motor".
- **Alternatives:** clearing only the software flags (differs from ROS 1, needs changes to
  `ethercat_hardware`); waiting for the commanding step's reset service.
- **Verified:** read-only with the e-stop pressed, the boards report "Safety Lockout: UNDERVOLTAGE"
  only, as in the ROS 1 recording.
- **Consequences:** halting on every cycle counts as a halt request each time ("Halt motors service
  count" grows by 1000/s; ROS 1 shows 0). To be cleaned up when halt/reset become services.

## D17: Power board driver ported, breakers switched only on request

- **Status:** accepted (2026-11-20)
- **Context:** with the e-stop released, the motor boards kept reporting undervoltage: the power
  board puts the three motor breakers into standby when the e-stop is pressed and does not turn
  them back on by itself. In ROS 1 they are re-enabled from the dashboard through `power_node2`.
- **Decision:**
  - Port `pr2_power_board/power_node2` like `ethercat_hardware` (D4): protocol code unchanged, ROS
    interface on rclcpp, ROS 1 names kept (`/power_board/control`, `/power_board/state`,
    `/diagnostics`). Fix ROS 1's no-op lock (see the package changelog).
  - `pr2_ros2_bringup/launch/power_board.launch.py` starts it (address 10.68.0.50, respawn) as ROS 1
    `robot.launch` did. Diagnostics get a "Power System" group (the battery items follow with the
    battery driver).
  - The driver sends status requests and, every 10 s like ROS 1, a fan command (duty 0 without
    battery data, breaker fields untouched). Breakers are only switched through
    `/power_board/control`, i.e. the dashboard's breaker buttons; the first switch is coordinated
    with the person at the robot.
- **Verified:** read-only: the board (serial 1002) reports 71.4 V input, all three breakers in
  standby (17 V), runstop flags false with the e-stop pressed; the dashboard aggregator marks the
  power board state valid.

## D18: Breakers on and motor reset when the e-stop is released, as in ROS 1

- **Status:** accepted (2026-11-20); supersedes the "breakers are only switched through the
  dashboard" part of D17.
- **Context:** after the breakers were switched on, all motor boards stayed in safety lockout
  (latched undervoltage). The one startup reset (D16) did not clear it. In ROS 1 nobody uses the
  dashboard for this: `pr2_run_stop_auto_restart` (started by `pr2_bringup/pr2.launch`) watches
  `power_board/state` and, when `run_stop` goes from false to true, sends `start` to breakers 0-2,
  waits 2 s and calls `pr2_ethercat/reset_motors`. Our hardware component had no such service.
- **Decision:**
  - `pr2_ros2_control` offers `~/reset_motors` and `~/halt_motors` (`std_srvs/Empty`, i.e.
    `/pr2_ethercat/...`, the names ROS 1 and the dashboard use). While read-only, a reset runs the
    same sequence as the startup reset and halt stays set on every cycle; halt is a no-op.
  - Port `pr2_run_stop_auto_restart` (fork `pr2_robot`, branch `ros-jazzy-main`, only this
    package; the others have `AMENT_IGNORE`) with unchanged behaviour. The ROS 1 callback waits and
    sleeps; the port runs that sequence in a worker thread so the executor can deliver the service
    responses.
  - `power_board.launch.py` starts it next to the power board. Releasing the e-stop is the request
    to power the motors, as in ROS 1.
- **Verified:** against fake services: nothing happens at startup, a release sends `start` to
  breakers 0-2 with the board serial and calls `reset_motors` 2 s later; clean exit on SIGINT.
  Hardware test pending.

## D19: Realtime loop diagnostics as in ROS 1; the timing matches ROS 1

- **Status:** accepted (2026-11-20)
- **Context:** the controller manager reported "bad periodicity" (1087-1128 Hz early in a run,
  1002 Hz later, huge deviation) and logged overruns of about 1 ms read time.
- **Findings:**
  - The EtherCAT round trip of this robot is about 650 us on average and up to about 930 us per
    second in ROS 1 as well (baseline bag: 630-645 us average, 1-s maximum 931 us, 10 overruns,
    "Last Control Loop Overrun Cause: ec: 1036.92us"). Occasional overruns of about 1 ms are the
    same as in ROS 1.
  - The periodicity error came from our first cycle: its measured period was the ~1 us since the
    loop started, and the controller manager keeps that statistic for the whole run.
  - Single long round trips (5.6 ms) coincided with a C++ build on c1.
- **Decision:**
  - `pr2_control_node` gives the first cycle the nominal period and publishes ROS 1's "Realtime
    Control Loop" status (same keys); the analyzer puts it under "Realtime Controllers".
  - ROS 1 halts the motors while the loop frequency over 600 ms is below 750 Hz and keeps that
    until a motor reset. That belongs in the hardware component (it halts and sees resets) and is
    added with commanding; until then it is only reported.
  - Avoid heavy builds on c1 while motors are commanded.
- **Verified:** periodicity 1000.000 Hz (deviation 0.53 Hz), average loop jitter 4.25 us
  (maximum 13 us; ROS 1: 4.63 us, 66 us), no overruns in the first minute.

## D20: Commanding the motors, step by step

- **Status:** accepted (2026-11-20)
- **Context:** ROS 1 `pr2_controller_manager::update` zeroes the joint efforts, runs the
  controllers, clamps each effort with `JointState::enforceLimits` (URDF effort and velocity limits,
  plus the position soft limits on calibrated joints) and propagates the efforts through the
  transmissions, which enables the actuators. `pr2_ethercat` halts the motors on request, on device
  errors and while the loop runs below 750 Hz, until a motor reset. ROS 1's calibration controller
  marks a joint calibrated without moving it when its board holds a saved zero offset.
- **Decision:**
  - Same chain in the hardware component: effort command interfaces; `write()` sets the joint
    efforts, runs `enforceSafety()` and the transmissions; `read()` sends them with the next
    EtherCAT exchange (one cycle, as ROS 1).
  - Halting as ROS 1, in the component: `~/halt_motors` latches until `~/reset_motors`; the loop
    frequency over 600 ms below `min_acceptable_rt_loop_frequency` (750 Hz) halts until a reset.
  - Calibration as ROS 1: saved board offset means calibrated. Joints with a `<calibration>`
    element that are not calibrated get no effort (ROS 2 calibration routine later).
  - Gates, read-only by default: `commanding_enabled` (false), `commanded_joints` (allowlist) and
    `max_effort_fraction` (extra clamp on the URDF effort limit). Joints not on the list get exactly
    zero effort after `enforceSafety()`, also when they share actuators with a listed joint (the
    wrist transmission drives roll and flex with the same two motors); actuators of unlisted
    transmissions stay disabled and are still checked never to report enabled.
  - Stages: (1) e-stop pressed: command path, halt, reset and the low-frequency halt verified
    without motor power; (2) e-stop released, first motion on `r_wrist_roll_joint` (continuous,
    least likely to hit anything; 10 Nm, 3.6 rad/s, `k_velocity` 2) with small efforts through
    `effort_controllers/JointGroupEffortController`; (3) joint velocity control, the goal: Jazzy's
    `pid_controller` (velocity reference, effort output) with the ROS 1
    `pr2_joint_velocity_controllers.yaml` gains (wrist roll p 4, i 25, i_clamp 100), checking that
    its integral clamp means the same as ROS 1's; port `JointVelocityController` if it does not.
    ROS 1 restarts running controllers when the motors come back from a halt; we need the same
    before stage 3.
  - Base, casters and grippers later (they need ROS 1's own controllers).

## D21: Stage 1 of D20 done; the effort chain is checked by a unit test

- **Status:** accepted (2026-11-20)
- **Context:** D20 stage 1 was to see the wrist boards receive enable and current with the e-stop
  pressed. That cannot happen: after a reset, `ethercat_hardware` finds boards in safety lockout
  (no motor power) and halts all motors again ("Motors halted soon after reset (device error)"),
  exactly as ROS 1. With the e-stop pressed the motors cannot be released at all.
- **Verified on the robot (e-stop pressed, `commanding_enabled`, `r_wrist_roll_joint`, 10%):**
  only `r_wrist_trans` (`r_wrist_r_motor`, `r_wrist_l_motor`) may be enabled; with 0.5 Nm commanded
  the motors stay halted until a reset and again after it (device error), 0 A programmed, the other
  31 boards untouched; a controller for `head_pan_joint` is refused ("not in commanded_joints");
  with `min_acceptable_rt_loop_frequency:=1100` the monitor halts ("realtime loop only ran at
  1001.7 Hz"), at 750 Hz it never did.
- **Decision:** the part from the commands to the actuators (`finishEffortCommands`) is tested
  without EtherCAT on the real PR2 model (`test/test_effort_chain.cpp`): wrist roll reaches both
  wrist motors and the flex gets 0, the 10% clamp, other actuators disabled, ROS 1's velocity
  braking above 3.6 rad/s, and a flex outside its soft limit stays at 0 (removing the zeroing makes
  that test fail with the -8 Nm ROS 1 would apply). Stage 2 sees the first real current.

## D22: Actuator velocity over a window of encoder samples

- **Status:** accepted (2026-11-20)
- **Context:** `ethercat_hardware` (as ROS 1) takes the actuator velocity as the encoder difference
  over one sample. With 1200 count encoders at 1 kHz one count per cycle is 0.04 to 0.16 rad/s at
  the joints (wrist 0.044, head 0.105, elbow flex 0.145, upper arm roll 0.160), so the velocity
  jumps in steps that size; the first wrist velocity runs read only 0.087 or 0.131 rad/s. Giskard
  reads only positions from `/joint_states`; the velocity matters for the velocity controllers and
  for plots.
- **Decision:** `pr2_ros2_control` replaces each actuator's velocity, before the transmissions, by the
  difference over the last `velocity_window` samples (default 10) of the raw encoder position
  (position plus zero offset, which a calibration does not shift), timed with the boards' sample
  timestamps. Exact at constant velocity, unaffected by a repeated sample from a dropped packet,
  allocation free; steps 10 times finer for about 5 ms of delay. `velocity_window:=1` is ROS 1.
  `ethercat_hardware` is unchanged (its own checks still see the single-sample value).
- **Verified:** unit tests (`test/test_velocity_window.cpp`); on the robot the wrist velocity now
  moves in 0.0044 rad/s steps, and reads exactly 0 at rest.

## D23: Stage 3 of D20, velocity control of the right wrist

- **Status:** accepted (2026-11-20)
- **Context:** effort steps on the roll alone (stage 2) turned only one wrist motor: roll and flex
  moved by equal and opposite amounts. The wrist is a differential; with 0 Nm on the flex nothing
  makes the stuck motor turn. The velocity gains in `pr2_controller_configuration` (and IAI's copy)
  are Willow Garage's and not trusted (no other group publishes its own); WG's calibration
  controllers are the velocity PIDs proven on the hardware (wrist p 3, i 0.2).
- **Results** (`pid_controller` on both wrist joints, flex reference 0, roll +-0.3 rad/s):
  - P only (p 4), 0.5 Nm and then 1 Nm limit: still one motor. Neither joint reached the limit; the
    two P terms balanced at about 0.6 Nm each with roll and flex both at 0.15 rad/s. A P-only
    velocity loop yields to a steady load.
  - p 4, i 5, 1 Nm limit, integral clamped to the limit with `conditional_integration`: pure roll,
    +0.78 and -0.70 rad at 0.29 rad/s (reached in about 1 s) while the flex moved 0.005 rad in total.
  - Jazzy's PID clamps its stored integral to `i_clamp` (ROS 1 without antiwindup integrates the
    error beyond the clamp); neither knows the hardware component's effort limit, so the clamps are
    set to it.
- **Decision:** `config/controllers.yaml` gets `r_wrist_velocity_controller` with these provisional
  gains (not started by the launch file); wrist joints are always velocity controlled together.
- **Open:** the integral winds up while the motors are halted (it integrated the wrist being moved
  by hand: +0.47 Nm on the flex at release) and holds about 0.5 Nm after a motion stops. Controllers
  need a reset when the motors are halted or released, before velocity control is used for real.
  A joint commanded outside its soft limit gets ROS 1's push back at the effort limit (seen at flex
  +0.08 rad: -1 Nm). The joint effort read while the boards are off does not match their measured
  currents; to check.

## D24: ROS 2 discovery limited to the local machine

- **Status:** accepted (2026-11-24)
- **Decision:** `scripts/distrobox_env.bash` exports `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, so
  ROS 2 nodes in container shells only discover nodes on the same machine.
- **Consequences:** the script is used on every machine (D16), so c1, c2 and pr2-ext each form their
  own ROS 2 graph: nodes on c2 (the Hokuyos) or a dashboard on another computer do not see c1's
  topics until they are connected some other way (for example `ROS_STATIC_PEERS`, or a different
  range). Shells started before the change, and the `ros2` daemon (`ros2 daemon stop`), keep the old
  setting.

## D25: ROS 2 discovery on the subnet, in domain 1

- **Status:** accepted (2026-11-24); supersedes D24
- **Context:** with `LOCALHOST` (D24), a dashboard on another computer no longer sees the robot.
- **Decision:** `scripts/distrobox_env.bash` exports `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET` (the
  default, set explicitly) and `ROS_DOMAIN_ID=1`. Every machine using the script (c1, c2, pr2-ext)
  shares one graph again. Domain 1 keeps it apart from the other ROS 2 machines on the network,
  which use the default domain 0.
- **Consequences:** another computer (e.g. for the dashboard) needs `ROS_DOMAIN_ID=1`. Shells started
  before the change, and the `ros2` daemon (`ros2 daemon stop`), keep the old setting.

## D26: Controllers are restarted before halted motors are released

- **Status:** accepted (2026-11-24); settles the first open point of D23
- **Context:** the wrist velocity controller kept integrating while the motors were halted (the
  wrist moved by hand left +0.47 Nm on the flex at release). ROS 1 `pr2_controller_manager::update()`
  restarted every running controller in the realtime loop when the motors came back from a halt
  (`!isHalted() && motors_previously_halted_`), and `JointVelocityController::starting()` set the
  command to 0 and reset the PID. ros2_control's controller manager has no such hook.
- **Decision:**
  - With commanding enabled, a reset while the commanded transmissions' actuators are halted does
    not reach the boards at once. The hardware component asks `pr2_control_node` through
    `MotorReleaseGate` (its own small library, so the plugin and the node share one instance).
  - The node restarts the active controllers that claim command interfaces with one
    `switch_controller()` (the same names in the deactivate and activate lists; the controller
    manager does both in one realtime cycle), then the component resets the motors. If the restart
    fails, they stay halted. Broadcasters are not restarted, so `/joint_states` keeps going.
  - "Halted" is ROS 1's definition (board off or in error) but only for the actuators that may be
    enabled; with only the wrist commanded, ROS 1's check over all actuators would never clear.
  - Jazzy's `pid_controller` keeps the integral across a restart by default (`save_i_term: true`); the
    wrist controller sets it to false. Its restart starts from the current velocity and drops the old
    reference, as ROS 1's command reset to 0.
- **Verified on the robot:** the wrist was moved by hand with the e-stop pressed; the controller's
  output grew to roll +0.78 Nm, flex up to the 1 Nm clamp. On the e-stop release the output went to
  0 one sample before the motors were enabled; the measured efforts stayed at about 0 and the wrist
  did not move. The roll sequence afterwards worked (+0.80 and -0.71 rad at 0.29 rad/s); starting
  from a zero integral, the flex sagged 0.08 rad while its integral built up against the gripper's
  weight (ROS 1 restarted the same way).
- **Also seen:** with the boards off, the joint efforts stay at the last value measured while they
  were enabled (-0.48/+0.50 Nm, then -1.0 Nm, both matching the last enabled moments), which is the
  "effort while off" point of D23.

## D27: Right arm velocity control; velocity over one sample again by default

- **Status:** accepted (2026-11-24); supersedes the default of D22 (the window stays as an option)
- **Context:** after the wrist (D23), velocity control for the whole right arm, one joint at a time.
  The first elbow test with D22's 10-sample velocity oscillated within 0.3 s.
- **Decision:**
  - `velocity_window` defaults to 1 again: ROS 1's velocity, one encoder count per cycle (0.04 to
    0.16 rad/s steps). With 10 samples the elbow's velocity loop (p 6, WG's calibration gain)
    oscillated at the sample rate, the effort swinging to the 3 Nm clamp and the velocity to
    ±0.77 rad/s, until the watchdog halted it. The same test with 1 sample was stable (efforts 0 to
    1.2 Nm). The window's delay (about N/2 ms) is the cause, not the gain; the quantization is noise
    far above what the arm can follow. `velocity_window:=N` stays for plots; for control, test it.
  - `r_arm_velocity_controller` (`pid_controller`, all 7 right arm joints, not started by the launch):
    arm joints with WG's calibration velocity gains (the PIDs that ran on every PR2), the wrist as D23;
    outputs clamped to the effort limit (3 Nm arm, 1 Nm wrist at `max_effort_fraction` 0.1), integrals
    to the calibration clamp, `conditional_integration`, `save_i_term: false` (D26). Provisional.
  - `tools/velocity_step_test.py` (installed): holds every joint of a velocity controller at 0, moves
    one (hold, +v, hold, -v, hold), then halts the motors. It halts at once if the moved joint is too
    fast or leaves start ±0.5 rad or its soft limits (minus 0.1), if another controlled joint moves
    more than 0.15 rad or 0.3 rad/s, if anything else moves, or if `/joint_states` stops.
- **Verified on the robot** (±0.2 rad/s for 1.5 s, forearm roll ±0.3 for 2 s; reached velocity in
  the easy / hard direction, effort):
  - forearm roll 0.26 / 0.18 rad/s, 0.1 to 0.5 Nm;
  - elbow flex 0.08 (bend) / 0.04 (straighten), 0.6 to 0.9 Nm;
  - upper arm roll 0.18 (+) / 0.08 (-), 0.25 to 0.7 Nm; it crept 0.02 rad while held afterwards;
  - shoulder lift 0.078 (down) / 0.072 (up), about 1.1 Nm both ways, the same with the arm
    stretched out (elbow -0.22): the counterbalance compensates the lever, if anything slightly over;
  - shoulder pan 0.15 (forward) / 0.07 (back out), 0.5 / 1.0 Nm; it coasted 0.04 rad after stopping.
  - Held joints drifted at most 0.033 rad (upper arm roll, the joint most loaded by the springs).
    Nothing oscillated. The 10 s hold of the whole arm: drift at most 0.0002 rad.
- **Open:** the calibration gains are P-dominated (i 0 to 1) and reach only a third to nine tenths of
  the reference against friction and the springs, which depend on direction and pose. A velocity
  controller needs a real integral; to be tuned per joint. Unpowered, the springs move the arm
  towards its limits between tests (upper arm roll up, wrist flex to a limit). Beyond a soft limit,
  `enforceSafety` pushes back with the whole effort limit, as ROS 1 (the wrist flex at +0.078 got
  -1 Nm the whole time without moving).

## D28: Arm velocity control with WG's trajectory gains, at 30 % effort

- **Status:** accepted (2026-11-24); continues D27
- **Context:** with WG's calibration gains (D27) every arm joint reached only a third to nine tenths
  of its velocity reference: friction (about 1 Nm), the counterbalance springs and the cables load the
  joints differently per direction and pose, and a velocity PI with i 0.2 to 6 builds up the torque
  for that far too slowly; after a stop its integral stays and must unwind at the next reversal.
- **Decision:**
  - A velocity PI is a position PD on the integrated reference: velocity p = position d, velocity
    i = position p, and with the one-sample velocity the integral is exactly the distance moved. So
    `r_arm_velocity_controller` keeps `pid_controller` and uses WG's arm trajectory gains
    (`pr2_arm_controllers.yaml`, also IAI's `pr2_whole_body_controller.yaml`) that way. With
    conditional integration the "setpoint" is dragged along while the output is at the clamp, which
    is the anti-windup we want. No custom controller for now.
  - Gains (velocity p / i): elbow flex 4 / 700, forearm roll 6 / 300, upper arm roll 6 / 1000, wrist
    flex and roll 4 / 300 (all WG's); shoulder lift 25 / 400 and shoulder pan 18 / 800 (a third of
    WG's i; the lift's p raised for damping). `save_i_term: false` (D26).
  - Tests at `max_effort_fraction:=0.3` (9 Nm arm, 3 Nm wrist): at 0.1 the shoulders saturated from
    1 Hz on and the wrist flex could not always lift the gripper. The controller's output and
    integral clamps must equal the hardware limit: conditional integration only stops at its own
    clamp, so with a larger clamp the integral would wind up unnoticed. The config is written for 0.3.
  - `velocity_window` stays 1 for control. With 3 samples (about 1 ms more delay) the upper arm roll
    (i 1000, little inertia, the highest natural frequency) oscillated while held and the watchdog
    halted it; with 1 the same test was calm.
  - `velocity_step_test.py --sine`: velocity sines with fade in and out, amplitude ratio and lag per
    frequency. Giskard's braking windows of 0.1 to 0.5 s at up to 1 rad/s mean 4 to 20 rad/s^2, i.e.
    content up to about 1 to 5 Hz.
- **Verified on the robot** (±0.2 rad/s; steps of 1.5 s, sines of 0.25 to 2 Hz):
  - steps: every joint within 1 to 5 % of the distance, at the reference from the second 0.25 s on,
    both directions alike; stops within a few mrad and 0.02 to 0.4 s; held joints still within 1 mrad;
    no creep against the springs (upper arm roll before: 0.02 rad).
  - sines at 30 %: wrist flex and roll, forearm roll: amplitude ratio 0.97 to 1.00 and 2 to 16 deg
    lag up to 2 Hz, far below their clamps. Shoulder lift (p 25): 0.99 to 1.04 up to 1 Hz, 1.19 at
    2 Hz (1.33 with p 15). Shoulder pan (p 18): 1.00 to 1.02 up to 0.5 Hz, 1.15 at 1 Hz, about 1.3
    at 1.5 Hz, and at 2 Hz 9 Nm (the clamp) for a fifth of the time with 61 deg lag; p 30 hardly
    changed that and doubled the noise, so it stays at 18.
- **Known limits:**
  - The shoulders resonate between 1 and 2 Hz. For the lift more damping (p) helps partly; part of
    the overshoot is inherent to the structure (the reference also drives the p term). For the pan p
    hardly helps, which suggests compliance between the motor (where the encoder is) and the arm;
    not proven. Until then Giskard should keep the pan's accelerations moderate (braking windows of
    about 0.5 s and more).
  - Torque ripple from the velocity quantization: while a joint moves, its reading jumps by one count
    per cycle in about a third of the samples, which gives p × step per jump (shoulder lift at p 25:
    2.1 Nm, 0.7 Nm std; audible). None while a joint is still.
  - Dropped packets: about one every 4 to 5 min whether the arm moves or not (21 of 22 outside the
    tests; 17 in 91 min on the NIC), each a frame with a CRC error and a 5 ms stall; the NIC counted
    the same rate under ROS 1 since boot. A physical layer issue (cable, connector or noise), not a
    software one. The diagnostics' "Lost Links" (uninitialised, also upstream) and "Halt motors
    service count" (counted cycles) are fixed.
- **Next:** record positions and efforts at 1 kHz in the component; with that, a velocity observer
  that predicts from the commanded torque (no window delay) and acceleration feedforward, in a
  custom controller if needed (with a command timeout for Giskard); a sine run on the pan with a
  different i to tell a controller resonance from a mechanical one; then the left arm and the head.

## D29: The left arm uses the right arm's velocity gains

- **Status:** accepted (2026-11-26)
- **Context:** D28 tuned the right arm only. WG used the same arm gains on both sides, and whether
  the shoulder resonance is the same on the other arm says something about its cause.
- **Decision:** `l_arm_velocity_controller` (not started by the launch) is `r_arm_velocity_controller`
  with the `l_` joints: same gains and clamps, for `max_effort_fraction:=0.3`. It claims none of the
  right arm's joints, so both can run together.
- **Verified on the robot** (left arm alone commanded, launched through `pr2_ros2_bringup`'s
  `pr2.launch.py`; same tests as D28: ±0.2 rad/s, steps of 1.5 s, sines of 0.5 to 2 Hz, one joint
  at a time from the wrist up, no watchdog halt):
  - steps: every joint 0.292 to 0.298 rad of 0.3 rad (97 to 99 %), both directions alike; stops
    within 4 mrad; held joints within 2.4 mrad.
  - sines, amplitude ratio (lag) at 0.5 / 1 / 2 Hz: wrist roll 1.00 / 0.97 / 0.94 (3 to 15 deg),
    wrist flex 0.99 / 0.99 / 0.98 (4 to 13 deg), forearm roll 1.00 / 1.00 / 0.99 (3 to 14 deg),
    elbow 0.98 / 1.04 / 1.06 (3 to 15 deg), upper arm roll 0.97 / 1.03 / 1.07 (3 to 8 deg); position
    errors within 7 mrad. The elbow's and upper arm roll's velocity errors reach 0.2 rad/s at 5 mrad
    position error, i.e. quantization ripple (D28), not tracking.
  - shoulders at 0.5 / 1 / 1.5 / 2 Hz: lift 1.01 / 1.10 / 1.25 / 1.19 (4 to 50 deg); pan 1.02 / 1.17
    / 1.33 / 0.76, at 2 Hz at the 9 Nm clamp with 77 deg lag. The same as the right arm (lift 1.19 at
    2 Hz, pan 1.15 at 1 Hz, about 1.3 at 1.5 Hz, clamp at 2 Hz).
- **Consequences:** the gains hold for both arms. The shoulder resonance near 1.5 Hz is the same on
  both, so it is not a defect of one arm: it comes from the controller or the arm design. The pan
  sine with a different i (D28's next steps) can tell those apart and can run on either arm. Giskard's
  limits from D28 apply to both arms. Next for velocity control: that test, the 1 kHz recording,
  then the head.

## D30: The shoulder pan is a PI on a compliant arm; acceleration feedforward next

- **Status:** accepted (2026-11-26)
- **Context:** both shoulder pans overshoot near 1.5 Hz (D28, D29). Open was whether that is the
  controller or the arm. A PI on a rigid inertia J has its peak at √(i/J), so the peak should move
  with i; a mechanical resonance would not.
- **Tests** (left pan, p 18, i set at runtime with the motors halted and set back to 800; sines at
  0.5 to 2 Hz, ±0.2 rad/s, then ±0.1 rad/s at i 800):
  - amplitude ratio at 0.75 / 1 / 1.25 / 1.5 Hz: i 800 1.11 / 1.18 / 1.35 / 1.33, i 400 1.17 / 1.42 /
    1.52 / 1.22, i 200 1.33 / 1.50 / 1.31 / 0.97. The peak moves down with i, but less than √i, and
    gets higher instead of better damped. At ±0.2 rad/s the pan reaches the 9 Nm clamp from 1.25 Hz
    (i 800, i 400) and the ratios above that are the clamp's.
  - The arm's impedance (fundamental of effort over that of velocity, per frequency, below the
    clamp) is the same under all three i within about 0.3 kg m², so it describes the arm. Its
    apparent inertia rises from 2.7 kg m² at 0.5 Hz to 4.9 kg m² at 2 Hz, and its damping from 3.4 to
    about 16 Nm s/rad: not a rigid body.
- **Model:** two masses through a spring and damper, seen from the motor (where the encoder is):
  Z(s) = Jm s + bm + (k + c s) Jl s / (Jl s² + c s + k). Least squares over the unclamped points:
  Jl 2.7 kg m², k about 850 Nm/rad, c 18 Nm s/rad, bm 3.4 Nm s/rad, so the arm's own resonance is
  near 2.8 Hz (above the tested range, extrapolated). The fit puts almost no inertia on the motor
  side; that split is not well determined. Relative error 5 % (rigid inertia: 16 %).
- **Check on new data** (i 800, ±0.1 rad/s, below the clamp up to 1.5 Hz): measured 1.04 / 1.23 /
  1.33 / 1.58 at 0.5 / 1 / 1.25 / 1.5 Hz against the model's 1.03 / 1.17 / 1.32 / 1.58. At 1.75 and
  2 Hz the clamp was reached again (10 to 14 % of the time). The measured lag is 5 to 17 deg above the
  model's (no delays in the model). The damping rose to 5 Nm s/rad at half the amplitude: part of the
  friction is Coulomb, about 0.4 to 0.5 Nm.
- **Decision:**
  - Up to about 1.25 Hz the overshoot is the PI's own (on this inertia p 18 / i 800 give ζ ≈ 0.2;
    even a rigid arm would show 1.17 at 1 Hz). Above that the compliance and the clamp dominate;
    without the clamp the model has about 1.85 at 2 Hz.
  - The gains stay (D28). More p helps the model only somewhat (p 40: peak 1.5 instead of 2.1) and
    doubled the noise on the right arm.
  - Next: a velocity controller with acceleration feedforward (J a, plus viscous and Coulomb
    friction) and a command timeout. In the model, feedforward of 2.7 a + 3.4 v takes the peak from
    2.1 to about 1.3 and keeps the ratio at 1.0 to 1.02 up to 1 Hz. `pid_controller`'s feedforward
    scales the velocity reference only, so this needs its own controller; the 1 kHz recording should
    come first to measure the delays the model leaves out.
- **Consequences for Giskard:** each rad/s² costs the pan about 2.7 Nm (about 4 to 5 Nm near
  1.5 Hz). Its URDF limit of 30 Nm allows about 9.5 rad/s² at 1 rad/s; at `max_effort_fraction` 0.3
  (9 Nm) about 2 rad/s². Braking windows of 0.1 to 0.5 s at 1 rad/s ask for 4 to 20 rad/s², so the
  pan's acceleration limit has to come from its effort limit, not from the braking window alone.
- **Note:** the impedance fit and the model were scratch scripts on the CSVs from
  `velocity_step_test.py --csv`; not yet in the repository.

## D31: Torso and head under velocity control at 60 % effort

- **Status:** accepted (2026-11-26)
- **Context:** after the arms (D28, D29) the torso and the head. Same approach: WG's trajectory gains
  in velocity form (velocity p = position d, velocity i = position p), one group at a time, only
  that group in `commanded_joints`, `velocity_step_test.py` with its watchdog.
- **Decision:**
  - `torso_velocity_controller`: p 1e6, i 1e7 (WG `pr2_torso_controller.yaml`: p 1e7, d 1e6; N and
    m/s), clamps ±6000 N. `head_velocity_controller`: pan p 2, i 25, clamps ±0.79 Nm; tilt p 3,
    i 100, clamps ±10.8 Nm (WG `pr2_head_controller.yaml`: pan p 25 d 2, tilt p 100 d 3; their small
    position integrals, an integral of an integral here, are left out). `save_i_term: false` (D26).
    Not started by the launch.
  - Both need `max_effort_fraction:=0.6`, so each runs in a launch of its own (the fraction is
    global): at 0.3 the torso could not lift itself (1 mm in 1.5 s at the 3000 N clamp) and the head
    tilt could not lift the head out of its down stop. The head pan's clamp stays at 0.3 of its
    limit: a clamp below the hardware limit cannot wind up.
  - For the head, `velocity_step_test.py --keep-running` (new): only a watchdog trip halts. A halt,
    and the restart that clears the integral on the next release (D26), drops the head onto a stop.
- **Verified on the robot:**
  - Torso (±10 mm/s, 15 mm steps): about 2600 N of friction both ways plus about 1200 N of weight
    against going up; up at 10 mm/s takes about 3800 N, down about −1400 N. It holds itself with the
    motor off. At i 3.3e6 (a third) 87 to 93 % of the steps and sines 0.95 / 0.88 / 0.82 at
    0.25 / 0.5 / 1 Hz; at i 1e7 93 % both ways, at speed within 0.06 s, stops within 0.1 s and
    0.3 mm, sines 0.99 at all three with at most 0.5 mm position error and 4630 N.
  - Head tilt: the head is top-heavy. With the motors off it rests on a stop (down at 1.45 rad, past
    the URDF limit 1.396 and the soft limit 1.296). Its weight torque crosses zero near 0.35 rad and
    grows towards both ends: about 7 Nm near 1.2 to 1.3 rad, 4 to 6 Nm at −0.3 rad; friction 1 to
    1.8 Nm. On a release from the stop the soft limit safety (k_velocity 3, i.e. 15 Nm, limited by
    the effort fraction) lifts it to about 1.32 rad in 0.15 s (1.7 rad/s); at 0.3 its 5.4 Nm only
    balanced the head at 1.43 rad. Moving into range at i 33 went in stick-slip jumps (a −0.32 rad/s
    spike halted it; the head fell back onto the stop); at WG's i 100 smoothly. Steps ±0.2 rad/s:
    108 % up, 97 % down. The whole soft range (−0.34 to 1.27 rad) at 0.1 rad/s: smooth, at most
    7.1 Nm. Sines 0.97 / 0.87 / 0.70 / 0.01 at 0.25 / 0.5 / 1 / 2 Hz with about 40 mrad position
    error: each reversal has to swing the integral across twice the friction, about 30 mrad at
    i 100, and the 2 Hz swing (±16 mrad) stays inside that.
  - Head pan: steps 80 % at i 8, 91 to 93 % at i 25; sines 0.90 / 0.91 / 0.97 / 0.82 (6 to 67 deg) with
    14 to 18 mrad position error and up to 0.72 Nm (friction about 0.3 Nm).
  - Both head joints read velocity in steps of 0.105 rad/s (10000 pulses per motor revolution,
    reductions 6 and 5.86; the boards' encoder reduction is not part of it): 0.2 to 0.3 Nm of ripple
    per count at these p.
- **Known limits:** after a move the integral keeps the last force while friction holds the joint
  (torso up to about 1200 N, i.e. motor current for nothing). The head's tracking is limited by
  friction. A halt drops the head.
- **Next:** in the custom controller (D30), besides acceleration feedforward: friction compensation in
  the direction of the reference (torso about 2600 N, head tilt 1 to 1.8 Nm, pan 0.3 Nm), gravity
  compensation for the head tilt as a function of position (from the curve above), and a slow leak
  of the integral at standstill.

## D32: The base controller and odometry ported from ROS 1, with joystick teleop

- **Status:** accepted (2026-11-26)
- **Context:** the base and a joystick next, before acceleration feedforward (D30). The ROS 1
  driver drives well, so the goal is the same behaviour, not new control. The reference is what
  the ROS 1 robot runs: `pr2_fixes` (noetic-devel), whose `pr2_mechanism_controllers` sources are
  identical to the fork's HEAD and whose `pr2_base_controller2.yaml` is IAI's, not WG's.
- **Decision:**
  - `pr2_mechanism_controllers` (fork pr2_controllers, `ros-jazzy-main`) builds only
    `Pr2BaseController2` and `Pr2Odometry`, as ros2_control controllers, with all messages. The
    control and odometry math is ROS 1's line for line. Noetic's `Pid::computeCommand(error,
    error_dot, dt)` and `MultiChannelTransferFunctionFilter` are reproduced (`ros1_compat.h`):
    the ROS 2 Pid clamps and integrates differently.
  - Values of the ROS 1 robot, written out in `controllers.yaml` (`base_controller`,
    `base_odometry`; not started by the launch): casters position PD p 100, d 8 front / 12 back;
    wheels p 100, **d 11** (WG: 5) on IAI's call order (p on the rolling the steering error causes,
    d on the speed error); **feedforward 0.005 m/s, 0.025 rad/s**; limits 1.0 m/s, 2.0 rad/s,
    2.0 m/s² and rad/s², timeout 0.2 s; 0.5/0.5 velocity filters; odometry as `pr2_odometry.yaml`
    (100 Hz, tf off). Run with `max_effort_fraction:=1.0` and the 12 caster and wheel joints in
    `commanded_joints`.
  - Differences from ROS 1 (asked for or accepted): (1) on activation the casters keep their
    angle (ROS 1 turned them to 0 or π at the first zero command); kept while the port is new,
    may go back. (2) After activation a new command is needed (ROS 1 ramped towards the last
    command from before the restart for up to the timeout): a bug fix. (3) Deactivation zeroes the
    efforts (ROS 1's controller manager did that every cycle). (4) The unused caster velocity
    controllers are not created. A NaN guard and activation resets I had added were removed again:
    ROS 1 already zeroes NaN components.
  - Calibration: every joint has the state interface `calibrated` (1 when calibrated or not in
    need of it), worked out when the hardware is configured. Both controllers claim it for the
    casters and refuse to activate (lifecycle FAILURE, they stay inactive) if one is not, as ROS 1
    refused to load.
  - Teleop (`pr2_ros2_bringup teleop.launch.py`): `joy_linux` (deadzone 0.12, repeat 10 Hz, as the
    ROS 1 robot's `joy_node`) and `pr2_teleop_base.py`, the base part of ROS 1 `teleop_pr2` with
    IAI's DS4 settings: L1 deadman, R1 run, right stick translates (axes 4/3), left stick turns
    (axis 0), 0.5/0.5/0.8 and run 1.0/1.0/1.4, L2 holds the base at 0 (ROS 1's head mode),
    repeated stamps and a joystick silent for 0.5 s count as a released deadman. Not
    `teleop_twist_joy`: its turbo button drives alone, ROS 1's run button did not. Unlike ROS 1 one
    zero is sent on release.
- **Verified:**
  - Offline: unit tests of the Pid and filter replicas and the kinematics; with `mock_components`
    the efforts for forward, sideways and turning commands match the ROS 1 formulas by hand
    (4.443 Nm; −113.9/91.9 and 157.08; 19.33/−76.01 and −78.54), uncalibrated casters are refused.
    A reviewer pass against the ROS 1 sources (Pid and filter checked against the Noetic binaries,
    the SVD bit-identical, interface order in ros2_control 4.50) found no math error; its findings
    (teleop head mode, calibration only known after activation, ERROR vs FAILURE, joystick deadzone,
    small differences) are fixed.
  - On the robot (all casters calibrated, standing still: odometry exactly 0): 0.01 m/s sideways
    turns all casters to 90° (±2 mrad) and moves 3.3 cm at 0.0115 m/s (0.015 commanded with the
    feedforward: a P on wheel speed leaves a friction error); 0.05 rad/s turns them to ±45°/135°
    first, the base waits about 1.2 s, then turns at 0.052 to 0.06 rad/s. A turn at 0.3 rad/s
    (0.30 measured) stopped by the odometry at 90° ends at 91.5° (the 2 rad/s² ramp), looked like
    90°, within 4 mm of the spot. 0.1 m/s for 5 s: 0.480 m forward, 0.481 m back to within 1 mm,
    measured 47 to 47.5 cm (1 to 2 % more in the odometry, as ROS 1 with the same
    `wheel_radius_multiplier` 1.0). Driving with the joystick feels like ROS 1.
- **Known limits / next:** no mux on `/base_controller/command` (ROS 1 had one between teleop
  and navigation; not ported, D53); the head mode only holds the base, there is no head control from the joystick (added in D61);
  decide later whether the casters go back to ROS 1's start behaviour; watch the 1 to 2 %
  odometry offset.

## D33: The gripper controllers and action servers ported from ROS 1, with joystick teleop

- **Status:** accepted (2026-11-26)
- **Context:** after the base (D32), the grippers. As there, the goal is ROS 1's behaviour. ROS 1
  ran `pr2_mechanism_controllers/Pr2GripperController` per gripper (`pr2_gripper_controllers.yaml`:
  p 10000, d 1000), a `pr2_gripper_action` node in each controller's namespace
  (`pr2_default_controllers.launch`), and IAI's DS4 teleop added two `pr2_teleop/teleop_gripper`
  nodes.
- **Decision:**
  - `Pr2GripperController` (pr2_controllers fork, library `pr2_mechanism_controllers_gripper`) as
    a ros2_control controller, ROS 1's update line for line: Noetic Pid on the gap error with
    `-velocity` as error derivative, dt since the previous update, effort limited to the command's
    `max_effort` when >= 0, state (`JointControllerState`) every 10th update. Activation holds the
    current gap with zero effort (ROS 1 `starting()`), so a gripper is limp after a start or an
    e-stop release (D26 restarts it) until it gets a command. Registered as `r_gripper_controller`
    and `l_gripper_controller` in `controllers.yaml`, not started by the launch; they need
    `r_gripper_joint,l_gripper_joint` in `commanded_joints` (otherwise the hardware refuses the
    effort interface and activation fails).
  - Same differences as the base controller: activation needs `<joint>/calibrated` (FAILURE
    otherwise; ROS 1 refused to load), an uncalibrated update writes 0, deactivation zeroes the
    effort; the command goes through a RealtimeBuffer.
  - `pr2_gripper_action` ported to rclcpp_action, same names, parameters and goal logic, started by
    `pr2_ros2_bringup grippers.launch.py`. Differences forced by ROS 2 actions, accepted: a goal
    replaced by a new one, or dropped because the controller tracks another setpoint, ends ABORTED
    (ROS 1: PREEMPTED); a cancel for a goal that already finished does nothing (ROS 1 then sent the
    stop command, leaving the gripper limp); after dropping a goal for another setpoint the state
    message is not evaluated further (ROS 1 tried to finish the goal again, which actionlib refused).
  - Teleop: `pr2_teleop_gripper.py`, ROS 1 `teleop_gripper` unchanged (open 0.08, close -100, both
    with max_effort -1, sent with every joy message while held, no deadman), started twice by
    `teleop.launch.py` with IAI's buttons (0 opens, 3 closes, both grippers together).
- **Verified:**
  - Offline (`mock_components`): efforts 90, 50, -30, -510 N for the four limit cases match the
    formula; state at 100 Hz; uncalibrated joint refused; the action's success, feedback,
    replacement, cancel (with ROS 1's stop command), other-setpoint abort after the 1 s grace, stall
    abort after 0.1 s, no stall with max_effort 0, 5 s watchdog; teleop buttons.
  - On the robot (both grippers calibrated from the offsets on their WG06 boards, r -54.65,
    l -60.75): at 20 N both open and close at about 35 to 40 mm/s and settle within 0.2 mm (40 and
    80 mm); closed empty they stop at a 1 mm gap pressing about 10 N (p times the error). Goals
    succeed 10 mm before the target (ROS 1's `goal_threshold` 0.01), the controller then finishes
    the move. Closing further than the fingers can go aborts as stalled after 0.1 s and keeps
    pressing with the goal's effort (ROS 1 sends no stop on a stall). The joystick works on both
    grippers; its unlimited close commands about -1e6 N, which the URDF limit (1000 N), the safety
    controller and the motor board's current limit bring down to -169 N on both, as the same chain
    did in ROS 1.
- **Known limits / next:** no ROS 2 gripper calibration yet (the offsets on the boards are used,
  D8).

## D34: One launch file starts every controller, at effort fraction 1.0

- **Status:** accepted (2026-11-26); supersedes D31's "each runs in a launch of its own" and the
  per-group `max_effort_fraction` of D28 and D31 for normal operation
- **Context:** the controllers were spawned by hand, one group per launch, because
  `max_effort_fraction` is one value for all joints and the groups were tested at different ones
  (arms 0.3, torso and head 0.6, base 1.0).
- **Decision:**
  - `pr2_ros2_bringup pr2.launch.py` starts everything that runs on c1: power board, diagnostics,
    the motor chain with commanding enabled for the 31 joints that have a controller (all actuated
    joints but `laser_tilt_mount_joint`), the eight controllers (both arms, torso, head, base,
    odometry, both grippers) with one spawner each, the gripper action servers and the joystick
    teleop. Once every spawner has exited it logs `PR2 is ready`, or names the controllers that did
    not start. Arguments `start_controllers`, `teleop`, `commanding_enabled`, `commanded_joints`
    and `max_effort_fraction` keep single-group tests and read-only runs possible.
  - `max_effort_fraction` 1.0 for all joints (as ROS 1, which had no such limit). The arm, torso and
    head controllers keep their own output and integral clamps (9 / 3 Nm, 6000 N, 0.79 / 10.8 Nm),
    which are now below the hardware limit, where conditional integration cannot wind up (D31). What
    changes is `enforceSafety`: beyond a soft limit or a velocity limit it can push with the full
    URDF effort (arm 30 Nm instead of 9, head tilt up to its k_velocity bound of 15 Nm instead of
    10.8).
  - `joint_state_broadcaster` gets the 45 joints and position, velocity and effort explicitly. With
    both lists empty it claims every state interface that exists when it is configured, including
    those `pid_controller` exports for chaining; with all spawners starting at once it was
    configured after the arm, torso and head controllers, and the controller manager then refused
    the D26 restart ("preceding controller joint_state_broadcaster is currently active"), so the
    motors stayed halted on release. Reproduced with `mock_components` (a `pid_controller` spawned
    before the broadcaster); with the explicit list the same restart succeeds and `/joint_states`
    is unchanged.
  - The controller manager's console warning per overrun is off (`overruns.print_warnings: false`);
    `pr2_control_node`'s "Realtime Control Loop" diagnostic still counts them, as ROS 1 did.
- **Findings:**
  - With all controllers running a cycle goes over 1 ms about a dozen times a minute (before: about
    once). The EtherCAT round trip is ROS 1's (670 us average, about 930 us per-second maximum,
    D19; `ecat0` is at 100 Mbit with interrupt coalescing already minimal), the controllers add
    about 38 us on average (joint_state_broadcaster 15.6, arms 5 to 6, odometry 3.9, head 3.5,
    base 2.0, grippers under 1; at most about 130 us), so more of the round trip's tail crosses
    1 ms. An overrun cycle lasts 1.0x ms and the next starts at once; the loop stays at 1003 Hz
    (ROS 1 halts below 750 Hz). The 5.6 ms ones are the dropped frames of D28.
  - `pid_controller` (4.43) takes the measured velocity as its reference on activation
    (`set_current_state_as_first_setpoint`, default true) and writes no command while its reference
    is NaN; references do not time out. So after the launch or a release the arms, torso and head
    hold the velocity they had at that moment.
- **Verified on the robot:** `PR2 is ready` with all eight controllers active; on the e-stop release
  the restart and the motor release went through, and over the next 3 s no joint moved (arms at
  most 0.4 Nm, torso 8.6 N, head tilt 3.5 Nm at 1.308 rad after the soft limit safety lifted it);
  the joystick drove the base and opened and closed both grippers.
- **Known limits:** a joint still moving at the release (e.g. sagging on its springs) keeps that
  velocity until a reference arrives, and a reference stays until the next one; both want the
  command timeout of the custom controller (D30).

## D35: The base Hokuyo on c2, started over ssh from the one launch file

- **Status:** accepted (2026-11-26)
- **Context:** both Hokuyos (UTM-30LX) are plugged into c2 (pr2b), which now runs Jazzy in its own
  distrobox container, `ubuntu2404b`, with `ros-jazzy-urg-node`. ROS 1 started them from
  `pr2_bringup/pr2-c2.launch` through a `<machine>` tag; ROS 2 launch has no machine tag. The tilt
  laser was not used with ROS 1 (nothing at IAI commands `laser_tilt_controller`).
- **Decision:**
  - `hokuyos.launch.py` keeps ROS 1's parameters (`/base_scan`, frame `base_laser_link`, ±2.2689
    rad, no intensities). The tilt laser's driver only starts with `tilt_laser:=true`, unlike ROS
    1, which always ran it; `laser_tilt_controller` stays unported for now.
  - `pr2.launch.py` starts it on c2 (`hokuyos`, default true) through
    `pr2_ros2_bringup/scripts/pr2b_run.py`: `ssh pr2b docker start ubuntu2404b && docker exec -i
    ... pr2b_run.sh <workspace setup.bash> <ROS_DOMAIN_ID> <discovery range> ros2 launch ...`, with
    c1's workspace (the same path, home is shared) and discovery settings. `docker exec` leaves the
    command running when its client goes away, so `pr2b_run.sh` watches its stdin and stops the
    command with SIGINT at EOF; `pr2b_run.py` closes that stdin on SIGINT or SIGTERM, and it closes
    by itself if `pr2b_run.py` dies. ssh has to work without a prompt (BatchMode).
  - `pr2_analyzers.yaml` gets ROS 1's Lasers group back, with Base Hokuyo only
    (`find_and_remove_prefix: base_hokuyo_node`, 2 items); ROS 2's urg_node reports the same names
    ("Hardware Status", "Laser Scan topic status").
- **Alternatives:** `ssh -t` with `distrobox enter` (a closed connection leaves the command
  running in the container); starting `hokuyos.launch.py` on c2 by hand (still possible with
  `hokuyos:=false`).
- **Findings:** the container's `/home/ease` was read-only (no ROS log directory) after c2 booted:
  dockerd started before the `bg` NFS mount of `c1:/home`, so the container bound the directory
  of the root export underneath, and c1 exports `/` read-only. Restarting the container (`distrobox
  stop ubuntu2404b`) fixes it; to stop it coming back after every c2 boot, docker has to wait for
  the mount (e.g. `RequiresMountsFor=/home` on docker.service, needs sudo on c2; not done).
- **Verified:** `pr2b_run.py` stopped a dummy on c2 on SIGINT, SIGTERM and SIGKILL, and a c1 launch
  stopped a c2 launch and its child cleanly on Ctrl-C, with nothing left on c2. On the robot, from
  `pr2.launch.py`: `/base_scan` at 40.1 Hz on c1, stamps 1.5 ms old on arrival (c1 and c2 clocks
  agree), 1041 beams, plausible ranges, `base_laser_link` 0.275 m ahead of and 0.252 m above
  `base_link`; urg_node reports "Sensor works well." and 0 retrieve errors, and Lasers / Base
  Hokuyo is OK on the dashboard aggregator.

## D36: Localization: robot_localization on c1, nav2 map server and amcl on c2

- **Status:** accepted (2026-11-27)
- **Context:** IAI localized the ROS 1 robot with `iai_pr2_bringup/launch/pr2_map_joy_amcl.launch`:
  `map_server` with `maps/pr2_apartment_map-07-09-2022.yaml` and `amcl` on c2 (beam model,
  `omni-corrected`, 500 to 3000 particles, `base_footprint` in `odom_combined`). `odom_combined`
  came from `robot_pose_ekf` on c1 (`pr2_bringup/pr2.launch`), which fused `base_odometry/odom` with
  the torso IMU (`microstrain_3dmgx2_imu`). Jazzy has no `robot_pose_ekf`, and its
  `microstrain_inertial_driver` only speaks the protocol of the GX3/4/5, not the GX2's.
  `Pr2Odometry`'s own TF cannot stand in: as in ROS 1 it goes `base_footprint` -> `odom` (the robot
  as parent, which is why ROS 1 ran it with `publish_tf: false`), and its topic name follows
  `odom_frame`.
- **Decision:**
  - robot_localization's `ekf_node` on c1 (`config/ekf.yaml`) replaces `robot_pose_ekf`, with the
    odometry only until the IMU is ported: 30 Hz, sensor timeout 1 s (as ROS 1), 2D, TF
    `odom_combined` -> `base_footprint`. The odometry's pose is in frame `odom`, which is not in TF,
    so the filter integrates its velocities (vx, vy, vyaw, in `base_footprint` as the message has no
    child frame) instead of robot_pose_ekf's pose differences.
  - nav2's `map_server`, `amcl` and a lifecycle manager on c2 (`launch/localization.launch.py`,
    `config/amcl.yaml`) with ROS 1's parameters under their nav2 names. `omni-corrected` becomes
    `nav2_amcl::OmniMotionModel`: the code of both is the same (standard deviations as the square
    root of the alpha-weighted sums, same alpha indices), unlike ROS 1's uncorrected `omni`.
    `transform_tolerance` is 0.1, the second of ROS 1's two settings.
  - The map is copied unchanged into `pr2_ros2_bringup/maps` (`iai_pr2_bringup` is a catkin
    package in a code-iai repo).
  - `c2.launch.py` (like ROS 1's `pr2-c2.launch`) starts everything on c2: the Hokuyos and the
    localization. `pr2.launch.py` starts it through `pr2b_run.py` (D35), in place of
    `hokuyos.launch.py`, and the EKF on c1; argument `localization` (default true) switches both.
- **Differences from ROS 1:**
  - No IMU in the filter, and a different filter (above).
  - ROS 1's amcl started localizing at (0, 0, 0) with covariance 0.25 / 0.25 / 0.2 (`initial_cov_aa`);
    nav2's has no initial covariance parameters and publishes `map` -> `odom_combined` only after an
    initial pose arrives (RViz "2D Pose Estimate"). A one-shot ROS 1 start pose was considered and
    not added. ROS 1's amcl also took its last pose back from the parameter server after a restart;
    nav2's keeps it only within its process.
  - The filter's output is `/odometry/filtered` instead of `/robot_pose_ekf/odom_combined`; nav2
    publishes the particle cloud on every update (ROS 1: `gui_publish_rate` 10 Hz).
- **Findings:**
  - The map (2464 x 1600 cells at 0.0125 m, 3.9 MB) is published once, `TRANSIENT_LOCAL` (ROS 2's
    latching); it reaches c1 within 1 s. RViz's Map display subscribes `VOLATILE` by default and then
    shows nothing: set its Durability Policy to Transient Local.
  - On an initial pose amcl warns "Failed to transform initial pose in time (extrapolation into the
    future)": it looks the odometry up at the pose's time, newer than the 30 Hz filter's last
    output, and then uses the latest transform. ROS 1's amcl has the same fallback; harmless.
- **Verified on the robot:** with `ros-jazzy-robot-localization` on c1 and `ros-jazzy-nav2-amcl`,
  `-nav2-map-server` and `-nav2-lifecycle-manager` on c2, from `pr2.launch.py`: the map shows in
  RViz, amcl takes the initial pose and localizes, and `map` -> `odom_combined` -> `base_footprint`
  matches `/amcl_pose`.
- **Drive by joystick (2026-12-01):** 8.8 m within about 0.8 x 3.6 m, 0.29 m/s and 0.39 rad/s at
  most. The user watched the scan stay on the walls in RViz. The correction (`map` ->
  `odom_combined`, computed from `/amcl_pose` and the filtered pose at the same stamp) moved the
  robot by at most 11 mm and 0.36° per amcl update (median 3 mm, 0.08°), so it did not jump. Between
  start and end, amcl moved by 10 mm and 0.6°, the odometry by 142 mm and -0.4°, the filter by 24 mm
  and 3.7°. How close the robot really came to its start was not measured. Against amcl the filter's
  yaw changed by 3.4° over the drive, which amcl corrected. The sign fits the gyro drift (D43). No
  stall: no gap above 21 ms in the IMU, odometry or filter, and nothing new in the log.
- **Open:** the IMU (a GX2 driver port) into the filter.

## D37: The head Kinect on c2: freenect_stack ported, depth_image_proc fixed

- **Status:** accepted (2026-11-27)
- **Context:** The head Kinect (Kinect 360, USB on c2) ran in ROS 1 with code-iai's
  `freenect_stack` and the robot's `/etc/ros/noetic/freenect.launch`:
  - namespace `kinect_head`, with the URDF's frames `head_mount_kinect_rgb_optical_frame` and
    `head_mount_kinect_ir_optical_frame` and no `kinect_frames` TF;
  - `device_id` `#1`, the device's depth registration, and all of `rgbd_launch`'s processing;
  - `image_mode` 1 (SXGA RGB) and compressedDepth `png_level` 2 for `depth_registered/image_raw`,
    both set on the parameter server.

  `iai_kinect_bringup.launch` added `iai_kinect_watchdog`, which sets `image_mode` back from 2 to 1
  at 10 Hz. The `/etc/ros/openni_head.launch` it also includes no longer exists. Jazzy has no
  freenect driver (libfreenect 0.5.3 has no OpenNI2 plugin) and no `rgbd_launch`.
- **Decision:**
  - **`freenect_stack`**: forked to `pr2-config-iai/freenect_stack`, with `ros-jazzy-main` on
    code-iai's master and ported to ament.
    - `freenect_camera`: the nodelet is an rclcpp component (executable `freenect_node`), and its
      dynamic_reconfigure config became parameters with the same names, ranges and defaults.
    - `freenect_launch`: `freenect.launch.py` runs the driver and `rgbd_launch`'s processing as
      `image_proc` and `depth_image_proc` components in one container, with ROS 1's node names,
      topics and parameters, plus `kinect_frames`.
  - **`image_pipeline`**: forked to `pr2-config-iai/image_pipeline`, with `ros-jazzy-main` on 5.0.13
    (the installed version). It fixes `depth_image_proc`, and only that package is built from it.
    - The bug: `point_cloud_xyzrgb` resizes a larger RGB image to the depth size, then drops the
      frame anyway ("Depth resolution ... does not match RGB resolution ...").
    - Noetic has had these lines commented out since the resize was added (2012). The ROS 2 port
      (#362, 2018) re-enabled them, and every ROS 2 branch still has them. No upstream report was
      found.
    - Without the fix there is no `depth_registered/points` at SXGA RGB and VGA depth.
  - **`pr2_ros2_bringup`**:
    - `kinect_head.launch.py` includes `freenect.launch.py` with the robot's ROS 1 settings.
      `image_mode` and `png_level` come from `config/kinect_head_driver.yaml`.
    - It also starts `kinect_mode_watchdog.py`, a parameter client in place of the
      dynamic_reconfigure one.
    - `c2.launch.py` starts it with argument `kinect` (default true), which `pr2.launch.py` passes
      through `pr2b_run.py`.
- **Differences from ROS 1:**
  - A stream starts up to 0.1 s after its first subscriber. ROS 2's image_transport has no
    subscriber callbacks, so a 10 Hz check of the subscriber counts runs each publisher's connect
    callback when its count changes.
  - Driver parameters that ROS 1 set on the parameter server come from a file, through the new
    `driver_params_file` argument. The `png_level` name has a leading dot,
    `.depth_registered.image_raw.compressedDepth.png_level` (image_transport's name relative to
    the namespace), which rcl's `-p` and therefore `SetParameter` reject.
  - Default frame ids have no leading `/`, and `kinect_frames` has no `tf_prefix` (tf2 has neither).
  - `respawn` restarts the container. There are no bonds.
  - The camera info managers get nodes `rgb` and `ir`, so the `set_camera_info` services keep their
    ROS 1 names.
  - A mode change that the device does not support falls back to the default mode, as in ROS 1, and
    the corrected value is set back to the parameter afterwards.
  - The Kinect starts with `pr2.launch.py`. In ROS 1 it was started by hand.
- **Findings:**
  - The driver's warnings at startup, about no compatible image or depth mode and the fallback to
    the default, are ROS 1's: no stream runs yet at the first `configCb`. Both defaults are the
    requested modes.
  - There are no calibration files (`~/.ros/camera_info/{rgb,depth}_A00365A34357043A.yaml`), so
    the default intrinsics are used, as in ROS 1.
  - `projector/camera_info` is published only while the depth stream runs. With registration on,
    that means while `depth_registered/image_raw` has subscribers, as in ROS 1.
  - A `depth_registered/points` cloud is 9.8 MB: 640 x 480 points, NaN included, at 32 bytes. At
    10 Hz that is about 770 Mbit/s, so c1 gets about 3 Hz over the gigabit link (Fast DDS defaults).
    Consumers on another machine should use the images (the compressedDepth `png_level` 2 is for
    that) and build the cloud locally.
- **Verified on the robot:** with `libfreenect-dev`, `ros-jazzy-camera-info-manager`,
  `-image-proc`, `-depth-image-proc` and `-image-transport-plugins`, from `pr2.launch.py`. Measured
  on c2:
  - `depth_registered/image_raw` at 30 Hz, `rgb/image_color` (1280 x 1024) at 10 Hz,
    `depth_registered/points` at 10 Hz, and `/base_scan` unaffected at 40 Hz;
  - `image_mode` is 1;
  - the container uses about 50 % of one core while streaming the cloud.

  From c1, the images arrive at full rate.
- **Open:** camera calibration; the Orbbec (`2bc5:0402`) on c2; Fast DDS large-data settings if
  something on c1 needs the full cloud rate; an upstream issue or PR for the `depth_image_proc`
  bug.

## D38: The batteries: ocean_server on c2, power_monitor on c1

- **Status:** accepted (2026-11-27)
- **Context:** In ROS 1, `pr2-c2.launch` ran `ocean_battery_driver`'s `ocean_server` on c2
  (respawning; `number_of_ports` 4, `port0`-`port3` = `/etc/ros/sensors/battery0`-`3`,
  `debug_level` 0). `pr2.launch` ran `power_monitor` on c1 (respawning), which turns
  `battery/server2` and `power_board/state` into `power_state` for the dashboard. The
  "Power System" analyzer expected 21 items: the power board, `IBPS 0`-`3` and
  `Smart Battery 0.0`-`3.3`. Both packages are in our `pr2_power_drivers` fork, next to the
  ported `pr2_power_board` (D14 lists both on c2; `power_monitor` ran on c1).
- **Decision:**
  - **`ocean_battery_driver`** (`ros-jazzy-main` of `pr2-config-iai/pr2_power_drivers`): ported to
    ament.
    - `ocean_server` keeps the serial code, the threads (one per port), the diagnostics and the
      topics `battery/server2` and `battery/server` (with the ROS 2 field names).
    - It keeps the options `--debug`, `--count` and `--dev`, and the parameters `number_of_ports`,
      `portN`, `debug_level`, `lag_timeout` and `stale_timeout`.
    - `battery_check` is ported too.
  - **`power_monitor`**: ported, with the same estimators and parameters.
    - `power_state` is transient_local depth 1 (latched: a late subscriber gets the last message).
    - The latched `power_board/state` is subscribed transient_local.
    - dynamic_reconfigure became the parameter `power_state_estimator_` (0 fuel gauge,
      1 advanced). As in ROS 1 it is applied once at startup, before `estimation_method`
      (default `advanced`) is, so it reads 0 while the advanced estimator is active.
  - **`pr2_ros2_bringup`**:
    - `batteries.launch.py` (c2) runs `ocean_server` with ROS 1's parameters, on the host's
      `/etc/ros/sensors/battery0`-`3`, seen in the container under `/run/host`.
    - `c2.launch.py` starts it with argument `batteries` (default true), which `pr2.launch.py`
      passes through `pr2b_run.py`.
    - `pr2.launch.py` starts `power_monitor` on c1 with `advanced_log_file` set to
      `/run/host/var/ros/power_monitor/power.log`. That is ROS 1's default file on the host;
      c1's container has no `/var/ros`.
  - The Power System analyzer is ROS 1's again: timeout 10, `num_items` 21, `discard_stale`, the
    20 battery items expected, and `startswith` `Power board`, `IBPS` and `Smart Battery`.
- **Differences from ROS 1:**
  - On `MASTER_SHUTDOWN`, `power_monitor` now publishes `power_state` right away, as the code
    intends. ROS 1 deadlocked there: `powerNodeUpdate` held the update lock while publishing, and
    `extractObservation` locked it again (`boost::mutex` is not recursive). The lock is now
    released first.
  - The port threads of `ocean_server` share the node and its publishers. In ROS 1 each had its
    own node handle and publishers of the same node.
  - An empty `portN` counts as unset (ROS 1: `getParam` without the parameter).
  - log4cxx is no longer used. ROS 1 only set the logger to Info, which is ROS 2's default.
  - `battery_check` uses a ROS clock without a node in place of `ros::Time::init()`. After the
    5 s stop timeout it detaches the thread; ROS 1's `timed_join` left it running.
- **Findings:**
  - Port 3's IBPS answers, but it reports all four of its batteries as not present. So there is no
    `Smart Battery 3.x`, and Power System shows ERROR "Expected 21, found 17".
    - The driver builds the "Not present" error status but publishes only present batteries; that
      is ROS 1's code, so ROS 1 showed the same.
    - Ports 0-2 report 4 batteries each, at 16.2-16.5 V and 96-100 % charge, on AC.
  - The advanced estimator records history only when all 16 batteries report. With 12 it writes
    nothing and falls back to the fuel gauge figures. That is why `/var/ros/power_monitor` never
    existed under ROS 1.
  - `power_state` on AC with full batteries reads 0 min: the batteries report a time to full of 0
    (ROS 1's calculation).
- **Verified on the robot:** from `pr2.launch.py`:
  - `ocean_server` on c2 used ROS 1's ports and did not respawn;
  - `battery/server2` and `battery/server` came from all 4 IBPS, every 2-3 s each;
  - IBPS 0-3, Smart Battery 0.0-2.3 and the power board were OK in Power System;
  - `power_monitor` logged ROS 1's startup lines (log file, 0 observations, fuel gauge changed
    to advanced) and published `power_state` (advanced, 96 %, `ac_present` 12).

  The depth-1 `power_state` change was built after the test and not run on the robot.
- **Open:** port 3's battery pack (missing or disconnected?); the dashboard's battery display was
  not checked.

## D39: ROS 1's trajectory controllers and point_head_action are not ported

- **Status:** accepted (2026-11-27)
- **Context:** ROS 1's `pr2_default_controllers.launch` started `r_arm_controller`,
  `l_arm_controller`, `head_traj_controller` and `torso_controller`. All four are
  `robot_mechanism_controllers/JointTrajectoryActionController`. On top of them ran the actions
  `point_head_action` and the torso's `position_joint_action` (`single_joint_position_action`).
  ROS 2 runs velocity controllers on these joints instead (D27 to D31, D34).
- **Decision:** none of them is ported, as they are not needed. That includes the torso's
  `position_joint_action`, which works through `torso_controller`. The arms, torso and head stay
  under velocity control. `laser_tilt_controller` (a `LaserScannerTrajController`) is not covered
  by this decision.

## D40: Our own velocity controller: start at zero velocity, command timeout

- **Status:** accepted (2026-11-27)
- **Context:** the arm, torso, head and wrist velocity controllers were Jazzy's `pid_controller`
  (D27 to D31, D34). Two things were left open:
  - On activation, and on the restart before a motor release (D26), it took the measured velocity
    as its first reference. A joint moving at that moment, such as an arm sagging on its springs,
    kept that velocity until a reference arrived.
  - References never timed out, so the last velocity stayed active if the sender stopped.

  No velocity controller ran on the ROS 1 robot, and ROS 1's velocity controller code is
  experimental, so there is no ROS 1 behavior to follow here. D30 had already planned a controller
  of our own, with a command timeout and later acceleration feedforward.
- **Decision:** `pr2_ros2_control/JointVelocityController`, in the library `pr2_ros2_controllers`
  of `pr2_ros2_control`, replaces `pid_controller` in `controllers.yaml` for
  `r_wrist_velocity_controller`, `r_arm_velocity_controller`, `l_arm_velocity_controller`,
  `torso_velocity_controller` and `head_velocity_controller`.
  - The same interface as `pid_controller`, so the configuration, Giskard and the tools are
    unchanged:
    - the parameters `dof_names`, `command_interface` (`effort` only) and
      `reference_and_state_interfaces` (`[velocity]` only);
    - the gains `gains.<joint>.*` through `control_toolbox::PidROS`, so the PID, its anti-windup
      and the runtime gain changes are the same code;
    - `~/reference` (`control_msgs/MultiDOFCommand`, best effort, keep last 1) and
      `~/controller_state` (`MultiDOFStateStamped`, every cycle);
    - a NaN value keeps that joint's reference;
    - references without names are taken in `dof_names` order;
    - a reference with the wrong size or an unknown joint is ignored with a warning.
  - On activation, every reference is 0, the integrals are cleared, and references received
    before the activation are dropped.
  - `command_timeout` (0.2 s, as `base_controller`'s timeout; 0 turns it off): when no reference
    has arrived for that long, the references go to 0 and the PID holds the joints at zero
    velocity, with a log line.
  - On deactivation the efforts are set to 0. `pid_controller` left the last effort applied.
  - Infinite reference values are rejected.
  - Acceleration feedforward (D30) is not part of it yet; it waits for the 1 kHz recording.
- **Tests:** `test_joint_velocity_controller` (gtest) drives the controller through its lifecycle
  with real `~/reference` messages. It covers:
  - the start at zero, and dropping references sent before the activation;
  - names, order, NaN and invalid messages;
  - the timeout (the reference still applies at exactly 0.2 s and is 0 at 0.201 s), and the
    timeout off;
  - restart and deactivation;
  - configuring all five controllers from the robot's `controllers.yaml`, without warnings.
- **Verified on the robot:** from `pr2.launch.py`:
  - All controllers became active ("PR2 is ready"). The controller manager took 34 us per cycle on
    average (D34: about 38).
  - **E-stop release:** `pr2_control_node` restarted the seven commanding controllers in one switch
    before the motors were released. Over the next 10 s no arm, torso or head joint moved (to
    0.1 mrad), all references stayed 0, the arms needed at most 0.45 Nm, and the head tilt held the
    head with about 6.7 Nm.
  - **Timeout:**
    - One head pan reference of 0.1 rad/s, never repeated, applied within 1 ms.
    - The controller set it back to 0 after 0.201 s. The pan peaked at 0.105 rad/s, moved
      0.016 rad, stopped by 0.35 s and then held; the tilt did not move.
  - **`velocity_step_test.py`** on the head pan (`--keep-running`, ±0.2 rad/s, references every
    10 ms):
    - +0.202 and −0.195 rad/s in the second half of the steps, stopping within 0.011 rad;
    - the tilt did not move;
    - the timeout fired only after the sequence ended, once.

## D41: The EKF at 100 Hz instead of ROS 1's 30 Hz

- **Status:** accepted (2026-11-27)
- **Context:** Giskard closes its loop at 80 Hz (`pr2_velocity.py`) on the base pose from
  `/odometry/filtered` and on the arm joints from `/joint_states` (100 Hz). The EKF ran at ROS 1's
  30 Hz (D36). Measured with Giskard base goals (15 cm sideways at 0.19 m/s): the base overshoots
  by 9 to 11 mm, about the distance it covers in 50 ms, so Giskard brakes on a pose that is too old.
  In a goal for the whole chain from `map` to a gripper, the base pose is up to 33 ms older than
  the arm joints it is combined with. `/base_odometry/odom`, the filter's only input, comes at
  99 Hz.
- **Decision:** `frequency: 100.0` in `config/ekf.yaml`, the rate of the odometry and of
  `/joint_states`. Asked for by the user.
- **Difference from ROS 1:** robot_pose_ekf ran at `freq: 30`.
- **Measured on the robot (2026-12-01):** `~/libs/pr2_base_measure.py` on c1 (coraplex
  `NavigateAction` through Giskard, goal threshold 10 mm, goals in `odom_combined`), as on 2026-11-27
  at 30 Hz. Giskard had the same 80 Hz and 0.5 s braking in its configuration both times (restarted
  after that change). On 2026-11-27 the EKF did not use the IMU yet (D43), so the rate is not the
  only difference. 15 cm sideways, peak command 0.19 m/s, one run each way at 30 Hz, three at 100 Hz:

  | | overshoot | error after settling |
  |---|---|---|
  | 30 Hz left, right | 8.6, 10.6 mm | 7.1, 9.6 mm |
  | 100 Hz left | 6.2, 7.5, 6.4 mm | 5.3, 6.7, 5.7 mm |
  | 100 Hz right | 6.7, 6.9, 7.1 mm | 6.5, 7.0, 7.0 mm |

  - The mean overshoot fell from 9.6 to 6.8 mm. Errors are against the EKF, not the floor. No stall
    of the EKF, the wheel odometry or the IMU between 2 s before a goal and the stop in these six
    runs at 100 Hz.
  - In all eight 15 cm runs the goal counted as reached within 10 mm of it. Where it was checked
    (both at 30 Hz, the first three at 100 Hz), the command there was still 0.12 to 0.15 m/s. That
    probably explains part of the remaining overshoot (not tested).
  - The first goal after the Giskard start (5 cm left) overshot by 37.0 mm and ended 34.4 mm off, but
    Giskard reported success. Its commands came at 40 Hz instead of 82, and braking took 0.69 s
    instead of about 0.4. The next one (5 cm right, 82 Hz) overshot by 2.6 mm. The cause of the slow
    loop is not known. amcl's corrections and a wrong `map` -> `odom_combined` in Giskard do not
    explain the error.
- **Whole chain goal on the robot (2026-12-01):** after parking both arms (11.2 s, largest error 0.003
  rad, base at rest), `r_gripper_tool_frame` to (0.6, -0.3, 1.1) m in `base_footprint`, facing
  forward, chain from `map`, self-collision avoidance on. It took 7.7 s; Giskard's world has the
  gripper at (0.604, -0.297, 1.101) m and 0.4 degrees in the start frame. In that world the base
  moved 0.18 m forward, 0.33 m left and turned 4.6 degrees left; the EKF path is 0.38 m, without
  going back at the end. The torso did not move.
  - Fast caster turns, but no back and forth: 1 to 3 reversals per caster in 5.6 s (2 to 3 in the 1.3
    s of the 15 cm goals) and no jumps of the commanded direction over 45 degrees. The peak, 9.0 rad/s
    (front left), is the alignment at the start. The casters also turned at about 2 to 3 rad/s around
    2.2 s, when the command slowed from 0.11 to 0.04 m/s and its direction at the front left caster
    swung from 71 to 37 degrees and back to 60 (cause unknown), and at up to 3.4 rad/s after the last
    command.
  - Giskard sent its commands at 58 Hz throughout (17 ms median, 25 ms at most), not at its
    configured 80 Hz; park ran at 63 Hz and the base goals at 80 to 82 Hz. Effect on the casters: not
    known. Cause: see the next point.
  - No EKF, IMU or odometry stall. amcl's corrections moved the robot by at most 8.8 mm and 0.3
    degrees per update.
- **Giskard's cycle time (2026-12-01, offline on c1 with the robot's software stopped):** c1 is a Ryzen
  9 5950X, about 95% idle with the launch and Giskard up and no goal running. Simulated goals, live
  URDF, 0.5 s braking, 80 Hz (41 steps, 12.5 ms per cycle) unless noted, mean time per cycle. One run
  per row, three for the first:

  | Goal | Cycle | QP solve | Variables |
  |---|---|---|---|
  | reach, avoidance and arm limit (as on the robot) | 9.0 to 9.7 ms | 7.5 to 7.6 ms (two runs) | 1993 |
  | reach, arm limit only | 8.8 ms | 7.1 ms | 1992 |
  | reach, avoidance only | 6.5 ms | 4.6 ms | 1207 |
  | reach, neither | 4.6 ms | 3.1 ms | 886 |
  | reach, both, 60 Hz (31 steps, 16.7 ms) | 7.4 ms | 5.8 ms | 1493 |
  | reach, both, 0.3 s braking (25 steps) | 6.2 ms | 4.6 ms | 1193 |
  | park, both / avoidance only | 8.0 / 5.9 ms | 6.7 / 4.1 ms | 1680 / 1134 |
  | base, 15 cm | 2.1 ms | 0.9 ms | 246 |

  - `JointVelocityLimit` on both arms adds one inequality with its own slack per joint and step (14 x
    39 = 546). In the reach without avoidance it also adds 287 equalities, which fits the 7 joints of
    the otherwise unused left arm (7 x 41).
  - The simulation leaves out the robot's inputs. With a recorded message, writing them takes 2.3 ms
    and announcing them 0.3 ms (2.7 ms together): each of the 8 robot parts goes through all 45 joints
    every cycle (1.2 ms), and the base pose takes 1.0 ms. The full input
    path is in the next point.
  - During one simulated reach the busiest thread's core read 3.6 to 4.7 GHz (5.08 GHz at most).
    `performance` was not tried.
- **Reach with the real `pr2_velocity` configuration and a fake robot (2026-12-01):** on its own ROS
  domain, with joints, odometry and its tf at 100 Hz, `map` to `odom_combined` at 20 Hz and
  `robot_state_publisher`. One run each. The base moves 0.18 m forward and 0.33 m left, as on the
  robot (the turn is 3.2 degrees, on the robot 4.6).

  | Mean per cycle | With the arm limit | Without |
  |---|---|---|
  | Command rate (robot, with limit: 58 Hz) | 65.1 Hz | 79.6 Hz |
  | Cycle | 15.3 ms | 12.3 ms (37% over 12.5 ms) |
  | QP solve | 8.1 ms | 4.9 ms |
  | Inputs: all | 6.0 ms | 6.0 ms |
  | of which tf lookup / base pose / joints | 2.2 / 1.5 / 1.4 ms | 2.2 / 1.6 / 1.4 ms |
  | Elapsed minus CPU time of the control thread | 1.8 ms | 1.7 ms |
  | Sending commands | 0.2 ms | 0.2 ms |

  - So most of the cycle is the control thread's own CPU time, not waiting. The rest of the inputs' 6.0
    ms is mostly announcing the state. The tf lookup and the base pose each announce it too.
  - Against the robot with the limit (17.2 ms, median) the fake robot is about 2 ms faster (15.05 ms).
    The next point compares them without it.
  - `ControlLoopProfiler` itself costs about 0.02 ms per cycle (16 timed calls that do nothing). The
    additions in `pr2_velocity_profiled.py` were not measured separately.
- **Profiled on the robot, without the arm limit (2026-12-01):** one run each, with
  `pr2_velocity_profiled.py`, no EKF, IMU or odometry stalls. Park from close by (0.44 rad at most)
  took 4.4 s; its largest final error was 0.0095 rad and the base stayed still. The reach, with the same
  target, took 7.5 s. In Giskard's world the gripper ended at (0.601, -0.303, 1.101) m and the base moved
  0.18 m forward, 0.33 m left and turned 3.4 degrees left.

  | Mean per cycle | Park | Reach | Reach, fake robot |
  |---|---|---|---|
  | Cycle starts | 74.0 Hz | 69.7 Hz | 79.6 Hz |
  | Cycle | 13.2 ms | 14.3 ms | 12.3 ms |
  | Over 12.5 ms | 65% | 87% | 37% |
  | QP solve | 4.7 ms | 5.6 ms | 4.9 ms |
  | Inputs: all | 6.9 ms | 7.1 ms | 6.0 ms |
  | of which tf lookup / base pose / joints | 2.7 / 1.7 / 1.6 ms | 2.7 / 2.0 / 1.6 ms | 2.2 / 1.6 / 1.4 ms |
  | CPU time of the control thread | 11.1 ms | 12.1 ms | 10.7 ms |
  | Elapsed minus that CPU time | 2.1 ms | 2.2 ms | 1.7 ms |
  | Involuntary context switches | 19.4 | 18.9 | 7.0 |

  - The 2.0 ms between the robot and the fake robot (reach) is spread over the cycle: solver +0.6, inputs
    +1.0, the rest smaller. 1.4 ms of it is CPU time of the control thread, 0.5 ms waiting. The thread is
    also interrupted more often. Whether the cause is the clock speed, the caches or the interruptions
    is not known.
  - Casters in the reach: 1 to 3 reversals, no commanded jumps over 45 degrees, at most 6.3 rad/s
    (9.0 at 58 Hz). The casters started at other angles, so one run each does not show an effect of
    the rate. The rapid rotations did not appear here either.
  - In park the joints reached 0.7 to 0.9 rad/s (left elbow 0.68, right elbow 0.90). Both upper arm rolls
    and the right forearm and wrist rolls overshot by 0.035 to 0.038 rad and came back. The effort
    was at most 5.2 Nm.
- **Cheaper inputs in Giskard (2026-12-01, 75b22dd14b on `pr2-velocity-config`):**
  each joint source finds its joints once, until the reported names or the world model change; all
  inputs of a cycle are announced to the world once, not three times; `lookup_pose` takes the
  transform from tf directly. Reach with the fake robot, two runs, no arm limit:

  | Mean per cycle | Before (one run) | After |
  |---|---|---|
  | Cycle | 12.3 ms | 10.1 to 10.2 ms |
  | Over 12.5 ms | 37% | 4% |
  | Inputs: all | 6.0 ms | 3.6 to 3.7 ms |
  | of which tf lookup / base pose / joints | 2.2 / 1.6 / 1.4 ms | 1.9 / 1.1 to 1.2 / 0.07 ms |

  - The goal ends in the same place, within 1 mm. The robot's cycles take about 16% longer, so about
    11.7 ms are expected there.
  - The poses now take most of the input time, mostly CasADi on plain numbers. Compiling that once per
    connection was left out: the fixed offsets of a connection can change after its creation, and
    compiled code would keep the old ones.
  - Tests: 51 input tests pass. 9 are new; 4 of them failed before the change. The other failures (10
    in the ROS and world tests, 10 in four Giskard files) come from robot and environment packages that
    are not installed. The first 10 also fail without the change. `krrood check --since HEAD` passes.
- **On the robot with the cheaper inputs (2026-12-01):** the same park and reach, one run each, no EKF,
  IMU or odometry stalls.

  | Mean per cycle | Park before | Park now | Reach before | Reach now |
  |---|---|---|---|---|
  | Cycle starts | 74.0 Hz | 79.6 Hz | 69.7 Hz | 80.1 Hz |
  | Cycle | 13.2 ms | 10.6 ms | 14.3 ms | 11.6 ms |
  | Over 12.5 ms | 65% | 8% | 87% | 23% |
  | Inputs: all | 6.9 ms | 4.2 ms | 7.1 ms | 4.2 ms |
  | QP solve | 4.7 ms | 4.8 ms | 5.6 ms | 5.6 ms |

  - Park (0.47 rad at most, 0.44 before) took 4.6 s; its largest final error was 0.0048 rad. The same
    four rolls overshot by 0.007 to 0.011 rad instead of 0.035 to 0.038. The left elbow reached 1.01
    rad/s and 6.0 Nm (the model limit is 1.0 rad/s).
  - In the reach, the base moved 0.17 m forward, 0.33 m left and turned 4.6 degrees left. In Giskard's
    world the gripper ended at (0.601, -0.293, 1.101) m, 7 mm from the target (3 mm before).
  - Casters in the reach: at most 4.4 rad/s (6.3 at 70 Hz, 9.0 at 58 Hz), 1 to 3 reversals and no
    commanded jumps over 45 degrees. They started at other angles each time, so this does not show an
    effect of the rate. The rapid rotations did not appear.
- **70 Hz (2026-12-01, the user's decision, 53bd382c6b):** for more room in the control cycle. With the
  same 0.5 s braking, the horizon is 37 steps instead of 41 and a cycle has 14.3 ms instead of 12.5. Not
  run on the robot yet.


## D42: The torso IMU: microstrain_3dmgx2_imu from upstream's ROS 2 branch, made to behave as ROS 1

- **Status:** accepted (2026-11-27)
- **Context:** ROS 1 `pr2_bringup/pr2.launch` ran Noetic's `microstrain_3dmgx2_imu` 1.5.13
  `imu_node` on c1 (3DM-GX2 at `/etc/ros/sensors/imu` -> `/dev/ttyUSB0`, `imu` remapped to
  `torso_lift_imu`) and `imu_monitor` (gyro drift diagnostic, from `base_odometry/odometer`).
  Jazzy has no GX2 driver (D36). Upstream ros-drivers/microstrain_3dmgx2_imu has a
  `dashing-devel` branch, a ROS 2 conversion of 1.5.13 with the device library (`3dmgx2.cc`)
  unchanged.
- **Decision:**
  - Fork pr2-config-iai/microstrain_3dmgx2_imu, `ros-jazzy-main` from `dashing-devel`
    (upstream = ros-drivers), with these changes so it behaves as 1.5.13:
    - Names as ROS 1: `imu/data`, `imu/is_calibrated` (latched), `imu/calibrate`, private
      `~/add_offset`, `~/self_test` (dashing had them all without the `imu/` namespace).
    - One thread, as ROS 1: the read loop runs the executor between readings (`spin_some`), so the
      services, the self test and the diagnostics (1 s updater timer) never run concurrently with
      the serial reads. Dashing read in its own thread next to the executor (calibrate and self
      test raced the reads on the port), published diagnostics after every reading (100 Hz,
      `force_update`) and never joined the thread (abort on shutdown).
    - A plain `imu_node` executable instead of the component; parameters declared with ROS 1's
      defaults (dashing's untyped `declare_parameter` no longer works); log4cxx dropped.
  - `imu_monitor` ported in our pr2_robot fork, same logic, rclpy.
  - `pr2.launch.py` starts both on c1 (argument `imu`, default true) with ROS 1's parameters; three
    remaps replace ROS 1's namespace remap. Devices/IMU analyzer as in ROS 1 (4 items).
- **Differences from ROS 1:**
  - ROS 1's unused `autostart` parameter is left out.
  - The self test's Resume Test calls `initTime` again before restarting the stream. Measured
    without it: after a self test (passed, 18 s) the stamps were about 93 s behind and nearly all
    stamp gaps were zero or negative, recovering only about 2 s per minute. The device library
    times each sample from the IMU's ticks since `initTime`, counting the wraps of the 32-bit
    counter (every 2^32 / 19660800 Hz = 218 s); the Gyro Bias Test's `initGyros` zeroes that wrap
    count, so after a wrap the stamps jump back by 218 s and the time filter (gain 0.01 per second)
    recovers slowly. The calibrate service is not affected: it runs `initGyros` right after
    `initTime`. Verified with the fix: self test 240 s after `initTime`, stamps afterwards 10 ms
    apart and 43 ms before arrival (as before the test). The self-test code is 1.5.13's, so ROS 1
    should behave the same (not checked). Nothing calls the self test automatically, in ROS 1 or
    here.
- **Verified on the robot (2026-11-27):** 100 Hz, stamps 10 ms apart and 40 ms (`time_offset`)
  before arrival, |a| 9.84 m/s^2, Devices/IMU 4 items OK, self test passed (18 s), calibrate
  service succeeded (15.6 s, drift 27 < 90 mdeg/s) with correct stamps afterwards.
- **Needs:** `ros-jazzy-self-test` in the c1 container.
- **Open:** the IMU in the EKF (how to fuse it is a separate decision).

## D43: The IMU in the EKF: its yaw changes (differential), as robot_pose_ekf

- **Status:** accepted (2026-11-27)
- **Context:** ROS 1's robot_pose_ekf (read from its source) fused, at every update, the change of
  the IMU's yaw since the previous update (relative measurement, variance orientation covariance
  x dt^2) plus the IMU's absolute roll and pitch; x and y came from the odometry. With the IMU's
  orientation variance (0.00017^2 = 2.9e-8) against the odometry's (rotation_stddev 0.017:
  2.9e-4 while moving, 1e-12 while still), the yaw followed the IMU while the base moved and was
  held by the odometry while it stood still, so gyro drift (the Inertia-Link has no magnetometer;
  27 mdeg/s at the calibration of D42) could not turn a standing robot. robot_localization has no
  identical mode.
- **Decision:** `imu0: /torso_lift_imu/data` with yaw only, `imu0_differential: true`: the filter
  differentiates consecutive IMU orientations into a yaw rate with variance
  2 x orientation_stdev^2 x dt.
  - robot_localization raises every measurement variance below 1e-9 to 1e-9 (`ekf.cpp`). With
    ROS 1's `orientation_stdev` 0.00017 the IMU's yaw rate variance is 5.8e-10, so it and the
    odometry's standstill 1e-12 both became 1e-9 and weighed the same. Measured: at standstill the
    filtered yaw drifted -0.77 deg in 80 s, half the IMU's -1.46 deg, with the odometry at 0.
  - Raising the driver's `orientation_stdev` to 0.007 (variance 1e-6) did not help: the filtered
    yaw still drifted half as fast as the IMU's (-0.92 vs -1.83 deg in 80 s). robot_localization
    predicts to each measurement's stamp, and its yaw rate process noise (0.02 x dt) adds about
    1e-4 between an odometry and the next IMU message, far above both variances, so each message
    overwrites the yaw rate. A simulation of that filter gives the same half (0.52 and 0.50), and
    shows that no IMU variance gives both no standstill drift and an IMU-dominated yaw rate while
    turning (1e-4: 13 % drift, 74 % IMU; 1e-2: 0 %, none). ROS 1 applied both sensors in one
    update, without a prediction between them.
  - So `imu_standstill_gate` (pr2_ros2_bringup, C++) republishes `/torso_lift_imu/data` as
    `/torso_lift_imu/data_ekf`, with the orientation variance set to 1e3 when the odometry at the
    IMU message's stamp reports standstill (all velocities within 1e-8, Pr2Odometry's own condition
    for its 1e-12), unchanged otherwise and when there is no odometry (none within 1 s; ROS 1 then
    used the IMU alone). Simulated: 0 % drift at standstill, 95 % IMU while turning. The driver
    keeps ROS 1's `orientation_stdev` 0.00017. The gate adds about 0.5 ms to the IMU path (measured
    publisher to subscriber through it, isolated); the odometry path is untouched. Chosen by the
    user over gating inside the driver (would tie it to the base odometry) and over a fork of
    robot_localization. The IMU orientation is turned into `base_footprint` through the
  constant mounting rotation (`imu_joint`, upside down; robot_localization subtracts its
  roll/pitch/yaw offsets, so the base's yaw is the IMU's minus a constant pi). The IMU's stamps
  are 40 ms older than the odometry's (D42 `time_offset`), so `smooth_lagged_data: true` with
  `history_length: 0.5` inserts them at their time (robot_pose_ekf updated at the older sensor's
  stamp). Chosen by the user from three options.
- **Alternatives:** `imu0_relative` (absolute IMU yaw from its first value: the IMU sets the yaw
  even while the base stands, so gyro drift turns a standing robot, and an IMU orientation reset
  turns the heading); the gyro's yaw rate (raw gyro instead of the IMU's orientation, weighted
  only about 2:1 against the odometry while moving).
- **Differences from ROS 1:**
  - No IMU roll and pitch (2D mode, D36).
  - robot_localization's differential covariance (sum of both variances x dt) instead of
    robot_pose_ekf's (variance x dt^2).
  - The EKF reads the IMU through `imu_standstill_gate` (one more node).
- **Consequences:** with `imu:=false` the filter has no IMU input and runs on the odometry alone.
  The gate runs with `localization` (as the EKF).
- **Verified on the robot (2026-11-27, standstill only):** over 80 s the filtered yaw stayed at
  0.00 deg while the IMU's yaw drifted -0.73 deg (as ROS 1 in the baseline bag: odom_combined yaw
  constant over 30 s with the IMU running). The gate gated every message at standstill and added
  0.18 ms median, 0.28 ms 99th percentile, to the IMU path.
- **Turn in place (2026-12-01, joystick, up to 0.23 rad/s, then back):** left (positive yaw) in two
  parts, then right. Yaw changes from the first motion until the base had settled:

  | | odometry | IMU | filtered | amcl |
  |---|---|---|---|---|
  | left | +84.0° | +83.6° | +83.6° | +82.6° |
  | right | -87.1° | -84.6° | -85.3° | -86.5° |

  - The signs agree, and so do the peak rates of the odometry and the filter (0.228 and 0.227 rad/s).
    The IMU's own z rate has the opposite sign because it is mounted upside down; the EKF uses its
    orientation. While turning, the filtered yaw stayed within 0.5° of the IMU's, also when the
    odometry was up to 2.6° away from it: so the gate passes the IMU on. (The covariances were not
    recorded.) In 37 s of standstill before the turn the IMU's yaw drifted 1.7° and the filtered yaw
    0.00°.
  - The gyro drift was about 45 mdeg/s (D42: 27 at its calibration, 18 to 23 in the tests above). It
    still reaches the filtered yaw while the odometry reports motion, which includes about 8 s of
    settling after each turn (at most 0.6° in the odometry, against the turn). Over both turns:
    filtered -1.7°, odometry -3.0°, IMU without its drift about -2.9°, amcl -3.9°. There is no
    ground truth, and amcl's accuracy was not measured.
  - No EKF or IMU stall in the recording. Not compared with ROS 1.

## D44: The computer monitors: pr2_computer_monitor ported, with ntpsec, mpstat and hwmon

- **Status:** accepted (2026-11-27)
- **Context:** ROS 1 started `pr2_computer_monitor`'s `ntp_monitor.py`, `cpu_monitor.py` and
  `hd_monitor.py` on c1 (`pr2_bringup/pr2.launch`) and on c2 (`pr2-c2.launch`), for the Computers
  group of the diagnostics. What they actually reported under ROS 1 (logs of 2026-11-25/26, the
  baseline bag of D6):
  - c1 ran `pr2_fixes`' copy. NTP worked (0.de.pool.ntp.org and itself). CPU Temperature held only
    the clock speeds (IPMI, core temperatures and clock enforcement off). CPU Usage was always
    "Unable to Check CPU Usage": `mpstat` is not installed on either computer. `hd_monitor` died at
    startup: no hddtemp daemon runs, and the error path then calls `isnumeric()` on an int, so c1
    published no HD items at all.
  - c2 ran Noetic's stock copy, whose Python 3 bytes/str bugs broke all three: `ntp_monitor`
    crashed, `cpu_monitor` and `hd_monitor` logged a traceback for every check.
  - In Ubuntu 24.04, `ntpdate` is ntpsec's shim over `ntpdig`, with different output
    (`<date> <time> (<tz>) <offset> +/- <error> <host> ...` instead of `... offset <offset>, ...`).
    `hddtemp` is gone. Both drives (c1 Samsung 990 PRO, c2 Samsung 980) are NVMe, and the kernel's
    `nvme` hwmon sensor gives their temperatures without root.
- **Decision (the user chose each point):**
  - Port the three scripts in our pr2_robot fork from `pr2_fixes`, rclpy, ament_cmake. Same checks,
    thresholds, item names and keys. ROS 2 needs these changes:
    - rclpy's `DiagnosticStatus` level constants are `bytes`, and an int level aborts
      serialization. `cpu_monitor` and `hd_monitor` therefore compute with int levels, as ROS 1
      did, and convert them when publishing. A `Time Since Last Update` value is now `'0'` instead
      of the int `0`, because rclpy rejects non-string values; ROS 1 replaced it before publishing.
    - The `cpu_monitor` parameters accept ints and floats, as in ROS 1.
  - `ntp_monitor` parses ntpsec's output (install `ntpsec-ntpdate`). The user chose this over
    running the host's NTP Classic `ntpdate` through the host loader, which also works.
  - Install `sysstat` (mpstat), so CPU usage, load and memory are checked for real. c2's
    `num_cores` is 32 (ROS 1: 12, which would now report "Incorrect number of CPU cores").
  - `hd_monitor` reads drive temperatures from hwmon instead of hddtemp: `nvme` and `drivetemp`
    sensors, `temp1_input` rounded to whole degrees C, the namespace's or block device's `/dev`
    name, and the model as Device ID. Thresholds stay at ROS 1's 55/70 C. The error path returns a
    string, so it no longer kills the node.
  - Not ported (not started on the robot): `network_detector`, `wifi_monitor.py`,
    `nvidia_temp.py` and the demo launch files.
  - `computer_monitor.launch.py computer:=c1|c2` starts the three monitors with ROS 1's node names,
    arguments and parameters. `pr2.launch.py` includes it for c1 and passes the argument
    `computer_monitor` (default true) to `c2.launch.py`, which includes it for c2. The ssh to c2
    also starts for it, so "without c2" now needs `computer_monitor:=false` as well.
  - The analyzers get ROS 1's Computers group (CPU, Clocks) without Network, expecting what the
    monitors publish. ROS 1 expected 'NTP offset from c1 to 10.68.255.1' (it checks
    0.de.pool.ntp.org), and did not expect 'c2 HD Usage'. Matching is by `startswith`, as
    elsewhere (D14).
- **Verified (2026-11-27, ROS_DOMAIN_ID 77, isolated from the robot):**
  - Each node on c1 and in c2's container:
    - NTP offsets as ROS 1 reports them.
    - CPU Usage of all 32 cores with load and memory.
    - HD Temperature: 36 C (c1) and 33 C (c2).
    - HD Usage of `$HOME`, which on c2 is c1's NFS export, as in ROS 1.
    - All nodes exit cleanly on SIGINT.
  - On c1: `computer_monitor.launch.py` with the aggregator. All c1 items are OK under
    Computers/CPU and Computers/Clocks; the c2 items are Missing, since c2 was not running.
  - Not yet run: `pr2.launch.py` with c2.
- **Found:** 'NTP offset from c2 to c1' is WARN, about -3.8 ms against the 500 us tolerance (ROS 1
  never showed it, since its c2 `ntp_monitor` crashed). c2's chrony has `server c1 ... prefer`, but
  c1 is not among its sources (`chronyc sources`), so c2 follows internet servers. That is a host
  setting on c2 (no sudo there).
- **Needs:** `ntpsec-ntpdate` and `sysstat` in both containers (`rosdep` installs them through the
  keys `ntpdate` and `sysstat`).

## D45: Load average thresholds scaled to the 32 cores of c1 and c2

- **Status:** accepted (2026-11-27)
- **Context:** with `mpstat` installed (D44), the dashboard showed c1's CPU Usage as WARN "High
  Load". The CPU itself was nearly idle: 1.1 % per core on average and 7 % at most, with
  `pr2_control_node` the largest process at 21 % of one core. The warning came from
  `cpu_monitor`'s load average check, which warns above 5.0 (1 min) or 3.0 (5 min); c1's 5 min load
  was 3.42. Those thresholds date from the original PR2's computers, with 8 cores
  (`cpu_monitor`'s default `num_cores`). c1 and c2 have 32 cores each, so a load of 3 is about a
  tenth of the machine. ROS 1 raised the same warning (the baseline bag of D6 has "Unable to Check
  CPU Usage, High Load").
- **Decision (the user's):** scale the thresholds to the core count, four times ROS 1's:
  `load1_threshold` 20.0 and `load5_threshold` 12.0 on c1 and c2, set in
  `computer_monitor.launch.py`. The monitor code is unchanged.

## D46: ROS 1's `ethercat_relay` is not ported

- **Status:** accepted (2026-11-27)
- **Context:** ROS 1's `pr2.launch` ran `ethercat_relay` (`topic_tools relay`), which republished
  `pr2_ethercat/motors_halted` as `pr2_etherCAT/motors_halted`, the topic's name from before the
  realtime node was renamed. In ROS 2, `ethercat_hardware` publishes `/pr2_ethercat/motors_halted`
  (D14), which the dashboard aggregator and ROS 1's `calibrate_pr2.py` subscribe to. A search of
  `pr2_fixes`, `/opt/ros/noetic`, the ROS 2 workspace and the rest of `~/workspace` found no
  subscriber of `pr2_etherCAT/motors_halted`; the relay's line in `pr2.launch` was the only
  occurrence.
- **Decision (the user's):** do not port the relay. ROS 2 publishes only
  `/pr2_ethercat/motors_halted`.
- **Consequences:** code outside `~/workspace` that still subscribes to the old name (other
  machines, old scripts) gets nothing and must use `/pr2_ethercat/motors_halted`. Should it turn
  up, the relay can be added to `pr2.launch.py` (`topic_tools relay`, Jazzy); note that a plain
  relay does not keep the topic's transient_local QoS.

## D47: The calibration: ROS 1's controllers as ros2_control controllers, calibrate_pr2.py on the controller manager

- **Status:** accepted (2026-11-28); ported and tested offline (simulated joints, mock hardware). Run
  on the robot on 2026-12-01 with the wrist fix, without a power cycle (end of this entry).
- **Context:** pr2_ros2_control used the zero offsets that ROS 1's calibration left on the motor
  boards; after a power cycle (the boards keep them in RAM) ROS 1 had to calibrate first. ROS 1's
  calibration is `pr2_calibration_controllers` (realtime controllers that drive each joint to its
  optical switch, set the actuator's zero offset and mark the joint calibrated) sequenced by
  `pr2_bringup`'s `calibrate_pr2.py`, with `robot_mechanism_controllers/JointPositionController`
  holding the arms and the torso; the default controllers waited for it
  (`spawner --wait-for=calibrated`).
- **Decision (the user's choices: ros2_control controllers, wait for the calibration, port the
  wrist as is):**
  - `pr2_ros2_control` exports what the controllers touched in ROS 1's mechanism model: per
    actuated joint a `calibrated` command interface (sets `JointState::calibrated_` for the joints
    of its transmission; while claimed the joint gets effort although uncalibrated, as in ROS 1),
    and per calibrated actuator (24) a `<gpio>` with the states `actuator_position`,
    `calibration_reading`, `calibration_rising_edge`, `calibration_falling_edge`, `zero_offset`
    and the command `zero_offset` (applied in `write()`, stored on the board like ROS 1's). Both
    commands only for `commanded_joints` (D20). `joint_state_broadcaster` also publishes the joints'
    `calibrated` states (`/dynamic_joint_states` only).
  - `pr2_calibration_controllers`: Joint, Wrist, Gripper and CasterCalibrationController as
    ros2_control controllers with ROS 1's state machines (line by line), parameters, `~/is_calibrated`
    service and `~/calibrated` topic. Their velocity loops are `robot_mechanism_controllers`'
    JointVelocityController with Noetic's Pid (`ros1_pid.h`, moved there from
    `pr2_mechanism_controllers`), embedded as in ROS 1. The wrist's transmission math is
    WristTransmission's, read from the robot description (a test checks it against
    `pr2_mechanism_model`). FakeCalibrationController is not built.
  - `robot_mechanism_controllers/JointPositionController` ported for the hold controllers.
  - `pr2_ros2_control/config/calibration_controllers.yaml`: ROS 1's
    `pr2_calibration_controllers.yaml` and `pr2_joint_position_controllers.yaml` (IAI), anchors
    expanded, values unchanged (checked by a round trip; every interface, transmission and
    calibration edge they need checked against the generated robot description).
  - `pr2_ros2_bringup/scripts/calibrate_pr2.py`: ROS 1's script (sequence, hold positions, flags,
    `calibrated`, `calibration_status`, diagnostics, "on hold" while the motors are halted) on the
    controller manager's services.
  - `pr2.launch.py` (`calibrate:=true` by default) starts it and starts the default controllers'
    spawners when `wait_for_calibrated.py` has seen true on `/calibrated`. `laser_tilt_mount_joint`
    joins `COMMANDED_JOINTS` (for `cal_laser_tilt`). `calibrate:=false` keeps the previous
    behaviour (spawners at once; uncalibrated joints' controllers do not start).
- **Deviations from ROS 1:**
  - "Already calibrated": ROS 1's controllers decided at load (non-zero zero offset, unless the
    `force_calibration` parameter) and `is_calibrated` reported it before the start. A ros2_control
    controller cannot read interfaces before it is active, so `calibrate_pr2.py` reads the joints'
    `calibrated` states (set by pr2_ros2_control from the same offsets) until it starts a group,
    and `--force_calibration` makes that false. The controllers always calibrate when started (as
    ROS 1's did once started, since `starting()` reset them). ROS 1's wrist checked `actuator_l`
    twice; here both wrist joints must be calibrated.
  - After "hit the falling edge instead of the rising edge" (joint, caster) ROS 1 slept 1 s inside
    the realtime loop, stalling all controllers and the EtherCAT cycle; the port waits 1 s of
    update time with zero effort, then begins again (tested).
  - Controller names without ROS 1's `calibration_controllers/calibrate/` and `.../hold/`
    namespaces (`cal_<joint>`, `<joint>_position_controller`); one parameter file instead of two
    (the script still takes files as arguments).
  - Uninitialized ROS 1 members start at 0 (`countdown_`, the wrist's previous actuator positions).
  - The hold command is published once the controller's subscription has matched (ROS 1 latched
    it); cleanup is explicit in the order of ROS 1's destructors; groups that were never started
    are not stopped. The embedded velocity controllers publish no `~/state`.
- **The wrist roll "off by 90°" (the user's report from ROS 1):** found in the code, first
  ported unchanged on purpose (the user's choice: measure first), fixed on 2026-12-01 (below). The roll's optical flag covers an arc
  of the turn; the calibration wants its rising edge (entering the flag moving positive). An
  error of exactly the flag's angular width happens when the other edge is latched as the
  "rising" one. Two paths in `WristCalibrationController` allow that:
  - (a) `MOVING_ROLL_TO_LOW` → `MOVING_ROLL` has no debounce: starting inside the flag, the roll
    leaves it through the falling edge, and a single cycle of "high" right after (switch noise at
    the edge) is taken as the rising edge, which the firmware has just latched there.
    JointCalibrationController debounces this transition for 200 cycles, the wrist flex for 1000.
  - (b) No direction check: if the roll turns backwards across the falling edge during
    `MOVING_ROLL`, that edge is taken. JointCalibrationController detects this and starts again.
  - What makes (b) likelier: the embedded velocity controllers come from `init(robot, n)`, whose
    first update integrates over the time since the epoch (ROS 1 `last_time_` 0): any non-zero
    first velocity sample puts the i term at its clamp (wrist: ±2 Nm), where it stays (about 10^7 s
    to unwind). Both wrist loops run from the start, so the roll is pushed with up to 2 Nm against
    P = 3 throughout, also while the flex calibrates.
  - The simulation test (`pr2_calibration_controllers/test/test_wrist_calibration.cpp`, IAI left
    wrist, 90° flag) reproduces both: clean starts inside and outside the flag calibrate exactly;
    a one-cycle flicker (a), or a push back across the falling edge (b), each leave the roll off by
    the flag's width, to within 0.1° (one cycle of motion).
  - Ruled out: the l_wrist roll `offset` of 85° (constant, applied the same in calibration and use;
    the simulation includes it), the velocity hack (only JointGroupVelocityController), ROS 1's
    double `actuator_l` check (it skips calibration, it cannot shift it).
  - Not determined from the code: the flag's width. If it is 90°, (a) or (b) explain the reports.
    Measurement: motors halted (run-stop), ROS 2 read-only (`pr2.launch.py commanding_enabled:=false
    start_controllers:=false calibrate:=false`), turn the wrist roll slowly by hand in the positive
    direction through the flag and read the `?_wrist_r_motor` diagnostics: "Calibration reading"
    and "Last calibration rising edge" / "Last calibration falling edge" (encoder counts). Width
    (roll rad) = |rising − falling| × 2π / (encoder pulses per revolution × 60.1714) (the roll moves
    `wrist_r_motor` 60.17 motor rad per rad). Also note whether the reading flickers at the edges.
  - **Measured (2026-12-01)**, motors halted, by hand in the positive direction, flex still (at most
    0.3° of movement). Latched edges, sampled at 1 Hz; shorter flickers can be missed:
    - Left: one clean flag, 178.9° on and 181.1° off (sum 360.0°). The wrong edge would be off by
      about 180°, so (a) and (b) as described do not explain 90° on the left wrist.
    - Right: the same 181.3° off, but the 178.7° that should be on has gaps. Two full turns gave the
      same edges to 0.2°, and the parts of an earlier run that overlap match. In degrees after the
      real rising edge: on 0 to 58.5, off to 80.4, on to 87.1, off to 105.4, on to 110.2, off to
      118.1, on to 131.7, off to 142.7, on to 178.7. A short "on" at 102.7 to 103.6 was seen in one
      of the two turns (the earlier run also latched its falling edge). The gaps depend on the
      position, so the flag (dirt, damage) or the sensor's alignment is likely; not inspected yet.
    - With ROS 1's search (before the fix below), every end of a gap can be taken as the rising edge. A roll search that
      starts 0 to 142.7° after the real edge (40 % of the turn) is then off by 80, 103 or 105, 118 or
      143°. Roll 0 is at about 86°, which gives 103 or 105°. This very likely explains the report:
      it was the right wrist, about but not exactly 90° off, and the left one was never a problem (the
      user and colleagues, 2026-12-01). No wrong calibration was reproduced on the robot.
    - The calibration of 2026-12-01 is right: the real rising edges are at -0.88° (left) and -85.90°
      (right), the robot description has -0.54° (with the 85° offset) and -85.54°.
  - **Fix (2026-12-01, the user's choice), installed on c1, first used on 2026-12-01 (end of this entry):** the
    fix planned before the measurement is not enough: 200 cycles of debounce are about 14° at 1.2
    rad/s, but the gaps are up to 21.9°, and a direction check does not see them. Instead, a rising
    edge only counts after at least 90° of positive roll motion with the flag off. The count starts
    again when the flag is on or the roll moves back by more than 0.01 rad. An edge that comes too
    early sends the search on (`MOVING_ROLL_TO_LOW`). The real off part is 181° on both wrists. The
    search can take up to about 1.25 turns. This is the only deviation from ROS 1's search, which
    still has the problem.
    - Tests: the measured flags (the right one also with the blip, and with one cycle of flicker at
      the first falling edge it crosses), from 72 starts around the turn each; flicker; pushed back
      into the flag, also after more than 90°. The new code passes all 14 tests. ROS 1's search fails
      6 of them: with the measured right flag, 29 of 72 starts are off by 80, 105, 118 or 143°
      (with the blip also 103°). The tests use the left wrist's URDF with the right wrist's flag.
    - Not covered: a flicker in the real off part after 90° of motion would still be taken as the
      edge (none was seen in the measurements), and a flag without 90° of off part would never
      calibrate.
  - The right wrist was checked after the calibration of 2026-12-01 (offsets and by eye, see the end).
    **No calibration with ROS 1 while the flag has gaps:** it can still take a false edge.
- **Consequences:** after a power cycle `pr2.launch.py` moves the robot through ROS 1's
  calibration before starting the controllers (torso up to 0.25 m, arms one joint group at a time,
  grippers, head, laser tilt, casters); with offsets on the boards it skips everything. It needs
  the run-stop released ("Calibration on hold" otherwise), and the IMU (`imu:=true`) when the torso
  is uncalibrated: ROS 1's script waits for `torso_lift_imu/calibrate` without timeout.
  `ros2 run pr2_ros2_bringup calibrate_pr2.py --recalibrate` stops the active controllers,
  recalibrates and starts them again (ROS 1's `pr2_recalibrate.launch`).
- **Tests:** `robot_mechanism_controllers` (Noetic Pid, the epoch first update),
  `pr2_calibration_controllers` (transmission math against `pr2_mechanism_model`; the wrist and
  joint controllers through real ros2_control interfaces against simulated joints, switches and
  latched edges). Against a controller manager with `mock_components/GenericSystem` on the
  generated robot description: all 22 calibration controllers load and configure from the
  installed parameter file; all calibrated → nothing started, `/calibrated` true,
  `wait_for_calibrated.py` exits 0, everything unloaded; `--force_calibration` → IMU calibration
  called, `cal_torso_lift` activated, "Calibration stuck" after 30 s (the mock does not move),
  Ctrl-C deactivates and unloads; the torso hold controller activates at the current position,
  takes 0.25 and unloads. Not tested: anything on the robot (motion, switches, offsets written to
  the boards, timing of the sequence).
- **To test on the running robot (open):**
  1. Relaunch with offsets on the boards (no power cycle): nothing moves, the hardware log reports
     every calibrated transmission with no "Not calibrated" warning, `/calibrated` is true and the
     controllers start. Calibration has to happen once per power cycle, not on every launch.
     **Done on 2026-12-01** with the e-stop pressed: no calibration controller was activated,
     `/calibrated` was true, all 9 controllers became active, all 32 "Calibration Offset" values
     stayed the same, and 22 transmissions used the stored offsets.
  2. After a power cycle (boards without offsets): the full sequence with the run-stop released and
     `imu:=true`, supervised (torso, arms group by group, grippers, head, laser tilt, casters);
     the offsets are written to the boards (diagnostics "Calibration Offset") and step 1 holds
     afterwards.
  3. An interrupted calibration (Ctrl-C mid-sequence): the next launch skips the sequences that are
     complete, but runs **all** groups of a sequence in which any joint is uncalibrated. One missing
     arm joint raises the torso and recalibrates both arms, so keep the arms' space clear.
  4. `calibrate_pr2.py --recalibrate` while the controllers run: they stop, the joints recalibrate,
     and the controllers start again.
  5. ~~The wrist roll flag measurement above~~ (done 2026-12-01). The fix
     (above) is installed. Check the right wrist after 2, **before 3 and 4**: by eye, and the real rising
     edge at about -85.5°.
- **First full calibration on the robot (2026-12-01), with the wrist fix:** supervised, without a power
  cycle. `pr2.launch.py start_controllers:=false teleop:=false calibrate:=false`, then by hand
  `calibrate_pr2.py --force_calibration`. No default controller runs, so nothing uses the new offsets
  before they are checked, and `joint_state_broadcaster` keeps publishing. Without a power cycle the
  encoders keep their reference, so the new offsets can be compared with the old ones (saved from
  `/diagnostics` in `~/pr2_offsets_{before,after}_calibration_2026-12-01.json`). It completed in 105 s,
  without errors, "stuck" or "falling edge" messages; 24 motors are "Calibrated by controller".
  - Change of the zero positions, after removing whole turns of the continuous joints (with the gear
    ratios of the robot description):
    - right wrist roll **+0.063 degrees** (4 whole turns removed) and flex -0.098; left roll -0.034 (4
      whole turns removed) and flex -0.052. A false edge of the right flag would give 80 to 143 degrees. So
      the right roll agrees with the calibration whose real rising edge was measured at -85.90 degrees.
      One run: how often the search met a gap in the flag is not known.
    - arms at most 0.37 degrees (right upper arm roll), head 0.13, laser tilt 0.01, torso 0.008 mm. Casters
      at most 0.14 degrees, except the back-left one: **+1.0 degrees**. Not known whether its old or its
      new offset is off. Grippers (not converted): 0.10 and 0.09 motor rad.
  - Over the 105 s: 20 control loop overruns, against 110 to 220 in about 20 s with the default
    controllers and Giskard running. The cause of the difference was not looked into.
  - The right wrist also looked correct by eye (the user), and the calibration looked fine. At the end
    the arms went limp: the hold controllers stop and no default controllers were running. With the
    normal launch there may be a gap too, until they start (not seen yet).
  - The normal launch afterwards (e-stop pressed) calibrated nothing and kept all 32 offsets; all 9
    controllers became active. At the e-stop release the safety code moved the joints that were past
    their soft limits back, without trouble: right wrist flex 0.082 to -0.084 rad in 0.2 s (up to 2.6
    rad/s, 4.8 Nm), right upper arm roll 0.662 to 0.652, left wrist flex -0.081 to -0.089. They stop 0.002
    to 0.016 rad past the limit. The head went from -0.502 to -0.388 (1.8 rad/s, 12.6 Nm).
  - Not checked: a power cycle, an interrupted calibration, and `--recalibrate`.
- **Hazards found while preparing it (from the code, not tested):**
  - **Releasing the e-stop during a calibration does not resume it.** D26 restarts every active
    controller: the group being calibrated begins again with its offsets at 0, and the hold controllers
    take the current position. If the torso has sunk, it is held there while the arms calibrate. So:
    e-stop, leave it pressed, stop `calibrate_pr2.py` with Ctrl-C, and only then decide.
  - **Ctrl-C with the motors on** takes the support away from the arms. Press the e-stop first.
  - **`--recalibrate`** stops all active controllers, also `joint_state_broadcaster` (no `/joint_states`
    or tf of the joints meanwhile), and starts them again at the end, also after a failure. ROS 1's
    joint states did not come from such a controller. Not changed yet.

## D48: The wrist F/T sensor: ROS 1's ft.launch as a parameter file, wrist_ft_sensor_cleaner ported

- **Status:** accepted (2026-11-28)
- **Context:** ROS 1's `robot.launch` included `/etc/ros/noetic/ft.launch` (written by
  `pr2-ft-config`) and `wrist_ft_sensor_cleaner`'s `ft_cleaner_pr2.launch`.
  - `ft.launch` put the left gripper motor's sensor parameters into the realtime loop's
    namespace: `enable_ft_sensor` true, `enable_pressure_sensor` false, `ft12396_params.yaml`
    (the sensor's 6x6 `calibration_coeff`) and `wg035_revF_params.yaml` (amplifier `offsets`
    0, `gains` 50.34, `frame_id`). The right gripper keeps the defaults (pressure sensor, no F/T).
  - The WG06 code then publishes `/ft/l_gripper_motor` (WrenchStamped, `l_force_torque_link`)
    and `/raw_ft/l_gripper_motor`. `ethercat_hardware`'s ROS 2 port already has this code; only
    the parameters were missing (D4).
  - `wrist_ft_sensor_cleaner` (code-iai/robot_wrist_ft_tools `d86d647`, the version in
    `pr2_fixes`) runs `tf_gravity_publisher.py` (gravity `[0, 0, 9.8]` in `base_link` rotated into
    `l_force_torque_link`, on `/acceleration` at the rate of `/joint_states`) and `ft_cleaner.py`
    (subtracts the offset and the gripper's weight estimated in `params.yaml`). It publishes
    `/ft/l_gripper_motor_clean` and `_zeroed`, each also as `_avg` (10 samples), `_derivative`
    and `_derivative_avg`, `/ft_cleaner/status`, and offers the services
    `/ft_cleaner/recalibration_start`, `recalibration_stop` and `update_offset`.
- **Decision:**
  - The hardware parameters: `pr2_ros2_control/config/ft.yaml`, generated from the robot's
    `ft.launch` by `pr2_ros2_control/tools/convert_ft_config.py --root /run/host` (rerun it when
    `pr2-ft-config` changes the sensor). It sets `l_gripper_motor.enable_ft_sensor`,
    `.enable_pressure_sensor` and `.ft_params.{calibration_coeff,offsets,gains}` of the
    `pr2_ethercat` node, `calibration_coeff` row-major as 36 doubles (D4). `frame_id` is left
    out, because the driver never read it (in ROS 1 neither). `pr2_control.launch.py` passes the
    file to `pr2_control_node` next to `controllers.yaml`; ros2_control's hardware node takes the
    process's parameter files.
  - `wrist_ft_sensor_cleaner` ported to rclpy on a `ros-jazzy-main` branch of
    `code-iai/robot_wrist_ft_tools`, added to `pr2_ros2.repos`. No fork in pr2-config-iai:
    code-iai is IAI's own, as for `iai_pr2` (D2). Topics, services, parameters and the
    estimation are unchanged. `pr2.launch.py` includes its `ft_cleaner_pr2.launch.py`
    (`ft_cleaner:=false` leaves it out). The port changes only what rclpy needs:
    - a callback that raised in ROS 1 returns instead: rospy logged the exception and went on, an
      rclpy node would end. These are the TF lookup failing (as at startup) and a joint state
      before the first F/T message while recalibrating;
    - the TF listener spins in its own thread, so the 1 s lookup in the callback can wait, as
      rospy's thread per subscriber did;
    - `gravity_vector` is a parameter of three doubles (ROS 1 `eval()`ed a string);
    - `np.mat` is replaced by arrays (numpy 2 in the CRAM venv has no `np.mat`);
    - `acceleration_topic` is passed on. ROS 1 read it and ignored it, which left the default
      `/acceleration`, the same topic the PR2 launch file set.
  - Not ported: `kdl_gravity_publisher.py` (PyKDL, unused on the PR2: `use_kdl` false) and the
    ur5 and boxy launch files (other robots).
- **Found while porting, kept as in ROS 1:** since `4404dd6` (the Python 3 refactor that the robot
  runs), `_zeroed` also subtracts m·c, the mass times the centre of mass, from the force, because
  `create_wrench()` subtracts its offset argument. With the robot's `params.yaml` this is about
  0.09 N in z (and 2 to 3 mN in x and y). The version before `4404dd6` did not do this. A unit test
  records the behaviour (`test_parameter_estimator.py`).
- **Verified offline:**
  - `config/ft.yaml` through `getParam` and `FTParamsInternal::getRosParams` in a node named
    as the hardware node (`test_ft_config`), with the values of `ft12396_params.yaml`.
  - The estimator recovers a known offset, mass and centre of mass.
  - Both nodes with a 1 kHz fake sensor and 100 Hz joint states: 1 kHz on `_zeroed` and the
    averages and derivatives, at about 80 % of one core for `ft_cleaner`. `/acceleration` came
    out as expected for a sensor upside down. `update_offset`, `recalibration_start` and
    `recalibration_stop` work.
- **Consequences:**
  - `ft_cleaner` saves a recalibration to `path_to_saved_params`. By default that is the
    installed copy of the package's `config/params.yaml` (ROS 1: the file in the source
    package). The next build of the package overwrites a recalibration saved there, so the
    result has to be copied into the source, or the launch file has to be given another path.
  - Needs scikit-learn and scipy; both are in the CRAM venv that the container shells activate.
    Without the venv: `python3-sklearn`.
  - Not yet run on the robot. To test:
    1. The hardware log shows the F/T parameters (`ft_params_.print()`) and no "not available"
       warning for `l_gripper_motor`. `/ft/l_gripper_motor` runs at 1 kHz, and its values at rest
       are close to ROS 1's for the same pose.
    2. `/acceleration` points up in `l_force_torque_link` as the arm is turned. `_zeroed` stays
       near 0 when the gripper is moved slowly in free space.
    3. The l_gripper_motor diagnostics show no F/T errors.
- **Refs:** robot_wrist_ft_tools `ros-jazzy-main`, pr2_ethercat_drivers (pr2_ros2_control).

## D49: The F/T cleaner: the zeroed force fixed, its params.yaml in the source checkout

- **Status:** accepted (2026-11-28). Changes two points of D48.
- **Decision (the user's):**
  - **The zeroed force is fixed.** Since `4404dd6`, ROS 1's `create_wrench()` subtracted m·c from
    the force as well as using it as the lever arm for the torque (D48). With the robot's
    `params.yaml` (m = 1.067 kg, c = [1.5, 2.6, −85.6] mm) that is m·c = [0.0016, 0.0027,
    −0.0913] kg·m, which is not a hard-coded value. A 3-value argument is now only the lever
    arm, so the zeroed force is the clean force minus m·a, as before `4404dd6`. The unit test
    expects exactly zero. When comparing with ROS 1, `_zeroed` differs by −m·c in
    `l_force_torque_link` (about 0.09 N in z); `_clean` and the torques are the same.
  - **`params.yaml` lives in the source checkout.** `pr2.launch.py` passes `ft_cleaner` the
    `config/params.yaml` in `src/robot_wrist_ft_tools/wrist_ft_sensor_cleaner/`. It finds the
    checkout from where the package is installed (`<ws>/install/wrist_ft_sensor_cleaner` ->
    `<ws>/src/...`). A recalibration (`/ft_cleaner/recalibration_stop`, `update_offset`) is
    written there, shows in `git status` and is committed, as in ROS 1, where the file was in the
    package and recalibrations were committed (`b35ca4d`). A rebuild does not touch it. If there
    is no checkout, the installed copy is used, as before.
- **Refs:** robot_wrist_ft_tools, pr2_ros2 (`pr2.launch.py`).

## D50: The F/T cleaner as a C++ ros2_control controller, in the realtime loop

- **Status:** accepted (2026-11-28). Replaces the Python `wrist_ft_sensor_cleaner` of D48 and the
  launch side of D49.
- **Context:** the robot test of D48 at standstill showed the port working. `_zeroed` read about
  [1.2, 0.4, 1.0] N at rest, because the offset in `params.yaml` has drifted since its last
  calibration; the workflow is a tare (`update_offset`) before use, as Boxy's CRAM code does. A
  review of the ROS 1 node found, besides the m·c bias of D49:
  - gravity came from TF at 100 Hz through a second node, so while the arm moved, the
    compensation lagged the 1 kHz F/T by up to 10 ms plus the TF delay;
  - "in motion" was the norm of all 45 joint velocities, so casters, head or the other arm could
    block or trigger a measurement;
  - a measurement, and the tare, was one 1 kHz sample;
  - neither score showed whether the fit was determined. `score1` (cosine distance of
    quaternions) counts q and −q, the same orientation, as far apart. `score2` is R² on the
    fitted data, close to 1 almost always. With two orientations m·c is underdetermined (the cross
    product has rank 2), and sklearn quietly returned a minimum-norm solution;
  - the eight 1 kHz average and derivative topics cost about 75 % of a core. Nothing in
    `~/workspace` subscribes to them.
- **Decision (the user's, on the proposal):**
  - `Pr2EthercatSystem` exports each `<sensor>` with `<param name="ft_sensor">` as six state
    interfaces `force.x` .. `torque.z`: the newest sample of the cycle of ethercat_hardware's
    force/torque sensor, as on `/ft/l_gripper_motor`. `pr2_ros2_control.xacro` declares
    `l_wrist_ft` (`l_gripper_motor`). Without `config/ft.yaml` the interfaces stay NaN, with a
    warning.
  - A new controller `pr2_ros2_control/FtCleaner`, spawned as `l_wrist_ft` (the sensor's name) by `pr2.launch.py`
    with the other controllers, after the calibration (the joint positions must be calibrated).
    It claims no command interfaces. Every cycle it:
    - takes the sensor's wrench and the positions of the chain `base_link` ->
      `l_force_torque_link` (torso and the seven left arm joints);
    - computes the gravity direction in the sensor frame with KDL from the robot description, in
      the same cycle;
    - publishes `/l_wrist_ft/wrench` (raw − offset − the load's weight: the external wrench, ROS 1's
      `/ft/l_gripper_motor_zeroed`) and `/l_wrist_ft/wrench_unbiased` (raw − offset, ROS 1's
      `_clean`) through realtime publishers, with ROS 1's
      model, convention (`gravity_vector` [0, 0, 9.8] in `base_link`) and file format.
  - Services (Trigger) as ROS 1's, renamed: `/l_wrist_ft/tare` (`/ft_cleaner/update_offset`),
    `calibration_start` and `calibration_stop` (`recalibration_start`, `_stop`), with these changes:
    - motion is the norm of the chain's joint velocities (> 0.2 rad/s, ROS 1's threshold);
    - the tare averages `offset_samples` (100, 0.1 s) once the chain is still;
    - a recalibration measurement averages `measurement_samples` (500) after
      `time_till_record` (1 s) of stillness, one per still period, as ROS 1;
    - the estimate (the ten-parameter least squares, Eigen SVD) is used only when it is
      determined: rank 10 and condition ≤ `max_condition` (100). Each measurement logs the rank,
      the condition and the residual in N and Nm instead of `score1` and `score2`;
    - `calibration_stop` saves only a determined estimate. Otherwise it fails and restores the
      previous parameters.
  - The parameter file is `pr2_ros2_control/config/l_wrist_ft_params.yaml`, a copy of ROS 1's
    `params.yaml`. `pr2.launch.py` passes the one in the source checkout (D49's reasoning: a tare
    or recalibration lands in git, and a rebuild does not overwrite it), through a second
    `--param-file` for the spawner. Without the checkout, the installed copy.
  - New names, the user's choice: named after the sensor (`l_wrist_ft`, as in the URDF) instead
    of its EtherCAT board, with the controller's namespace holding topics and services; `~/wrench`
    for the result most users want, as ros2_control's `force_torque_sensor_broadcaster`. No PR2
    code in `~/workspace` used the ROS 1 names (only Boxy's CRAM code, with Boxy's own topics).
    The raw topic stays `/ft/l_gripper_motor` (the driver's, as in ROS 1).
  - Dropped: `_clean_avg`, `_zeroed_avg`, all `_derivative` topics and `/ft_cleaner/status`. The
    Python cleaner and `/acceleration` are no longer started. `robot_wrist_ft_tools` is removed
    from `pr2_ros2.repos`; its `ros-jazzy-main` branch stays.
- **Verified offline:**
  - `test_ft_cleaner`: the estimate; that two orientations, or nearly the same ones, are refused;
    the exact zeroing; the tare; the file (ROS 1's format, saved exactly); the chain of the PR2
    description.
  - `test_ft_cleaner_controller`: with fake interfaces, the tare removes a drifted offset of
    1.3 N and saves it. Four poses recover a load exactly. An undetermined recalibration leaves the
    file unchanged.
  - On the running robot, read-only: the KDL gravity for the robot's current joint positions
    equals the Python node's TF-based `/acceleration` to 1e-6.
- **On the robot, at standstill** (with the earlier names `ft_cleaner`, `/ft/l_gripper_motor_clean`
  and `_zeroed`): the sensor interfaces and the controller came up, the parameter file was read
  from the source checkout, all three topics ran at 1000 Hz with the same 0.02 N noise as the raw
  topic, and the zeroed wrench at rest was [1.19, 0.39, 0.78] N, the raw reading having drifted by
  0.16 N in z since the D48 run. Not yet run: the tare, the calibration, the new names.
- **To test on the robot** (after a rebuild and restart):
  1. The hardware log shows "Sensor 'l_wrist_ft': force/torque sensor l_gripper_motor", and the
     `l_wrist_ft` spawner succeeds. `/l_wrist_ft/wrench` and `wrench_unbiased` run at 1 kHz.
  2. At rest, `wrench` reads about [1.2, 0.4, 0.8] N as before. After
     `ros2 service call /l_wrist_ft/tare std_srvs/srv/Trigger` it reads about 0, and
     `config/l_wrist_ft_params.yaml` shows the new offset in `git diff`.
  3. Once the arm may move: `wrench` stays near 0 in other poses, and a calibration in at least
     three clearly different orientations.
- **Refs:** pr2_ethercat_drivers (pr2_ros2_control), pr2_ros2 (`pr2.launch.py`).

## D51: The wrist F/T sensor's hardware name is l_wrist_ft_sensor

- **Status:** accepted (2026-11-28). Amends D50.
- **Context:** with D50's names, the robot's controller manager loaded and configured the
  `l_wrist_ft` controller but refused to activate it: "No state/reference interface from
  controller : 'l_wrist_ft/force.x' exist, since the following controller with name 'l_wrist_ft'
  is not chainable." The controller manager takes interfaces named `<controller>/...` for those a
  chainable controller of that name exports. The sensor in `pr2_ros2_control.xacro` and the
  controller both had the name `l_wrist_ft`. The unit tests bypass the controller manager and did
  not catch it.
- **Decision:** the `<sensor>` is `l_wrist_ft_sensor` (interfaces `l_wrist_ft_sensor/force.x` ..),
  the default and configured `sensor_name` of FtCleaner. The controller, its topics and services
  keep D50's names. FtCleaner fails to configure, with an error, if `sensor_name` equals its own
  name (test `SensorNameMustDifferFromTheControllerName`).
- **To test on the robot:** D50's checklist; the hardware log now shows "Sensor
  'l_wrist_ft_sensor': force/torque sensor l_gripper_motor".
- **Refs:** pr2_ethercat_drivers (pr2_ros2_control).

## D52: The tare is not saved

- **Status:** accepted (2026-11-28). Amends D50.
- **Context:** D50 followed ROS 1, where `update_offset` wrote the offset to the parameter file.
  On the robot, the tare after the restart for D51 moved the force offset by
  [1.17, 0.38, 0.77] N. Those are the months of drift since the file's offset was measured. A
  saved tare is only a start value until the next tare, and every use of the sensor tares first
  anyway, as Boxy's CRAM code does. Saving it rewrites a file in git on every tare.
- **Decision (the user's):** `/l_wrist_ft/tare` sets the offset in memory only. The file holds
  what persists: mass and centre of mass, plus the calibration's offset as a start value. Only
  `calibration_stop` writes it, after a determined fit. A calibration that is not determined
  restores the parameters from before it started, including a tare made since the start. The
  tared file from the robot run was reverted to ROS 1's values. Not added: a tare when the
  controller activates. Right after power on the offset is least stable, so the rule stays: tare
  right before a task that uses the sensor.
- **Verified:** `test_ft_cleaner_controller` (`TareMakesZeroedZeroAndIsNotSaved`): the tare zeroes
  the wrench and leaves the file unchanged; an undetermined calibration afterwards keeps the
  tared offset.
- **Refs:** pr2_ethercat_drivers (pr2_ros2_control), pr2_ros2 (`pr2.launch.py`).

## D53: No command mux on /base_controller/command

- **Status:** accepted (2026-11-28). Closes the mux open item of D32.
- **Context:** IAI's `pr2_teleop_joy_ds4.launch` ran a `topic_tools` mux, `cmd_vel_mux`, with
  output `base_controller/command` and inputs `/navigation/cmd_vel` and `/teleop/cmd_vel`.
  `teleop_pr2` (`use_mux: true`) switched it to `/teleop/cmd_vel` when the deadman went down and
  back to the previous input on release. The ROS 2 teleop (D32) publishes straight on
  `/base_controller/command`.
- **Decision (the user's):** not ported. Teleop keeps publishing on `/base_controller/command`
  directly. Nothing else commands the base on ROS 2. If a navigation stack or another base command
  source is added later, the arbitration between it and teleop is decided then.
- **Refs:** pr2_ros2 (`teleop.launch.py`, `pr2_teleop_base.py`).

## D54: No tf2_buffer_server

- **Status:** accepted (2026-11-28).
- **Context:** ROS 1's `pr2.launch` started `tf2_ros/buffer_server` (`tf2_buffer_server`,
  `buffer_size` 120 s), which answers tf lookups over an action for clients without their own
  buffer (`tf2_ros::BufferClient`). No package in the ROS 2 workspace uses a `BufferClient`.
- **Decision (the user's):** not ported. Consumers keep their own tf buffer (`tf2_ros::Buffer`
  with a `TransformListener`). If a consumer needs the action-based tf later, `tf2_ros` has a
  `buffer_server` for ROS 2 with the same `buffer_size` parameter.
- **Refs:** pr2_ros2 (`pr2.launch.py`).

## D55: The Prosilica camera ported, off by default

- **Status:** accepted (2026-11-28).
- **Context:** ROS 1's `pr2.launch` could start the Prosilica (GC2450C at 10.68.0.20) on c1, off at
  IAI. It is connected. The PvAPI SDK is closed source.
- **Decision:** `prosilica_gige_sdk` (release tag 1.26.3-2) and `prosilica_camera` (upstream
  noetic-devel) are ported. The nodelet is a component with the executable `prosilica_node`;
  dynamic_reconfigure became node parameters. polled_camera does not exist in Jazzy, so
  `GetPolledImage.srv` is copied and the node serves `request_image` itself. `prosilica.launch.py`
  has ROS 1's settings; `pr2.launch.py prosilica:=true` starts it.
- **The stream's host address:** at first the camera opened but sent no images. The SDK had set its
  `HostIPAddress` to 172.17.0.1 (c1's `docker0`) instead of 10.68.0.1. It depended on the time
  between `PvInitialize` and opening the camera: the node failed 2 of 2 times without a delay, and
  worked 2 of 2 times each with 1 s and 3 s. The race in the SDK is inferred from that. The node
  now waits 2 s, and after each open compares the interface of `HostIPAddress` with the kernel's
  route to the camera. On a mismatch it closes the camera and tries again, with a warning that
  names both interfaces (an alias label such as `eth0:0` counts as `eth0`).
- **Differences from ROS 1:** the node and `request_image` are in `/prosilica` (root namespace in
  ROS 1). Invalid settings are rejected and the previous ones restored. Services and parameter
  changes check that a camera is open. Strings from the SDK no longer carry the rest of their
  buffer (NULs). A respawned node starts with its launch values.
- **Verified on the camera:** five fresh starts streamed 2448x2050 at about 2 Hz, software trigger
  mode at 1 Hz; `prosilica.launch.py` at 2 Hz, with matching image and camera_info stamps. With a
  faked wrong address the node rejected the first open and streamed after the next one. A real
  mismatch has not been seen since the delay. `pr2.launch.py prosilica:=true` streamed at
  2.03 Hz on the robot (2026-11-28, motors halted). The camera has no stored calibration, so the
  warnings about its intrinsics are expected. Not called: `set_camera_info` (writes to the
  camera).
- **Refs:** prosilica_gige_sdk, prosilica_driver, pr2_ros2 (`prosilica.launch.py`).

## D56: The WGE100 camera driver ported

- **Status:** accepted (2026-11-28).
- **Context:** the forearm and stereo cameras are WGE100s on 10.69.0.x. ROS 1's URLs said
  `lan1`. c2's `eth1` now has its address (10.69.0.12), but see below.
- **Decision:** `wge100_camera` (upstream noetic-devel) is ported; the firmware package keeps
  `AMENT_IGNORE`, and the metapackage `wge100_driver` no longer depends on it. The parameters `camera` and `camera_alternate` replace the namespace remaps.
  `wge100_multi_configurator` is rewritten for rclpy: it sets the common parameters on the nodes in
  `camera_nodes`, and again after one restarts, which it sees from a new `/parameter_events`
  publisher (services do not show a fast respawn).
- **Differences from ROS 1:** out-of-range parameters are rejected instead of clamped.
  `set_camera_info` refuses bad data before writing to flash. `triggerCallback` really locks. The
  self tests and `setTestMode` are dropped, and so are the cycle tests.
- **Verified offline:** with the driver's simulator, 320x240 at 30.2 Hz with matching stamps, and
  `test_with_sim.launch.py`.
- **On the robot (2026-11-28): no WGE100 was found.** `discover eth1` on c2 found none in three
  runs, and the forearm nodes reported that no camera matched their URL. The same tool in the same
  container found the simulator on `lo`. c2's `eth1` is on the same network as its `eth0`: both see
  the same IPv6 router and prefix, and about the same multicast traffic. c1 has no 10.69.0.x
  address any more. The udev rules that named `lan1` are for other network cards. It is open
  whether the cameras are without power, not connected, or cabled elsewhere. **No image came from a
  real WGE100.**
- **Refs:** wge100_driver.

## D57: The camera triggers and the projector

- **Status:** accepted (2026-11-28).
- **Context:** in ROS 1, `ethercat_trigger_controllers` switched the digital outputs of motor boards
  and the projector board through `pr2_hardware_interface`.
- **Decision:** the three controllers are ported to ros2_control. `pr2_ros2_control` has `<gpio>`
  command interfaces for the five digital outputs and the projector; the xacro lists them.
  - The hardware writes an output only while a controller claims it and commanding is enabled. It
    refuses the claim if commanding is off or the board is not on the chain. A missing board is
    only a warning at configure.
  - A released digital output keeps its value, as in ROS 1. A released projector is switched off,
    unless another controller claims it in the same switch.
  - `config/camera_trigger_controllers.yaml` has ROS 1's values. The controllers' absolute trigger
    times carry over: `update()` gets ROS time, measured to match the wall clock to the
    millisecond.
  - The `<gpio>` names end in `_output` where the controller would have the same name (see D51).
- **Differences from ROS 1 (MultiTriggerController):** the parameters `times`, `values` and `topics`
  are arrays, and relative topics are `~/topic`. The period check tests the period. Empty
  waveforms and values above 255 (truncated in ROS 1) are rejected. Starting the next period no
  longer uses the old one's time, which could add an edge. A bad initial waveform fails the
  configuration. The waveform survives a controller restart.
- **Motor releases:** the restart of the active controllers (D26) includes the trigger and projector
  controllers when they run.
- **Verified offline:** unit tests of the controllers and of the output functions, and all six
  controllers with their real parameter file on a controller manager with mock hardware: active,
  the synchronizer's waveforms arrived, and head_camera_trigger's stamps were 34.0 ms apart
  (33.95 to 34.04). The mock does not cover claiming, releasing and missing boards in
  `Pr2EthercatSystem`.
- **On the robot (2026-11-28, motors halted, cameras off):** the changed hardware component starts,
  all controllers are active, the outputs are available and unclaimed, and the log has the same
  warnings as before and no errors.
  - With `forearm_cameras:=true` and no joint controllers, both forearm triggers claimed their
    outputs and were active. `set_waveform` with a constant 1 changed the `r_wrist_l_motor` board's
    "Digital out" from 254 to 255, and 0 changed it back. The left board stayed at 254. So the
    trigger is bit 0.
  - **Not tested:** the left trigger's switching, the outputs on the projector board, the projector,
    releasing an output, and a motor release.
- **Loop overruns (same day, motors halted):** 120 to 145 a minute with all controllers (D34: about
  12), with the controller manager at about 42 us (D34: the controllers added about 38 us). With
  only `joint_state_broadcaster` and the two forearm triggers it was 5 a minute, with the controller
  manager at 10 us. The last overruns of each second, sampled over a minute, were all just over
  1 ms: 931 to 975 us in `read()` (the EtherCAT round trip and the state updates) and 35 to 77 us
  in the controller manager. D57's extra work per cycle with unclaimed outputs takes about 0.04 us
  in a benchmark outside the control loop, so it is unlikely to be the cause. The
  cause is unknown. `Recent Control Loop Overruns` counts since the last publish, about 1 s, not 30 s.
- **Compared with the build before D57 (2026-12-01):** `pr2.launch.py calibrate:=false`, all
  controllers, motors halted, 5 minutes each from about 2 minutes after the start, one run each.
  pr2_ros2_control from before D57 (`6817b5d`): 191.7 a minute (per minute 237, 202, 166, 177, 174).
  With D57: 146.2 (the first four minutes 125, 175, 148, 141). The EtherCAT round trip was 679 us on
  average in both, the controller manager 43 and 40 us. So D57 does not explain the overruns. The
  rate varies between runs (174.5 over 89 s earlier that day with D57) and is still far above D34's
  12. The longest EtherCAT round trip was 5.6 to 5.7 ms in both runs (as in D28 and D34).
- **Motor release (2026-12-01):** the controllers restarted before the motors were released (D26),
  and only the head tilt moved (1.456 to 1.318 rad, up to 1.8 rad/s, as in D31). All 33 boards were
  OK and the offsets unchanged. Then the head, both grippers (0.088 m to closed and back to 0.08 m)
  and briefly the base were moved by joystick, without errors in the log. 146 overruns a minute over
  3.3 minutes of that, the longest EtherCAT round trip still 5.8 ms. Then the torso (D61). The arms
  were not moved.
- **Refs:** pr2_controllers (ethercat_trigger_controllers), pr2_ethercat_drivers (pr2_ros2_control).

## D58: The camera synchronizer, and the forearm and stereo launch files

- **Status:** accepted (2026-11-28).
- **Decision:**
  - `pr2_camera_synchronizer` is ported with ROS 1's timing. The read-only parameter `forearm`
    replaces the `_no_forearm` script. The `projector_*.launch` files are dropped: use
    `ros2 param set /camera_synchronizer_node projector_mode 1|2|3`.
  - The cameras and their image processing run on c2 (`forearm_cameras.launch.py` and
    `stereo_cameras.launch.py`, interface `eth1` by default). The triggers and the synchronizer run
    on c1, next to the EtherCAT chain. `pr2.launch.py forearm_cameras:=true` and
    `stereo_cameras:=true` start both sides, and need `commanding_enabled`. Both are off by
    default. The trigger spawners are not part of "PR2 is ready".
  - Each stereo pair has its own container: `stereo_image_proc.launch.py` would name all three the
    same. `stereo_image_proc` comes from apt, as the rest of `image_pipeline` (D37).
  - No Cameras group in `pr2_analyzers.yaml`. In Jazzy an analyzer without items is stale, even
    without `expected` and `num_items`, so the group was stale with the cameras off and turned to
    error with some of them on. The cameras' diagnostics are under Other.
- **Difference from ROS 1:** every 10 s the synchronizer sends the camera settings again, along
  with all waveforms (ROS 1: the waveforms except `prosilica_inhibit`). A setting it controls that
  is changed by hand on a camera node is overwritten.
- **Verified offline:** the timing tests, and the node test, which waits for pending requests before
  it checks the 10 s refresh (it restarts nothing). With synthetic images, all three stereo pairs
  gave the expected disparity (20.03 px for 20) and full-size point clouds, with
  `stereo_image_proc` from a scratch build because it is not installed. The conditions and c2
  arguments of `pr2.launch.py` were evaluated, not launched. Without cameras, the drivers report
  that no camera matched the URL. The forearm launch file was only started that way.
- **Refs:** pr2_robot (pr2_camera_synchronizer), pr2_ros2.

## D59: The Kinect 2 driver ported, not started by pr2.launch.py

- **Status:** superseded by D66 (2026-12-02): the Kinect 2 is dropped.
- **Context:** ROS 1 ran `kinect2_bridge` on the computer `pr2-head`, and the include in `pr2.launch`
  was commented out. `pr2-head` does not answer, and neither c1 nor c2 has a Kinect 2 on USB.
- **Decision:** `kinect2_registration` and `kinect2_bridge` are ported (code-iai, 0e2c5f6).
  `libfreenect2` (fd64c5d) is built in the workspace with an added `package.xml`. The viewer, the
  calibration tool and the metapackage have `AMENT_IGNORE`. The bridge is a component and runs as a
  process, so that it can respawn. `kinect2.launch.py` has ROS 1's settings and is started by hand
  on the computer with the sensor. There is no argument in `pr2.launch.py`, as no computer has one.
  pr2_ros2_bringup does not depend on `kinect2_bridge`, so it builds without it.
- **Build dependency:** libfreenect2 needs `libturbojpeg0-dev`. **Without it a full `colcon build`
  fails at libfreenect2** (or use `--packages-skip libfreenect2 kinect2_registration
  kinect2_bridge`). OpenCL, CUDA and OpenGL are used if they are found. They were not found on c1,
  so depth and registration run on the CPU there.
- **Differences from ROS 1:** `publish_tf` sends the transforms once on `/tf_static` (100 Hz on
  `/tf` in ROS 1). After a failure in a frame or when starting the device the node exits and
  respawns; ROS 1 stopped and stayed idle. A bad color frame unlocks the right mutex. The
  calibrations are in the package's share directory; pass `calib_path` for others.
- **Verified:** it builds in the full workspace build on c1, with `libturbojpeg0-dev` installed.
  Without a sensor (the installed build) the bridge reports that there is
  none, exits and respawns, and the three point cloud components load. **No images were processed
  or published: it needs a test with a sensor.**
- **Refs:** libfreenect2, iai_kinect2, pr2_ros2 (`kinect2.launch.py`).

## D60: Only the reading part of motorconf ported, as motorconf_read

- **Status:** superseded by D63 (2026-12-01): the dump fails on the robot.
- **Context:** ROS 1's `motorconf` writes the actuator info (EEPROM page 4095) and the heating model
  config (page 4093) to the motor control boards. A mistake there is permanent and also affects
  ROS 1: a wrong `encoder_reduction` sign, for example, reverses the effort. According to a comment
  in `motor_heating_model.h`, page 4094 between them holds the board's own config, which `motorconf`
  cannot restore. `actuators.conf` may also differ from what is on the boards. There was no backup.
- **Decision:** a new program, `motorconf_read`, with no code that writes to an EEPROM:
  - `--dump DIR` saves pages 4093 to 4095 of every WG005, WG006 and WG021, with a manifest with
    checksums, into a new directory. It never overwrites a dump.
  - `--compare DIR` compares a dump with `actuators.conf` field by field, without hardware. It also
    reports invalid CRCs and duplicate names. Page 4094 is only saved.
- **On the bus:** it takes the interface lock (D5) first, because eml's scan resets the
  communication setup of all devices, as at every driver start. The boards only go to SAFEOP, which
  is enough for the mailbox: never OP, and no process data. A page read writes the read request and
  zeros to the board's volatile SPI buffer, as at every driver start. The boards' `initialize()` is
  not called. At the end they go to PREOP.
- **Checks:** every page is read in two passes, because the mailbox can return old data. Pages that
  differ between the passes, pages of only zeros, unknown devices and boards that cannot be read
  make the dump incomplete (exit code 1). The test `motorconf_read_no_write` checks that the
  program does not call the functions that write to a board or send process data. It only checks
  the program's own calls, not those inside the libraries.
- **Found in ROS 1's motorconf (not fixed, `motorconf.cpp` is not built):** `-p` writes the heating
  config without its CRC and enforce flag (`config.heating_config_` instead of `heating_config`).
  The driver then only warns and runs that motor without the heating model. From the code, `-U`
  afterwards writes it correctly. `--compare` reports such boards. motorconf also takes no
  interface lock, does not read back what it wrote, and returns 0 after errors.
- **If writing is ported:** off by default, one selected board at a time, only pages 4093 and 4095,
  with the lock, a dump first, a confirmation and a read-back. Test it on a spare or replacement
  board first.
- **Verified offline:** the parser, the comparison (all 46 actuators, and a board as `-p` leaves it)
  and saving and loading dumps, including damaged ones, with made-up boards. `--dump` refuses to run
  when the lock is held (tested with an interface that does not exist). **Not run on the robot: no
  EEPROM has been read with it yet.**
- **Refs:** pr2_ethercat_drivers (ethercat_hardware: `motorconf_read`).

## D61: Joystick head and torso as velocity references

- **Status:** accepted (2026-11-28). On the robot the head and the torso work (2026-12-01; the
  user checked the rest and found it good, 2026-12-02). Closes the head control open item of D32.
- **Context:** IAI's `pr2_teleop_joy_ds4.launch` also moved the head and the torso with `teleop_pr2`.
  Both were sent as short trajectories (a position ahead of the current one, plus its velocity) to
  `head_traj_controller` and `torso_controller`, which are not ported (D39). The joints are now
  under velocity control (D31, D40).
- **Decision:** `pr2_teleop_base.py` also sends velocity references (`control_msgs/MultiDOFCommand`,
  20 Hz) to `/head_velocity_controller/reference` and `/torso_velocity_controller/reference`. It is
  one node, as in ROS 1, because the head button also stops the base and all parts share the deadman,
  the repeated stamp check and the joystick timeout (D32).
  - **As ROS 1:** IAI's buttons, axes, signs and speeds.
    - Head: L1 and L2, with pan on axis 3 (0.3 rad/s) and tilt on axis 4 (-0.3 rad/s). The base is
      held at 0.
    - Torso: L1 and button 2 (up) or 1 (down), at 0.01 m/s, also while driving or moving the head.
      Both buttons together mean 0. The run button changes neither.
  - **When it sends:** only while L2 (head) or a torso button is held with L1, then one zero, then
    nothing. ROS 1 sent the torso a command the whole time L1 was held. Here that would set another
    sender's torso references to 0 while driving, and it is not needed to hold the torso: without
    references the controllers hold at zero velocity. If the node dies, `command_timeout` (0.2 s)
    stops the joints (D40).
  - **Position limits:** ROS 1 limited the commanded positions. Here the velocity towards a limit is
    at most `limit_gain` (2 1/s) times the distance to it. At 0.3 rad/s the head slows down over the
    last 0.15 rad, and the torso over its last 5 mm. At or beyond a limit the velocity towards it is
    0, the joint is not pushed back, and moving away is always allowed (after a release the head
    tilt is at about 1.31 rad, D34).
  - **Limit values:** pan ±2.7 rad and the torso's upper limit of 0.3 m are ROS 1's. Two are not,
    because ROS 1's are beyond the URDF's soft limits: tilt is -0.34 to 1.27 rad (ROS 1 -0.4 to 1.4,
    soft limits -0.371 to 1.296, range tested in D31), and the torso's lower limit is 0.013 m (ROS 1 0,
    soft limit 0.0115). At a soft limit the safety code limits the effort, which the velocity
    controller does not know: its integral would wind up to the clamp and stay there.
  - **Positions** come from `/joint_states`. A joint whose position is missing, NaN or older than
    0.2 s gets 0, with a warning. The hardware gives uncalibrated joints no effort, so wrong
    positions cannot move them.
- **Tested offline:** `teleop.launch.py` on a ROS domain of its own without a joystick, against a
  simulated robot (it integrates the references with the 0.2 s timeout and publishes
  `/joint_states` at 100 Hz). Covered, all as intended:
  - the button combinations above (but not the run button with the head or torso), the base's walk
    and run speeds and the gripper open button;
  - the single zero on release of L1, L2 and the torso button;
  - all six limits, approached in closed loop: at most 0.03 mrad (head) short of the limit and never
    past it; and a tilt beyond its limit;
  - `/joint_states` stopping and coming back, a NaN position, a silent joystick (zero after about
    0.5 s) and repeated stamps.

  The simulation has no friction, gravity or controller dynamics. Those need the robot test
  (open_items.md).
- **Known limits:** nothing decides between the joystick and another sender of head or torso
  references, such as Giskard. While both send, the controller uses whichever reference came last,
  so stop the other one before moving these joints with the joystick (as D53 for the base). There
  is no acceleration limit: a button press or release is a velocity step, at most 0.01 m/s for the
  torso (as tested in D31) and 0.3 rad/s for the head (D31 tested steps of 0.2 rad/s).
- **Refs:** pr2_ros2 (`pr2_teleop_base.py`, `teleop.launch.py`).

## D62: sound_play from upstream's ros2 branch, with ROS 1's main loop

- **Status:** accepted (2026-11-28), tested on c2's speaker at volume 0 (2026-11-29), heard on the
  robot from `pr2.launch.py` (2026-12-02).
- **Context:** ROS 1's `pr2-c2.launch` ran Noetic's `sound_play` 0.3.18 (`soundplay_node.py`, node
  `sound_play`, no parameters) on c2, where the speaker is (Logitech USB). Nothing in our
  workspaces uses it. Jazzy has the apt package `ros-jazzy-sound-play` 0.4.1, with the same topic
  (`/robotsound`), action (`/sound_play`) and sound code. The messages are now in
  `sound_play_msgs`. Its main loop, ported to a 10 Hz timer, has three bugs:
  - **Deadlock:** the timer holds a non-reentrant mutex and takes it again in `cleanup()` when a
    sound is cached, typically after an action goal. Fixed upstream on 2026-11-15 (#290; #291 fixes
    goal preemption), not released yet.
  - **Sounds cannot be stopped:** the timer empties the sound caches every 0.1 s, so `PLAY_STOP`
    does not find the sound. A looping sound plays until the node stops. Not fixed upstream.
  - **False error:** the diagnostics report "Can't open sound device." at 10 Hz. Not fixed upstream
    (issue #285 is open).
- **Decision:**
  - **`audio_common`**: a fork `pr2-config-iai/audio_common`, with `ros-jazzy-main` on upstream's
    `ros2` branch (8e97bc7). Only `sound_play` and `sound_play_msgs` are built (`COLCON_IGNORE` in
    the others).
    - The caches are created once. A 1 Hz timer publishes the diagnostics and purges old sounds, as
      ROS 1's loop did. Two new tests cover this.
    - The node exits without a traceback on SIGINT.
  - **`pr2_ros2_bringup`**: `sound.launch.py` runs the node with ROS 1's name. `c2.launch.py` starts
    it with argument `sound` (default true), which `pr2.launch.py` passes through `pr2b_run.py`. The
    ssh to c2 also starts for it, so "without c2" now needs `sound:=false` as well.
  - **Device:** `default:CARD=Speaker` (argument `sound_device`). ROS 1 used ALSA's `default`, which
    c2's `/etc/asound.conf` sets to card 3, the speaker. The container does not have that file, and
    there card 0 is the NVidia HDMI output. The name also still works if the card numbers change.
  - The analyzers get ROS 1's Devices / Sound back.
- **Alternatives:** the apt package (the bugs above); `/etc/asound.conf` in the container (lost when
  the container is recreated, and uses the card number).
- **Differences from ROS 1:** there are no text-to-speech plugins (upstream's ROS 2 version only has
  festival, which was ROS 1's default). The diagnostics still stop while an action goal plays, as in
  ROS 1.
- **Needs on c2 (done on 2026-11-29):**
  - the packages `festival`, `festvox-kallpc16k`, `gstreamer1.0-alsa`, `gstreamer1.0-plugins-good`,
    `gstreamer1.0-plugins-ugly`, `gstreamer1.0-tools`, `gir1.2-gstreamer-1.0` and
    `gir1.2-gst-plugins-base-1.0` in the container (`rosdep` installs them);
  - the container's user in the group `audio`: `/dev/snd/*` is `root:audio` 0660, and `ease` was in
    `audio` on the host but not in the container. In the container: `sudo usermod -aG audio ease`.
  - the speaker's mixer at full volume (2026-12-02), saved on c2's host so that it survives a reboot:
    `amixer -c Speaker sset PCM 100%`, then `sudo alsactl store 3` on the host (done by a
    colleague; the host's `/var/lib/alsa/asound.state` has `PCM` 44 of 44). A store in the
    container writes the container's file, which nothing loads at boot.
- **Tested offline on c1 (ROS domain 77, nothing played):**
  - `sound_play`'s tests pass (23 C++, 5 Python).
  - The apt 0.4.1 node, on ALSA's `null` device, reported the error at 10 Hz. Its action goals got no
    result and its diagnostics stopped. `null` also freezes our node (below), so that run does not
    show that the deadlock was the cause.
  - Our node with a silent real-time GStreamer sink (`fakesink`) in place of `alsasink`:
    - diagnostics OK at 1 Hz, and Devices / Sound OK in the aggregator;
    - a looping sound stays counted as playing until `PLAY_STOP` stops it;
    - action goals for a built-in sound and for speech succeed, also from the cache. A stand-in
      replaced festival's `text2wave`.
  - `sound.launch.py` through `pr2b_run.sh` stops cleanly (idle, on `null`).
  - On ALSA's `null` device, our node freezes as soon as it plays, with a GStreamer thread at 100 %
    CPU. It does not with `fakesink`, so `null` is the likely cause (no backtrace was possible). Do
    not test with `null`.
- **Verified on c2 (2026-11-29), at volume 0:** `sound.launch.py` started from c1 through
  `pr2b_run.py`, with the default device and festival, on ROS domain 77. The test client also ran on
  c2. The speaker's state is from `/proc/asound/Speaker/pcm0p/sub0`:
  - a looping sound kept it `RUNNING` (48 kHz stereo) for 6 s, and after `PLAY_STOP` it was `closed`;
  - three action goals in a row succeeded, with the speaker `RUNNING`: a built-in sound (0.7 s),
    festival speech (2.3 s) and the same speech from the cache (2.0 s);
  - diagnostics were OK at 1 Hz whenever they were measured (idle, looping, after the stop, at the end);
  - the node stopped cleanly, with nothing left on c2 and the speaker `closed`.

  Then the same setup with discovery on the subnet: `say.py`, `playbuiltin.py`, a loop and its stop
  with `ros2 topic pub`, and `ros2 action send_goal` all worked from c1. `playbuiltin.py`'s sound was
  cut off by `say.py`, which came right after it, as intended (#291).

- **Heard on the robot (2026-12-02):** started by `pr2.launch.py` (motors halted), commands from a
  container shell on c1 (`source ~/workspace/ros2_ws/install/setup.bash` first: `sound_play` is
  only in the workspace). Devices / Sound was OK.
  - **Too quiet at first:** speech at 0.3 was "way too quiet", at 0.7 and 1.0 still quiet. The
    speaker's hardware mixer on c2 was at `PCM` 21 of 44 (-20 dB). At 44 (+3 dB, `amixer -c Speaker
    sset PCM 100%`), speech at 1.0 was fine. Bass and treble are at the middle (24 of 48), bass boost
    and auto gain control off.
  - Built-in sounds 2 to 5 at 1.0: all heard, loud enough, and different from each other.
  - A loop of sound 3 repeated until the stop request (`sound: -1, command: 0`) on `/robotsound`
    stopped it; the diagnostics then said 0 sounds playing.
  - Two `/sound_play` action goals (sound 3, once, at 1.0) were heard and ended `SUCCEEDED`.
  - After Ctrl-C of `pr2.launch.py`, no `soundplay_node` was left on c2.
- **Found, not fixed:** upstream's `shutup.py` crashes at startup, because it creates `SoundClient()`
  without the node. Publish the stop request on `/robotsound` instead (open_items.md).
- **Note:** `BACKINGUP` is never silent. The node plays it at (volume + 0.1) / 2, as in ROS 1.
- **Refs:** audio_common (`soundplay_node.py`), pr2_ros2 (`sound.launch.py`).

## D63: motorconf is dropped

- **Status:** accepted (2026-12-01); supersedes D60.
- **Context:** `motorconf_read --dump` was run once on the robot. It found all 37 devices and skipped
  the four without a motor configuration, but the first page read failed on all 33 boards. Nothing
  was saved. Each board accepted the first mailbox write, but had not processed it after 100 ms, so
  the next write was refused.
  - The write that got stuck puts zeros in the board's volatile SPI buffer. The EEPROM commands come
    after it and were never sent, so no EEPROM was read or written.
  - Likely cause, not tested: the boards do not process the mailbox in SAFEOP, which D60 assumed. The
    driver and ROS 1's `motorconf` go to OP first.
- **Decision (the user's choice):** motorconf is only wanted if it is not risky. Reading would
  probably need OP. OP does not write to the EEPROM, and the driver uses it at every start, but the
  boards can accept motor commands in it. It is not worth that: the backup is only needed for
  writing, and ROS 1's `motorconf` is still on the robot.
- **Consequences:** there is no EEPROM backup (since 2026-12-09 there is one, read in OP: D68). The code of `motorconf_read` stays as it is; do not run
  `--dump`. ROS 1's `motorconf` is not a safe replacement for it: it also goes to OP, calls the
  boards' `initialize()` and can write to the EEPROM, with the problems listed in D60.
- **After the failed dump (2026-12-01, read-only launch, no power cycle):** the driver started
  normally, with no errors and the same heating model warnings as before. All 33 boards report 0
  mailbox errors and retries. All 32 "Calibration Offset" values are the same as before, and 22
  transmissions use the stored offsets.
- **Refs:** pr2_ethercat_drivers (ethercat_hardware: `motorconf_read`).

## D64: a sound when the robot is ready, a scream on Ctrl-C

- **Status:** accepted (2026-12-02), heard on the robot (the user's choice of sounds).
- **Context:** the user wanted to hear when `pr2.launch.py` has brought the robot up and when it stops,
  in the spirit of an operating system's start and shut down sounds. ROS 1 had nothing like it. The
  speaker (D62) distorts at full volume: chords and low notes sounded bad, single high notes better,
  and festival's speech was hard to understand. Cleaning the speech (high-pass, compression, peaks at
  -4 dBFS against the mixer's +3 dB) made no audible difference, so the distortion is the speaker's.
- **Decision:**
  - **Ready:** once every controller has started (the "PR2 is ready" line), `pr2.launch.py` runs
    `sound_cue.py ready`, which has `sound_play` on c2 play `ready_sound` (default
    `~/pr2_sounds/ready.wav`) and waits until it has played. Without the file, `sound_play`'s
    built-in bell (`NEEDS_UNPLUGGING`). No sound when a controller did not start or with
    `calibrate:=false`.
  - **Ctrl-C:** `sound.launch.py` (on c2) runs `sound_cue.py on-stop` next to `sound_play`. On SIGINT
    or SIGTERM it plays a random `.wav` from `sounds/shutdown/` with `aplay`, straight to the speaker,
    because `sound_play` stops at the same moment. `aplay` is stopped after 3.5 s.
  - `sound_cues:=false` turns both off (`pr2.launch.py`, `c2.launch.py`, `sound.launch.py`).
  - **The shut down sounds** are four CC0 screams from Freesound, trimmed to at most 3.2 s, cut below
    300 Hz, -6 dBFS peak, 24 kHz mono; sources and licenses in `sounds/README.md`.
  - **The ready sound is not in the repository:** the user's choice is a film music excerpt, which is
    not free to share. It lives in the shared home on c1 and c2 (9 s, 48 kHz mono).
- **Alternatives:** synthesized chimes, marimba melodies (the Nokia ringtone, i.e. Tarrega's Gran
  Vals, "Charge!", Zarathustra, Morning Mood; all public domain, previewed on the speaker), random
  movie lines spoken by festival (built and heard on the robot, too hard to understand). Not used:
  recordings from films or commercial sound libraries (the Wilhelm and Howie screams, the Imperial
  March as a composition, audio taken from YouTube).
- **Tested:**
  - offline on c1 (domain 77): the cue script without `sound_play` warns and exits 0; the launch
    files load with the new arguments;
  - on the robot with `pr2.launch.py` (the speech version): the line after "PR2 is ready", a scream on
    Ctrl-C (the user's report);
  - on c2 with `sound.launch.py` (domain 77): the ready file played and the cue waited for it
    (12.2 s for the 9 s file), the bell for a missing file, and a scream on SIGINT, after which the
    launch stopped cleanly in 3.3 s with nothing left. That is close to `pr2b_run.py`'s 4 s stop
    timeout; after it, only the ssh to c2 is closed, the scream still plays out.
- **Refs:** pr2_ros2 (`sound_cue.py`, `sound.launch.py`, `pr2.launch.py`, `sounds/`).

## D65: a force correction matrix for the left wrist F/T sensor

- **Status:** accepted (2026-12-02), calibrated and checked on the robot.
- **Context:** open item 8, checking ROS 1's mass and centre of mass. After a tare, the wrist turned
  through six still poses (flex up and down, forearm roll and wrist roll by about ±90°, with
  `~/libs/pr2_ft_check.py`): the torque stayed within 0.01 Nm, but the force was off by up to 3.4 N,
  almost all in z, changing with the orientation. A calibration with ROS 1's model (D50: mass, centre
  of mass, offsets) hardly changed mass (+6 g) and centre of mass (< 0.5 mm) and left a force residual
  of 0.74 N, so the model, not its values, was wrong. Fitting the raw force (`/ft/l_gripper_motor`)
  against the gravity direction with a full 3x3 response fitted to 0.13 N: the sensor's z takes up
  about a quarter of its x force, and x reads some 7 % low. Not a turned frame (that would give
  opposite terms in x and z). The user reports the sensor was already this bad in ROS 1, so there is
  nothing to compare the converted `calibration_coeff` (D48) against.
- **Decision:**
  - `l_wrist_ft` takes the force as C f_raw, before the offset and the load model; C is
    `force_correction` (9 values, row-major) in `l_wrist_ft_params.yaml`, the identity without it
    (ROS 1's files load unchanged).
  - With `fit_force_correction: true` (`controllers.yaml`, the default) a calibration fits 18 unknowns
    (force offset b, the 3x3 response A of the force to gravity, torque offset, m c) instead of 10,
    from at least four orientations. m = trace(A)/3, C = m A⁻¹, force offset C b. `false` fits ROS
    1's model.
  - The torque is not corrected: it fitted to 0.004 Nm.
- **Alternatives:** compare with ROS 1 (not useful: equally off there); accept the error and tare
  close to the working pose; correct the 6x6 `calibration_coeff` of the driver (would need raw gauge
  values and more poses with known loads, not only gravity on the gripper).
- **Tested:**
  - unit tests (`test_ft_cleaner.cpp`): a known mixing is undone, three orientations are not enough,
    the file round trip, and the robot's eight raw measurements fit to < 0.2 N (0.79 N without C);
  - on the robot: the calibration fitted C = [1.053 -0.001 -0.007; -0.022 0.978 -0.008; 0.236
    0.041 0.969], mass 1.056 kg, residual 0.12 N and 0.004 Nm. The check after a tare: at most
    0.39 N in the six poses (before: 3.4 N), torque within 0.01 Nm. Back in the tared pose 0.16 N,
    so drift and hysteresis are a good part of what is left.
  - The controller test fails at random on domain 0 of the lab network (a foreign service answer
    reached the test's client); isolated (`ROS_DOMAIN_ID=77`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`)
    it passes, as before the change.
- **Refs:** pr2_ethercat_drivers (`ft_cleaner_core`, `ft_cleaner`, `config/l_wrist_ft_params.yaml`,
  `config/controllers.yaml`), open item 8.

## D66: The Kinect 2 is dropped

- **Status:** accepted (2026-12-02); supersedes D59.
- **Context:** the robot has no Kinect 2 any more. c2's USB has the head Kinect 360 (`045e:02ae`,
  D37, publishing from `pr2.launch.py`) and an Orbbec (`2bc5:0402`, not ported); neither c1 nor c2
  has a Kinect 2 (`045e:02c4` or `02d8`), and ROS 1's `pr2-head`, which ran it, does not answer. The
  head's other camera is the stereo pair (WGE100 on Ethernet, D56 to D58).
- **Decision (the user's choice):** remove the port. `kinect2.launch.py` is deleted, and
  `iai_kinect2` and `libfreenect2` are no longer in `pr2_ros2.repos`, so the workspace builds without
  `libturbojpeg0-dev`.
- **Consequences:** open item 12 is dropped. The URDF's `head_mount_kinect2_*` frames (iai_pr2)
  stay; nothing uses them.
- **Refs:** D59; pr2_ros2 (`kinect2.launch.py` in the history before this change).

## D67: elevator music while the robot comes up

- **Status:** accepted (2026-12-03), heard against the running robot's `sound_play`.
- **Context:** the user wanted waiting music in a loop until the robot is ready, then an elevator's
  arrival ding, a short break and the ready sound (D64).
- **Decision:**
  - `pr2.launch.py` starts `sound_cue.py waiting` at once. It waits for `sound_play` (as long as it
    takes, since c2 comes up over ssh) and loops `waiting_sound` (default `~/pr2_sounds/waiting.wav`)
    at volume 0.5 with a `PLAY_START` goal.
  - On "PR2 is ready" the launch sends it SIGUSR1: it plays `sounds/ding.wav`, waits 0.8 s and plays
    `ready_sound` as before. `sound_play` plays one sound at a time (`stopall()` per goal), so the
    ding ends the loop. When a controller did not
    start, or there is no calibration, the launch sends SIGTERM: it sends a `PLAY_STOP` goal for the
    file and exits. Ctrl-C (SIGINT) does the same. A looping goal succeeds at once in `sound_play`
    (as in ROS 1), so cancelling it would not stop the loop.
  - Only with `sound`, `sound_cues` and `start_controllers` (without the controllers the robot never
    gets ready). `waiting_sound:=<file>` picks another file; a missing file means no music.
  - **The music:** Kevin MacLeod, "Local Forecast - Elevator" (incompetech.com, **CC BY 4.0**:
    credit "Local Forecast - Elevator" Kevin MacLeod (incompetech.com), Licensed under Creative
    Commons: By Attribution 4.0 License), downloaded on 2026-12-03 as MP3 and converted on c2 with
    GStreamer to 24 kHz mono 16-bit WAV, high-passed at 250 Hz for the speaker (189 s, 9 MB). Kept
    next to the ready sound in the shared home, not in the repository (its size).
  - **The ding** is synthesized (`sounds/make_ding.py`, in the repository): a ding-dong of two bell
    tones with inharmonic partials, E6 (1318.5 Hz) and 0.45 s later C6 (1046.5 Hz), the first stopped
    in 40 ms when the second starts, soft overtones, 2.2 s, -12 dBFS peak, 24 kHz mono. The user chose
    it on the robot from a single C6 bell, a short A6 ping, the ding-dong and a soft G5 bell; the first
    ding-dong (tones overlapping, brighter, -6 dBFS) was partly overdriven, of three cleaner versions
    the one without overlap, soft and at -12 dBFS was best.
- **Tested:** on the robot, against the running launch's `sound_play` (domain 1): the loop started;
  SIGUSR1 played the ready sound in its place (the cue ended 9.3 s later), and with the ding:
  ding, 2.7 s later the ready sound, the cue ended 12 s after SIGUSR1; SIGTERM stopped the loop
  (exit after 0.4 s, `sound_play` diagnostics: 0 sounds playing). The launch's `SignalProcess` to an
  `ExecuteProcess` with a dummy process. Not yet a full `pr2.launch.py` start.
- **Refs:** D64; pr2_ros2 (`sound_cue.py`, `pr2.launch.py`, `sounds/README.md`).

## D68: a broken WG05 replaced with the spare; first calibration after a power cycle

- **Status:** done (2026-12-09).
- **Context:** after a power cycle the driver stopped at "Unable to initialize slave #2, product
  code: 6805005, revision: 100794646, serial: 2245" ("Unable to load configuration information").
  ROS 1 had seen the same on 2026-11-25. Slave index i is ring position i: #2 is the WG05 of
  `br_caster_r_wheel_motor`. Unplugging the back-right caster removed exactly serials 2245, 2230
  (`br_caster_l_wheel_motor`) and 3214 (`br_caster_rotation_motor`), 37 devices became 34.
- **Diagnosis (probes linked against the driver, no driver running):**
  - The ESC was fine: OP, no link or RX errors. #3 and #4 answered their mailbox.
  - The board's FPGA took the mailbox request but never answered it (watched 3 s, 5 times; the driver
    waits 100 ms). Its process data had a junk encoder value (`0x7F7F7F6D`) and an erratic timestamp,
    while packet count, supply voltage and temperature looked normal.
  - It stayed so over power cycles and a replug. A board fault, not a timeout: longer waits do not help.
- **EEPROM backup (contradicts D63's "there is no EEPROM backup"):** pages 4093 (heating config),
  4094 (board config) and 4095 (actuator info) of every board, each read twice and equal, read in OP
  as the driver does (the cause of D63's failure was SAFEOP), saved in `motorconf::saveDump`'s format,
  so `motorconf_read --compare DIR` reads them:
  - `~/pr2_eeprom_dump_2026-12-09/`: before the swap, 32 boards (not the broken one);
  - `~/pr2_eeprom_dump_2026-12-09_after_spare/`: after it, all 33.
  - The probes (`mbx_probe` config and name per board, `mbx_probe2` ESC registers, `pd_probe` process
    data, `eeprom_dump DIR`) are kept in `~/pr2_ethercat_probes/`, outside the repository: they open
    the driver's classes with `#define private public`. Build with `cmake -S . -B build` in the Jazzy
    environment and run with `pr2-rt ./build/<probe>`.
  - **What the dump shows:** all caster boards carry motor `236672` (not `236672-caster-a2`), and their
    actuator info equals `actuators.conf`. **Every board's heating config has an invalid CRC**, as
    `motorconf -p` leaves it (D60): the robot has always run without the heating model.
- **Decision:** the spare WG05 (serial 3965, firmware 1.22 like all WG05, PCB rev D, blank actuator
  EEPROM) went in the same place with the same cables and EtherCAT direction; the ring order stayed.
  Programmed with ROS 1's `motorconf -p -d 2 -n br_caster_r_wheel_motor` (default motor `236672`,
  board `wg005`): the same as its siblings, with the same missing heating CRC. **Not `-U`**, which
  rewrites the heating config of all boards.
  - `distrobox-host-exec` does not work (D1). `motorconf` runs in the container through the host's
    dynamic loader, `pr2-rt` gives the raw socket. No driver may run (it takes no interface lock):
    ```
    H=/run/host; pr2-rt $H/usr/lib/x86_64-linux-gnu/ld-2.31.so \
      --library-path $H/opt/ros/noetic/lib:$H/opt/ros/noetic/lib/x86_64-linux-gnu:$H/usr/lib/x86_64-linux-gnu:$H/lib/x86_64-linux-gnu \
      $H/opt/ros/noetic/lib/ethercat_hardware/motorconf -i ecat0 \
      -a $H/opt/ros/noetic/share/ethercat_hardware/actuators.conf -p -d <N> -n <name>
    ```
    Check `-d` with `mbx_probe` first: a wrong one overwrites another board, and no tool writes a
    backup back.
  - **Verified:** a new dump: the spare's heating page is byte-identical to #3's, its actuator page
    differs in 5 bytes (`r`/`l` and the CRC); `--compare` reports only the invalid heating CRC, as for
    every board; the pages of the 32 other boards are byte-identical to the backup.
- **First calibration after a power cycle (D47 case 2), normal `pr2.launch.py`:** EtherCAT initialized
  all 37 devices; the IMU calibrated in 15 s, then "Calibration on hold" until the e-stop release.
  From the release it took about 108 s (the log's 167 s include the hold), without "stuck" or "falling
  edge" messages and without overruns. `/calibrated` true; 24 motors "Calibrated by controller" (the 8
  caster wheel motors have no calibration), as on 2026-12-01. The right wrist looked right in RViz (the
  user). All 9 controllers became active by themselves.
  - Gap without support: the arms' shoulder lift hold controllers stopped at the end, the right arm
    controller became active 2.2 s later and the left arm 9.8 s later; the torso's velocity controller
    3.2 s after its hold controller stopped (not watched on the robot).
  - The offsets cannot be compared with 2026-12-01's: the power cycle moved the encoders' reference.
- **Refs:** D1, D47, D60, D63; pr2_ethercat_drivers (`motorconf_read`).

## D69: the hold controllers hand over to the default controllers in one switch

- **Status:** accepted (2026-12-09), tested with mock hardware and on the robot.
- **Context:** in the calibration of 2026-12-09 (D68) the arms were without a controller for 2.2 s
  (right) and 9.8 s (left) after the calibration. `calibrate_pr2.py` stops and unloads its hold
  controllers at the end (as ROS 1), and only then does `pr2.launch.py` start the 9 spawners. Jazzy's
  spawner takes a file lock (`~/.ros/locks/ros2-control-controller-spawner.lock`) for its whole run, so
  they run one after the other, about 0.5 to 1 s each (mostly finding the controller manager), in
  whatever order they get the lock. Starting the arm and torso spawners first would still leave 1 to
  3 s.
- **Decision:** the holds stay active until the default controllers replace them in one switch; the
  controller manager deactivates and activates the controllers of one request in the same control
  cycle.
  - `calibrate_pr2.py --keep_holding`: after a complete calibration, the hold controllers (torso and
    the arms' shoulder pan, elbow flex, upper arm roll and shoulder lift, `<joint>_position_controller`)
    stay active and loaded. After a failure or Ctrl-C they are stopped as before (D47's hazards are
    unchanged). Not with `--recalibrate`, which starts the stopped controllers again itself.
    `pr2.launch.py` passes it only with `start_controllers` (else the holds would stay forever).
  - The 9 spawners run with `--inactive` (load and configure). Once all have exited,
    `hand_over_controllers.py` activates every inactive one of them in one STRICT switch and
    deactivates the active holds of the arm and torso controllers in it, then unloads the holds. If
    that switch fails, each controller is switched alone with its holds: a hold whose controller did not
    start stays active and keeps its joint where it is (safer than limp). It exits 1 when one of the 9
    is not active.
  - "PR2 is ready" and the ready sound come after the hand-over: all 9 controllers become active
    together, about 1 to 2 s later than the first used to. Its failure line names the controllers whose
    spawner failed and whether the hand-over failed.
  - Alternatives: the arm and torso spawners first (still 1 to 3 s); one spawner for all (one failure
    stops the rest).
- **Tested (mock hardware, `mock_components/GenericSystem` on the generated description, joints
  calibrated, a separate ROS domain), through `pr2.launch.py`'s own `hand_over()` with real spawners:**
  - 9 holds active, 4 defaults: one switch "Activating [4 defaults]" / "Deactivating [9 holds]",
    the holds unloaded, "PR2 is ready".
  - With a conflicting extra controller on `l_forearm_roll_joint` and a controller that does not exist:
    the switch failed, one at a time: right arm, torso and head took over, the left arm's 4 holds stayed
    active (warned), "PR2 is up, but not all controllers are active" with both causes.
  - No holds (no calibration): the defaults are activated.
- **On the robot (2026-12-09), `pr2.launch.py force_calibration:=true`** (new launch argument:
  `calibrate_pr2.py --force_calibration`, every joint recalibrated as after a power cycle, without one):
  the calibration completed in 120 s (the forearm and wrist group warned "taking a long time" for 4 s
  and finished), the 9 holds were left active and held the arms and the torso for 33 s while the
  spawners loaded the controllers, then one switch activated the 9 controllers and deactivated the
  9 holds ("Successfully switched controllers!"), the holds were unloaded, "PR2 is ready: all 9
  controllers are active". The normal launch without holds is the third mock case and is not repeated.
- **Refs:** D47, D68; pr2_ros2 (`calibrate_pr2.py`, `hand_over_controllers.py`, `pr2.launch.py`).

## D70: the launch's sounds in one folder, a subfolder per cue

- **Status:** accepted (2026-12-09), tested off the robot.
- **Context:** the sounds were in three places: the waiting music and the ready sound in
  `~/pr2_sounds/` (D64, D67), the ding and the screams in the repository's `sounds/`, installed to the
  package's share folder. The user wanted them all in one folder in the home directory, by cue.
- **Decision:**
  - `~/pr2_sounds/waiting/`, `ding/`, `ready/` and `shutdown/` (with a README.md). The existing files
    were moved there; the ding and the screams were copied from the repository.
  - Every sound argument takes a file or a folder; of a folder, `sound_cue.py` draws one file at random
    each time (hidden files and `.md` left out; for `shutdown/` only `.wav`, which `aplay` needs). An
    empty folder silences the cue (the ready cue falls back to the bell, as before).
  - Launch arguments: `pr2.launch.py waiting_sound`, `ready_sound` and the new `ding_sound` (defaults
    `~/pr2_sounds/<cue>`), `sound.launch.py shutdown_sound` (default `~/pr2_sounds/shutdown`); `sound_cue.py
    on-stop --sounds`. The home is shared with c2 and `pr2b_run.py` passes `HOME`, so `~` is the same
    there.
  - The repository keeps the free sounds, `make_ding.py` and their licenses in `sounds/`, as the
    originals; they are no longer installed.
  - Added on the same day: the Wilhelm scream to `shutdown/` (the fifth scream of the original
    session, CC0 on Freesound, `sounds/README.md`), and the Windows XP start up sound to `ready/`
    (not free, home only).
  - `pr2.launch.py silent:=true`: no cue at all, here and on c2 (it passes `sound_cues:=False` to
    `c2.launch.py`); `sound_play` still starts. Same as `sound_cues:=false`, under a name to remember.
- **Tested:** `sound_cue.py`'s choice from each folder, a missing path and an empty folder; `on-stop`
  with a folder (exits 0 when `aplay` fails or there is no `.wav`); both launch files' arguments;
  `silent` and `sound_cues` evaluated through the launch description (the cue process's condition and
  c2's command line). c2 sees the folders; the five screams were played with `aplay` on c2. Not yet
  heard through a full `pr2.launch.py` start.
- **Refs:** D64, D67; pr2_ros2 (`sound_cue.py`, `pr2.launch.py`, `sound.launch.py`, `sounds/README.md`).

## D71: The WGE100 cameras are on c1's eth0, and run there

- **Status:** accepted (2026-12-09); supersedes D58's "the cameras and their image processing run on
  c2" and the 10.69.0.x addresses of D56.
- **Context:** D56 found no WGE100 on c2's `eth1`. A colleague suspected that the cameras had other
  addresses. That alone would not hide them: `discover` sends a broadcast that every WGE100 on the
  segment answers whatever its address, and the `@address` of a camera URL is the address the driver
  gives the camera, not a filter (`wge100FindByUrl`).
- **Found on the robot (2026-12-09):** `discover eth0` on c1 (pr2a) found five cameras in each of
  eight runs, all with the names of the launch files: forearm_r (serial 3001202, 10.68.0.42),
  narrow_stereo_l (2701200, 10.68.0.43), narrow_stereo_r (2701177, .44), wide_stereo_l (3001201,
  .45), wide_stereo_r (3001193, .46). So the cameras are on c1's network 10.68.0.0/24 (with the
  Prosilica and the power board), not on c2's `eth1`. forearm_l never answered `discover`, but
  10.68.0.41 answered ARP from 00:24:cd:00:02:23, and the driver configured it once as forearm_l
  (serial 3001109) at that address.
- **Decision:**
  - `forearm_cameras.launch.py` and `stereo_cameras.launch.py` default to `camera_interface:=eth0`
    and give the cameras the addresses they had: forearm_r 10.68.0.42, forearm_l 10.68.0.41 (ROS 1's
    URLs had them the other way round, on 10.69.0.x; .41 is taken by forearm_l), the stereo cameras
    .43 to .46 as before.
  - `pr2.launch.py` includes both on c1 with `forearm_cameras:=true` and `stereo_cameras:=true`;
    `c2.launch.py` no longer has these arguments, and they no longer start c2 on their own.
- **Verified on the robot (2026-12-09, `forearm_cameras.launch.py` alone, no triggers):** forearm_r
  streams `image_raw` at 25.000 Hz (40 ms ± 0.12 ms), 640 wide, with its intrinsics from the camera;
  `image_rect_color` about 25 Hz. forearm_l: in the first run "Configured camera", then "Error
  selecting image resolution" and "No cameras matched the URL"; in the second only the latter. No
  image from it.
  - The right camera's `image_proc` container segfaulted on Ctrl-C both times (exit -11), after
    running fine; the left one, without images, did not. Not investigated.
- **Stereo cameras (same day):** `stereo_cameras.launch.py` stopped at once with "package
  'stereo_image_proc' not found": `package.xml` declares it, but it was not installed in c1's
  container. Installed from apt (`ros-jazzy-stereo-image-proc` 5.0.13). Then, alone (no triggers, no
  projector): all four cameras configured at their addresses on `eth0`, intrinsics loaded from each;
  the configurators' parameters reopened each camera three or four times in the first 5 s, then it
  waited, with "More than one second elapsed without receiving any trigger" as expected. No process
  died.
- **Verified on the robot (2026-12-09, `pr2.launch.py stereo_cameras:=true`):** all 9 controllers
  became active, and the launch ran for about 22 minutes. Images and disparity came from the stereo
  cameras, and the projector flashed. It went off when its controller stopped, and it worked again
  after a motor release (D26).
  - On Ctrl-C the `wide_stereo_proc` container segfaulted (exit -11), like the right forearm camera's
    `image_proc` container above. Not investigated.
- **Not tested:** the stereo point clouds, and `pr2.launch.py forearm_cameras:=true` as a whole
  (only parsed).
- **Refs:** D56, D58; pr2_ros2 (`forearm_cameras.launch.py`, `stereo_cameras.launch.py`,
  `pr2.launch.py`, `c2.launch.py`), wge100_driver (`discover`).
