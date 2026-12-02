"""Everything of the ROS 2 port that runs on c2 (pr2b), like ROS 1's pr2_bringup/pr2-c2.launch.

pr2.launch.py on c1 starts this through pr2b_run.py (D35); by hand, in c2's container:

    ros2 launch pr2_ros2_bringup c2.launch.py [hokuyos:=true] [tilt_laser:=false] [localization:=true] [kinect:=true] \\
        [batteries:=true] [computer_monitor:=true] [sound:=true] [sound_cues:=true] [forearm_cameras:=false] \\
        [stereo_cameras:=false]

- hokuyos.launch.py: the base laser (and the tilt laser with tilt_laser:=true).
- localization.launch.py: map server and amcl (D36), as IAI's ROS 1 amcl ran on c2.
- kinect_head.launch.py: the head Kinect driver, its processing and the mode watchdog (D37).
- batteries.launch.py: the battery servers (ocean_server, D38).
- computer_monitor.launch.py: c2's NTP, CPU and disk monitors (pr2_computer_monitor, D44).
- sound.launch.py: the speaker (sound_play, D62), and with sound_cues a random scream when it stops (D64).
- forearm_cameras.launch.py and stereo_cameras.launch.py: the WGE100 cameras, off by default as in
  ROS 1 (D56, D58).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def launch_file(name):
    return PathJoinSubstitution([FindPackageShare('pr2_ros2_bringup'), 'launch', name])


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('hokuyos', default_value='true', description='Start the Hokuyo drivers'),
        DeclareLaunchArgument('tilt_laser', default_value='false',
                              description='With hokuyos: also the tilt laser (unused with ROS 1)'),
        DeclareLaunchArgument('localization', default_value='true', description='Start map server and amcl'),
        DeclareLaunchArgument('kinect', default_value='true', description='Start the head Kinect'),
        DeclareLaunchArgument('batteries', default_value='true', description='Start the battery servers'),
        DeclareLaunchArgument('computer_monitor', default_value='true',
                              description='Start the NTP, CPU and disk monitors'),
        DeclareLaunchArgument('sound', default_value='true', description='Start sound_play (the speaker)'),
        DeclareLaunchArgument('sound_cues', default_value='true',
                              description='With sound: play a random scream when this launch stops'),
        DeclareLaunchArgument('forearm_cameras', default_value='false',
                              description='Start the forearm cameras (off with ROS 1)'),
        DeclareLaunchArgument('stereo_cameras', default_value='false',
                              description='Start the wide and narrow stereo cameras (off with ROS 1)'),
        IncludeLaunchDescription(launch_file('hokuyos.launch.py'),
                                 launch_arguments={'tilt_laser': LaunchConfiguration('tilt_laser')}.items(),
                                 condition=IfCondition(LaunchConfiguration('hokuyos'))),
        IncludeLaunchDescription(launch_file('localization.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('localization'))),
        IncludeLaunchDescription(launch_file('kinect_head.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('kinect'))),
        IncludeLaunchDescription(launch_file('batteries.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('batteries'))),
        IncludeLaunchDescription(launch_file('computer_monitor.launch.py'),
                                 launch_arguments={'computer': 'c2'}.items(),
                                 condition=IfCondition(LaunchConfiguration('computer_monitor'))),
        IncludeLaunchDescription(launch_file('sound.launch.py'),
                                 launch_arguments={'sound_cues': LaunchConfiguration('sound_cues')}.items(),
                                 condition=IfCondition(LaunchConfiguration('sound'))),
        IncludeLaunchDescription(launch_file('forearm_cameras.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('forearm_cameras'))),
        IncludeLaunchDescription(launch_file('stereo_cameras.launch.py'),
                                 condition=IfCondition(LaunchConfiguration('stereo_cameras'))),
    ])
