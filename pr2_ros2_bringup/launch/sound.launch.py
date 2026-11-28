"""The speaker (a Logitech USB speaker on c2), as in ROS 1 pr2_bringup/pr2-c2.launch: sound_play's
soundplay_node.py, from our audio_common fork (D62).

Runs on c2 (c2.launch.py, started from pr2.launch.py). By hand, in c2's container:

    ros2 launch pr2_ros2_bringup sound.launch.py

Plays what comes on /robotsound and the action /sound_play, e.g. from sound_play's SoundClient or
`ros2 run sound_play say.py 'Hello'` on either computer. Files are played from c2.

ROS 1 used ALSA's default device, which the host's /etc/asound.conf sets to the speaker (card 3).
The container has no such file, so the speaker is selected here, by name: card numbers can change.
The container's user must be in the group audio (D62).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('sound_device', default_value='default:CARD=Speaker',
                              description='ALSA device of the speaker (aplay -L)'),
        Node(package='sound_play', executable='soundplay_node.py', name='sound_play', output='screen',
             parameters=[{'device': ParameterValue(LaunchConfiguration('sound_device'), value_type=str)}]),
    ])
