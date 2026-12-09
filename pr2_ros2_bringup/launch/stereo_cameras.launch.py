"""The wide and narrow stereo cameras (WGE100), port of ROS 1's dualstereo_camera.launch.

Runs on c1, whose eth0 (10.68.0.1) is on the cameras' network (D71). Off by default, as in ROS 1. The cameras are triggered through EtherCAT: pr2.launch.py starts the trigger
and projector controllers and the camera synchronizer on c1. Without them there are no images.
pr2.launch.py stereo_cameras:=true starts all of it. By hand, in c1's container:

    ros2 launch pr2_ros2_bringup stereo_cameras.launch.py [camera_interface:=eth0]

camera_interface is the network interface in the camera URLs: "lan1" in ROS 1, now eth0 on c1. The
topics are ROS 1's: /wide_stereo, /narrow_stereo and, for the narrow cameras' images with the
projector, /narrow_stereo_textured, each with left, right and stereo_image_proc's disparity and
points2.
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def camera(stereo, side, address, alternate):
    return Node(
        package='wge100_camera', executable='wge100_camera_node', name=f'{stereo}_{side}', respawn=True,
        output='screen',
        parameters=[{
            'camera_url': [f'name://{stereo}_{side[0]}#', LaunchConfiguration('camera_interface'), '@' + address],
            'camera': f'{stereo}/{side}',
            'camera_alternate': f'{alternate}/{side}',
            'ext_trig': True,
            'trig_timestamp_topic': 'not_set',
        }])


def both(stereo, **parameters):
    return Node(
        package='wge100_camera', executable='wge100_multi_configurator', name=stereo + '_both', respawn=True,
        output='screen',
        parameters=[{
            'camera_nodes': f'{stereo}_left {stereo}_right',
            'width': 640,
            'height': 480,
            'imager_rate': 25.0,
            'trig_timestamp_topic': 'head_camera_trigger/trigger',
            'frame_id': stereo + '_optical_frame',
            'first_packet_offset': 0.0025,
            'ext_trig': True,
            **parameters,
        }])


def stereo_proc(namespace):
    # One container per camera pair; stereo_image_proc's own would have the same name three times.
    container = namespace + '_proc'
    return [
        Node(package='rclcpp_components', executable='component_container', name=container, output='screen'),
        # The group keeps the arguments from leaking into the next include.
        GroupAction([
            IncludeLaunchDescription(
                PathJoinSubstitution([FindPackageShare('stereo_image_proc'), 'launch', 'stereo_image_proc.launch.py']),
                launch_arguments={'namespace': namespace, 'container': '/' + container,
                                  'disparity_range': '128'}.items()),
        ]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('camera_interface', default_value='eth0',
                              description="Network interface of the cameras' network"),
        camera('wide_stereo', 'left', '10.68.0.45', 'wide_stereo'),
        camera('wide_stereo', 'right', '10.68.0.46', 'wide_stereo'),
        both('wide_stereo', rotate_180=True),
        camera('narrow_stereo', 'left', '10.68.0.43', 'narrow_stereo_textured'),
        camera('narrow_stereo', 'right', '10.68.0.44', 'narrow_stereo_textured'),
        both('narrow_stereo'),
        *stereo_proc('wide_stereo'),
        *stereo_proc('narrow_stereo'),
        *stereo_proc('narrow_stereo_textured'),
    ])
