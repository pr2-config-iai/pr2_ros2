"""Everything of the ROS 2 port that runs on c1 (pr2a), in one launch file.

- power_board.launch.py: power board driver; releasing the e-stop switches the breakers on and
  resets the motors (pr2_run_stop_auto_restart).
- power_monitor: the power state estimate (power_state) from the batteries and the power board,
  as in ROS 1 pr2.launch, with its history log in the host's /var/ros/power_monitor (D38).
- diagnostics.launch.py: diagnostic aggregator and dashboard aggregator (for rqt_pr2_dashboard).
- pr2_ros2_control's pr2_control.launch.py: the EtherCAT motor chain under ros2_control, with
  robot_state_publisher and joint_state_broadcaster. Here with commanding enabled for every joint
  that has a controller, at max_effort_fraction 1.0 (D34; the controllers' own clamps limit the
  arms, torso and head as tested).
- calibrate_pr2.py (D47): ROS 1's calibration sequence (torso, arms, grippers, head and laser
  tilt, casters) for the joints the motor boards have no zero offset for, i.e. after a power cycle;
  nothing moves when every joint is calibrated already. calibrate:=false leaves it out (the
  uncalibrated joints' controllers then do not start).
- The controllers, each loaded and configured by its own spawner (a spawner stops at its first
  failure, so one uncalibrated joint does not keep the others from starting), once calibrate_pr2.py
  has published true on /calibrated, as ROS 1's `spawner --wait-for=calibrated`. Then
  hand_over_controllers.py activates them in one switch, in which calibrate_pr2.py's hold controllers
  (left active by --keep_holding) are deactivated, so the arms and the torso always have a controller
  (D69):
  r_arm_velocity_controller, l_arm_velocity_controller, torso_velocity_controller,
  head_velocity_controller (velocity references on /<name>/reference; zero velocity until the
  first one and again 0.2 s after the last one, D40),
  base_controller, base_odometry, r_gripper_controller, l_gripper_controller, l_wrist_ft.
- grippers.launch.py: the gripper action servers.
- teleop.launch.py: the joystick (DS4 on /dev/input/js0): base, torso, head and grippers.
- The torso IMU (microstrain_3dmgx2_imu's imu_node, /torso_lift_imu/data) and imu_monitor, with
  ROS 1's parameters (D42).
- robot_localization's ekf_node in place of ROS 1's robot_pose_ekf: TF odom_combined ->
  base_footprint, from the odometry and the IMU's yaw changes (D36, D43).
- c2.launch.py, on c2 (pr2b), where the lasers are plugged in: started over ssh in c2's container
  ubuntu2404b by pr2b_run.py, which stops it again with this launch (D35). The base laser
  (tilt_laser:=true adds the tilt laser), with localization map server and amcl (D36), with
  kinect the head Kinect (D37), with batteries the battery servers (D38), with computer_monitor
  c2's computer monitors, and with sound the speaker (sound_play, D62).
- computer_monitor.launch.py: c1's NTP, CPU and disk monitors (pr2_computer_monitor, D44).
- The left wrist F/T sensor: pr2_control.launch.py gives the hardware node ROS 1's ft.launch
  parameters (raw on /ft/l_gripper_motor, D48); the l_wrist_ft controller (D50, in place of ROS 1's
  wrist_ft_sensor_cleaner) publishes /l_wrist_ft/wrench (the external wrench) and wrench_unbiased
  and offers the tare (/l_wrist_ft/tare, in memory only: tare before each use, D52) and the
  calibration. Its mass, centre of mass and start offset are in pr2_ros2_control's
  config/l_wrist_ft_params.yaml of the source checkout, which a calibration rewrites: commit it
  afterwards. Without the checkout, the installed copy.
- Cameras that were off in ROS 1 and are off here, all on c1: prosilica:=true (prosilica.launch.py,
  D55), forearm_cameras:=true and stereo_cameras:=true (forearm_cameras.launch.py and
  stereo_cameras.launch.py, D56, D58, D71). For the latter two, their trigger controllers also
  start and, for the stereo cameras, the projector controllers (D57) and the camera synchronizer
  (D58); they need commanding_enabled. The projector then
  flashes as soon as a camera uses it (camera_synchronizer_node's projector_mode, as in ROS 1).

Once the controllers have been handed over, a "PR2 is ready" line says so, or names the controllers
that did not start. Until then the speaker loops waiting_sound (elevator music, D67); when all
started, ding_sound (an elevator ding-dong), a short break and ready_sound (without one a bell), and
when not, it falls silent. On Ctrl-C a random scream. All with sound and sound_cues (D64); the music
needs start_controllers. The sounds are in ~/pr2_sounds/, a folder per cue (waiting/, ding/, ready/,
shutdown/), outside the repository; of each folder one file is drawn at random (D70). silent:=true
turns all of them off (sound_play still starts, for say.py and the like).

    ros2 launch pr2_ros2_bringup pr2.launch.py
    # one group only, e.g. for velocity_step_test.py:
    ros2 launch pr2_ros2_bringup pr2.launch.py start_controllers:=false teleop:=false calibrate:=false \\
        commanded_joints:=head_pan_joint,head_tilt_joint max_effort_fraction:=0.6
    # without the music, the ding, the ready sound and the scream:
    ros2 launch pr2_ros2_bringup pr2.launch.py silent:=true
    # read-only:
    ros2 launch pr2_ros2_bringup pr2.launch.py commanding_enabled:=false start_controllers:=false calibrate:=false
    # calibrate every joint again at the start, also the calibrated ones (as after a power cycle):
    ros2 launch pr2_ros2_bringup pr2.launch.py force_calibration:=true
    # recalibrate while running (stops the active controllers and starts them again afterwards):
    ros2 run pr2_ros2_bringup calibrate_pr2.py --recalibrate
    # without c2 (then c2.launch.py can be started there by hand):
    ros2 launch pr2_ros2_bringup pr2.launch.py hokuyos:=false localization:=false kinect:=false batteries:=false \\
        computer_monitor:=false sound:=false
"""
import os
import signal
import tempfile

import yaml
from ament_index_python.packages import get_package_prefix, get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, EmitEvent, ExecuteProcess, IncludeLaunchDescription, LogInfo,
                            OpaqueFunction, RegisterEventHandler)
from launch.events import matches_action
from launch.events.process import SignalProcess
from launch.event_handlers import OnProcessExit
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, PythonExpression
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackagePrefix, FindPackageShare

BASE_JOINTS = [f'{c}_caster_{j}_joint' for c in ['bl', 'br', 'fl', 'fr'] for j in ['l_wheel', 'r_wheel', 'rotation']]
ARM_JOINTS = [f'{s}_{j}_joint' for s in ['r', 'l'] for j in ['shoulder_pan', 'shoulder_lift', 'upper_arm_roll',
                                                             'elbow_flex', 'forearm_roll', 'wrist_flex', 'wrist_roll']]
# Every joint one of the controllers below or a calibration controller commands: all actuated joints
# (laser_tilt_mount_joint only for its calibration, cal_laser_tilt).
COMMANDED_JOINTS = BASE_JOINTS + ARM_JOINTS + ['torso_lift_joint', 'head_pan_joint', 'head_tilt_joint',
                                               'laser_tilt_mount_joint', 'r_gripper_joint', 'l_gripper_joint']
CONTROLLERS = ['r_arm_velocity_controller', 'l_arm_velocity_controller', 'torso_velocity_controller',
               'head_velocity_controller', 'base_controller', 'base_odometry',
               'r_gripper_controller', 'l_gripper_controller', 'l_wrist_ft']


# The trigger controllers (D57), in pr2_ros2_control's config/camera_trigger_controllers.yaml
FOREARM_TRIGGERS = ['r_forearm_cam_trigger', 'l_forearm_cam_trigger']
STEREO_TRIGGERS = ['projector_trigger', 'projector_controller', 'head_camera_trigger',
                   'prosilica_inhibit_projector_controller']
C2_ARGUMENTS = ['hokuyos', 'tilt_laser', 'localization', 'kinect', 'batteries', 'computer_monitor',
                'sound', 'sound_cues']


def l_wrist_ft_param_file():
    """A parameter file with l_wrist_ft's params_file (D50): config/l_wrist_ft_params.yaml of
    pr2_ros2_control in the source checkout of the workspace it is installed from
    (<ws>/install/pr2_ros2_control -> <ws>/src/pr2_ethercat_drivers/pr2_ros2_control), so that a
    calibration lands in git and a rebuild does not overwrite it; else the installed copy."""
    workspace = os.path.dirname(os.path.dirname(get_package_prefix('pr2_ros2_control')))
    path = os.path.join(workspace, 'src', 'pr2_ethercat_drivers', 'pr2_ros2_control', 'config', 'l_wrist_ft_params.yaml')
    if not os.path.isfile(path):
        path = os.path.join(get_package_share_directory('pr2_ros2_control'), 'config', 'l_wrist_ft_params.yaml')
    with tempfile.NamedTemporaryFile('w', prefix='l_wrist_ft_', suffix='.yaml', delete=False) as f:
        yaml.safe_dump({'l_wrist_ft': {'ros__parameters': {'params_file': path}}}, f)
        return f.name


def launch_file(package, name):
    return PathJoinSubstitution([FindPackageShare(package), 'launch', name])


def hand_over(spawners, ready_actions, failed_actions):
    """One event handler per spawner; after the last one has exited, run hand_over_controllers.py
    (D69), and after it, log whether all controllers are active, and run ready_actions when they
    are, failed_actions when not."""
    exit_codes = {}
    hand_over_process = ExecuteProcess(
        name='hand_over_controllers',
        cmd=[PathJoinSubstitution([FindPackagePrefix('pr2_ros2_bringup'), 'lib', 'pr2_ros2_bringup',
                                   'hand_over_controllers.py']), *CONTROLLERS],
        output='screen')

    def on_hand_over_exit(event, context):
        not_loaded = [n for n in CONTROLLERS if exit_codes.get(n) != 0]
        if event.returncode == 0 and not not_loaded:
            return [LogInfo(msg='=== PR2 is ready: all %d controllers are active. ===' % len(CONTROLLERS)),
                    *ready_actions]
        why = []
        if not_loaded:
            why.append('not loaded: %s (see the spawner errors above)' % ', '.join(not_loaded))
        if event.returncode != 0:
            why.append('hand_over_controllers.py failed (see its errors above)')
        return [LogInfo(msg='=== PR2 is up, but not all controllers are active: %s. ===' % '; '.join(why)),
                *failed_actions]

    def on_exit(name):
        def handler(event, context):
            exit_codes[name] = event.returncode
            if len(exit_codes) < len(spawners):
                return None
            return [RegisterEventHandler(OnProcessExit(target_action=hand_over_process, on_exit=on_hand_over_exit)),
                    hand_over_process]
        return handler

    return [RegisterEventHandler(OnProcessExit(target_action=spawner, on_exit=on_exit(name)))
            for name, spawner in zip(CONTROLLERS, spawners)]


def calibrate_node(context):
    """calibrate_pr2.py, with calibrate. With the controllers to start, its hold controllers stay
    active after the calibration until hand_over_controllers.py replaces them (--keep_holding, D69);
    without, they are stopped at the end as in ROS 1. force_calibration recalibrates every joint."""
    def true(name):
        return LaunchConfiguration(name).perform(context).lower() == 'true'
    if not true('calibrate'):
        return []
    arguments = (['--keep_holding'] if true('start_controllers') else []) + \
        (['--force_calibration'] if true('force_calibration') else [])
    return [Node(package='pr2_ros2_bringup', executable='calibrate_pr2.py', name='calibrate_pr2', output='screen',
                 arguments=arguments)]


def generate_launch_description():
    controllers_yaml = PathJoinSubstitution([FindPackageShare('pr2_ros2_control'), 'config', 'controllers.yaml'])
    triggers_yaml = PathJoinSubstitution([FindPackageShare('pr2_ros2_control'), 'config',
                                          'camera_trigger_controllers.yaml'])
    # As in ROS 1, not after the calibration and not part of "PR2 is ready".
    trigger_spawners = [
        Node(
            package='controller_manager',
            executable='spawner',
            name=f'spawner_{argument}',
            arguments=[*names, '--controller-manager', '/controller_manager', '--param-file', triggers_yaml],
            condition=IfCondition(LaunchConfiguration(argument)),
            output='screen')
        for argument, names in [('forearm_cameras', FOREARM_TRIGGERS), ('stereo_cameras', STEREO_TRIGGERS)]
    ]
    start_controllers = IfCondition(LaunchConfiguration('start_controllers'))
    calibrate = LaunchConfiguration('calibrate')
    # --inactive: hand_over_controllers.py activates them all in one switch (D69).
    spawners = [
        Node(
            package='controller_manager',
            executable='spawner',
            name=f'spawner_{name}',
            arguments=[name, '--inactive', '--controller-manager', '/controller_manager', '--param-file', controllers_yaml,
                       *(['--param-file', l_wrist_ft_param_file()] if name == 'l_wrist_ft' else [])],
            output='screen')
        for name in CONTROLLERS
    ]
    # ROS 1: spawner --wait-for=calibrated. With calibrate:=false it exits at once.
    wait_for_calibrated = ExecuteProcess(
        name='wait_for_calibrated',
        cmd=[PathJoinSubstitution([FindPackagePrefix('pr2_ros2_bringup'), 'lib', 'pr2_ros2_bringup',
                                   'wait_for_calibrated.py']),
             PythonExpression(["'--calibrate' if '", calibrate, "'.lower() == 'true' else '--no-wait'"])],
        condition=start_controllers,
        output='screen')

    # The waiting music and then the ready sound, through sound_play on c2 (D64, D67): sound_cue.py
    # loops waiting_sound from the start; SIGUSR1 has it play ready_sound in its place, SIGTERM stops
    # it. Not with start_controllers:=false, which never gets ready. sound.launch.py on c2 plays the
    # shut down sound.
    # sound_cues, unless silent: for the cues here and on c2.
    cues = PythonExpression(["'", LaunchConfiguration('sound_cues'), "'.lower() == 'true' and '",
                             LaunchConfiguration('silent'), "'.lower() != 'true'"])
    sound_cues = ExecuteProcess(
        name='sound_cues',
        cmd=[PathJoinSubstitution([FindPackagePrefix('pr2_ros2_bringup'), 'lib', 'pr2_ros2_bringup', 'sound_cue.py']),
             'waiting', '--sound', LaunchConfiguration('waiting_sound'), '--ready', LaunchConfiguration('ready_sound'),
             '--ding', LaunchConfiguration('ding_sound')],
        condition=IfCondition(PythonExpression([
            "all(v.lower() == 'true' for v in ['", LaunchConfiguration('sound'), "', '",
            cues, "', '", LaunchConfiguration('start_controllers'), "'])"])),
        output='screen')

    def signal_sound_cues(signum):
        return EmitEvent(event=SignalProcess(signal_number=signum, process_matcher=matches_action(sound_cues)))

    def start_spawners(event, context):
        if event.returncode != 0:
            return [LogInfo(msg='Not starting the controllers: no calibration.'), signal_sound_cues(signal.SIGTERM)]
        return [*hand_over(spawners, [signal_sound_cues(signal.SIGUSR1)], [signal_sound_cues(signal.SIGTERM)]),
                *spawners]

    return LaunchDescription([
        DeclareLaunchArgument('commanding_enabled', default_value='true',
                              description='Accept effort commands (otherwise read-only, motors halted)'),
        DeclareLaunchArgument('commanded_joints', default_value=','.join(COMMANDED_JOINTS),
                              description='Comma separated joints that may be commanded (default: all with a controller)'),
        DeclareLaunchArgument('max_effort_fraction', default_value='1.0',
                              description='Extra limit on commanded efforts, as a fraction of the URDF limit'),
        DeclareLaunchArgument('start_controllers', default_value='true',
                              description='Spawn the arm, torso, head, base and gripper controllers'),
        DeclareLaunchArgument('calibrate', default_value='true',
                              description='Calibrate the joints that are not calibrated (calibrate_pr2.py) '
                                          'before starting the controllers'),
        DeclareLaunchArgument('force_calibration', default_value='false',
                              description='With calibrate: recalibrate every joint, also the calibrated ones '
                                          '(calibrate_pr2.py --force_calibration)'),
        DeclareLaunchArgument('teleop', default_value='true',
                              description='Start the joystick teleop (base, torso, head and grippers)'),
        DeclareLaunchArgument('hokuyos', default_value='true',
                              description='Start hokuyos.launch.py on c2 (pr2b) over ssh'),
        DeclareLaunchArgument('tilt_laser', default_value='false',
                              description='With hokuyos: also the tilt laser (unused with ROS 1)'),
        DeclareLaunchArgument('imu', default_value='true',
                              description='Start the torso IMU driver and imu_monitor'),
        DeclareLaunchArgument('localization', default_value='true',
                              description='ekf_node on c1, map server and amcl on c2 (pr2b)'),
        DeclareLaunchArgument('kinect', default_value='true',
                              description='Start the head Kinect on c2 (pr2b)'),
        DeclareLaunchArgument('batteries', default_value='true',
                              description='Start the battery servers on c2 (pr2b)'),
        DeclareLaunchArgument('computer_monitor', default_value='true',
                              description='Start the NTP, CPU and disk monitors on c1 and c2 (pr2b)'),
        DeclareLaunchArgument('sound', default_value='true',
                              description='Start sound_play (the speaker) on c2 (pr2b)'),
        DeclareLaunchArgument('sound_cues', default_value='true',
                              description='With sound: waiting_sound until the robot is ready, then ready_sound; '
                                          'a random scream on Ctrl-C'),
        DeclareLaunchArgument('silent', default_value='false',
                              description='No sound cues at all (as sound_cues:=false; sound_play still starts)'),
        DeclareLaunchArgument('ready_sound', default_value='~/pr2_sounds/ready',
                              description='With sound_cues: the file, or a random file of the folder, played '
                                          'when the robot is ready (on c2, through sound_play; a bell without one)'),
        DeclareLaunchArgument('ding_sound', default_value='~/pr2_sounds/ding',
                              description='With sound_cues: the file, or a random file of the folder, played '
                                          'before ready_sound (on c2, through sound_play; nothing without one)'),
        DeclareLaunchArgument('waiting_sound', default_value='~/pr2_sounds/waiting',
                              description='With sound_cues: the file, or a random file of the folder, looped '
                                          'until the robot is ready (on c2, through sound_play; silence without one)'),
        DeclareLaunchArgument('prosilica', default_value='false',
                              description='Start the Prosilica camera (off with ROS 1)'),
        DeclareLaunchArgument('forearm_cameras', default_value='false',
                              description='Start the forearm cameras and their triggers (off with ROS 1)'),
        DeclareLaunchArgument('stereo_cameras', default_value='false',
                              description='Start the stereo cameras, their triggers, the projector '
                                          'and the synchronizer (off with ROS 1)'),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'power_board.launch.py')),
        # The battery history of the advanced estimator: ROS 1's /var/ros/power_monitor/power.log on
        # the host (c1's container sees the host's /var/ros under /run/host).
        Node(package='power_monitor', executable='power_monitor', name='power_monitor', respawn=True,
             parameters=[{'advanced_log_file': '/run/host/var/ros/power_monitor/power.log'}],
             output='screen'),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'diagnostics.launch.py')),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'computer_monitor.launch.py'),
                                 launch_arguments={'computer': 'c1'}.items(),
                                 condition=IfCondition(LaunchConfiguration('computer_monitor'))),
        IncludeLaunchDescription(
            launch_file('pr2_ros2_control', 'pr2_control.launch.py'),
            launch_arguments={
                'commanding_enabled': LaunchConfiguration('commanding_enabled'),
                'commanded_joints': LaunchConfiguration('commanded_joints'),
                'max_effort_fraction': LaunchConfiguration('max_effort_fraction'),
            }.items()),
        OpaqueFunction(function=calibrate_node),
        sound_cues,
        wait_for_calibrated,
        RegisterEventHandler(OnProcessExit(target_action=wait_for_calibrated, on_exit=start_spawners)),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'grippers.launch.py'), condition=start_controllers),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'teleop.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('teleop'))),
        # ROS 1 pr2.launch's imu_node. Its <remap from="imu" to="torso_lift_imu"/> renamed the
        # namespace; ROS 2 remaps whole names, so one per topic and service. ROS 1's "autostart"
        # was not read by the driver and is left out.
        Node(
            package='microstrain_3dmgx2_imu', executable='imu_node', name='imu_node', output='screen',
            remappings=[('imu/data', 'torso_lift_imu/data'),
                        ('imu/is_calibrated', 'torso_lift_imu/is_calibrated'),
                        ('imu/calibrate', 'torso_lift_imu/calibrate')],
            parameters=[{
                'time_offset': -0.040,
                'port': '/run/host/etc/ros/sensors/imu',  # the host's /etc/ros/sensors/imu
                'frame_id': 'imu_link',
                'autocalibrate': False,
                'assume_calibrated': True,
                'orientation_stdev': 0.00017,
                'max_drift_rate': 0.00157,
            }],
            condition=IfCondition(LaunchConfiguration('imu'))),
        Node(package='imu_monitor', executable='imu_monitor.py', name='imu_monitor', output='screen',
             condition=IfCondition(LaunchConfiguration('imu'))),
        # The IMU for the EKF, ignored while the base stands still, as robot_pose_ekf did (D43).
        Node(package='pr2_ros2_bringup', executable='imu_standstill_gate', name='imu_standstill_gate',
             output='screen', condition=IfCondition(LaunchConfiguration('localization'))),
        Node(
            package='robot_localization', executable='ekf_node', name='ekf_node', output='screen',
            parameters=[PathJoinSubstitution([FindPackageShare('pr2_ros2_bringup'), 'config', 'ekf.yaml'])],
            condition=IfCondition(LaunchConfiguration('localization'))),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'prosilica.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('prosilica'))),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'forearm_cameras.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('forearm_cameras'))),
        IncludeLaunchDescription(launch_file('pr2_ros2_bringup', 'stereo_cameras.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('stereo_cameras'))),
        *trigger_spawners,
        Node(package='pr2_camera_synchronizer', executable='pr2_camera_synchronizer',
             name='camera_synchronizer_node', output='screen',
             parameters=[{'forearm': ParameterValue(LaunchConfiguration('forearm_cameras'), value_type=bool)}],
             condition=IfCondition(LaunchConfiguration('stereo_cameras'))),
        ExecuteProcess(
            name='pr2b',
            cmd=[PathJoinSubstitution([FindPackagePrefix('pr2_ros2_bringup'), 'lib', 'pr2_ros2_bringup', 'pr2b_run.py']),
                 '--', 'ros2', 'launch', 'pr2_ros2_bringup', 'c2.launch.py',
                 *[[name + ':=', cues if name == 'sound_cues' else LaunchConfiguration(name)]
                   for name in C2_ARGUMENTS]],
            condition=IfCondition(PythonExpression(["'", LaunchConfiguration('hokuyos'), "'.lower() == 'true' or '",
                                                    LaunchConfiguration('localization'), "'.lower() == 'true' or '",
                                                    LaunchConfiguration('kinect'), "'.lower() == 'true' or '",
                                                    LaunchConfiguration('batteries'), "'.lower() == 'true' or '",
                                                    LaunchConfiguration('computer_monitor'), "'.lower() == 'true' or '",
                                                    LaunchConfiguration('sound'), "'.lower() == 'true'"])),
            output='screen'),
    ])
