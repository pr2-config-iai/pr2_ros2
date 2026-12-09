"""The speaker (a Logitech USB speaker on c2), as in ROS 1 pr2_bringup/pr2-c2.launch: sound_play's
soundplay_node.py, from our audio_common fork (D62).

Runs on c2 (c2.launch.py, started from pr2.launch.py). By hand, in c2's container:

    ros2 launch pr2_ros2_bringup sound.launch.py

Plays what comes on /robotsound and the action /sound_play, e.g. from sound_play's SoundClient or
`ros2 run sound_play say.py 'Hello'` on either computer. Files are played from c2.

ROS 1 used ALSA's default device, which the host's /etc/asound.conf sets to the speaker (card 3).
The container has no such file, so the speaker is selected here, by name: card numbers can change.
The container's user must be in the group audio (D62).

With sound_cues (default true), sound_cue.py waits next to it and plays a random .wav from
shutdown_sound (default ~/pr2_sounds/shutdown/, screams) with aplay when this launch stops, e.g. on
Ctrl-C of pr2.launch.py (D64, D70).
pr2.launch.py has sound_play play its ready_sound once the robot is ready.
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackagePrefix


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('sound_device', default_value='default:CARD=Speaker',
                              description='ALSA device of the speaker (aplay -L)'),
        DeclareLaunchArgument('sound_cues', default_value='true',
                              description='Play a random scream when this launch stops'),
        DeclareLaunchArgument('shutdown_sound', default_value='~/pr2_sounds/shutdown',
                              description='With sound_cues: the .wav, or a random .wav of the folder, played '
                                          'when this launch stops (with aplay; nothing without one)'),
        Node(package='sound_play', executable='soundplay_node.py', name='sound_play', output='screen',
             parameters=[{'device': ParameterValue(LaunchConfiguration('sound_device'), value_type=str)}]),
        ExecuteProcess(
            name='shutdown_sound',
            cmd=[PathJoinSubstitution([FindPackagePrefix('pr2_ros2_bringup'), 'lib', 'pr2_ros2_bringup',
                                       'sound_cue.py']),
                 'on-stop', '--sounds', LaunchConfiguration('shutdown_sound'),
                 '--device', LaunchConfiguration('sound_device')],
            condition=IfCondition(LaunchConfiguration('sound_cues')),
            output='screen'),
    ])
