#!/usr/bin/env python3
"""Base, torso and head part of ROS 1 pr2_teleop's teleop_pr2 (run with --deadman_no_publish, as
IAI's pr2_teleop_joy_ds4.launch did). Everything needs the deadman button and is sent at 20 Hz.

- Base: a Twist from three joystick axes, clamped to the maximum speeds, with the run speeds while
  the run button is held too. On release one zero is published (ROS 1: nothing; the base
  controller stopped after its 0.2 s timeout), then nothing.
- Head, while the head button is held too: pan and tilt velocity from two axes (ROS 1's pan_step
  and tilt_step, rad/s). The base gets 0.
- Torso, while one of its buttons is held too: up or down at torso_step (m/s), also together with
  the base or the head.

ROS 1 sent the head and torso as short trajectories to position controllers. Here they are velocity
references for the velocity controllers (D61), only sent while the head or torso is being moved,
then one zero. After that the controllers hold the joints, and others can command them. If this
node dies, the controllers' command_timeout stops them (D40).

ROS 1's position limits are now limits on the velocity: towards a limit it is at most limit_gain
times the distance to it, at and beyond the limit 0; away from it is always allowed. The limits
must be inside the URDF's soft limits: there the safety code holds the joint against the
controller, whose integral would wind up. Without fresh /joint_states of a joint its reference is 0.

A Joy message with the same stamp as the previous one counts as a released deadman (as in ROS 1),
and so does a joystick that stops sending for joy_msg_timeout. Defaults are IAI's DS4 settings
(joy_linux numbering), except the position limits."""
import math

import rclpy
from control_msgs.msg import MultiDOFCommand
from geometry_msgs.msg import Twist
from rclpy.node import Node
from sensor_msgs.msg import Joy, JointState


def clamp(v, m):
    return max(min(v, m), -m)


def limit_velocity(velocity, position, lower, upper, gain):
    """Slows the velocity down towards a position limit, to 0 at and beyond it. Never reverses it."""
    if velocity > 0.0:
        return min(velocity, max(gain * (upper - position), 0.0))
    return max(velocity, min(gain * (lower - position), 0.0))


class JointGroup:
    """The velocity references for one controller: sent while active, then one zero."""

    def __init__(self, node, topic, limits):
        self.node = node
        self.limits = limits  # joint name: (lower, upper)
        self.was_active = False
        self.pub = node.create_publisher(MultiDOFCommand, topic, 1)

    def publish(self, velocities):
        self.pub.publish(MultiDOFCommand(dof_names=list(self.limits), values=velocities))

    def update(self, velocities):
        """velocities in the order of the limits, or None when not active."""
        if velocities is not None:
            self.publish([self.node.limited(joint, velocity, *self.limits[joint])
                          for joint, velocity in zip(self.limits, velocities)])
        elif self.was_active:
            self.publish([0.0] * len(self.limits))
        self.was_active = velocities is not None


class TeleopBase(Node):
    def __init__(self):
        super().__init__('pr2_teleop_base')
        p = lambda name, value: self.declare_parameter(name, value).value
        self.axis_vx, self.axis_vy, self.axis_vw = p('axis_vx', 4), p('axis_vy', 3), p('axis_vw', 0)
        self.max_walk = (p('max_vx', 0.5), p('max_vy', 0.5), p('max_vw', 0.8))
        self.max_run = (p('max_vx_run', 1.0), p('max_vy_run', 1.0), p('max_vw_run', 1.4))
        self.deadman_button, self.run_button = p('deadman_button', 4), p('run_button', 5)
        self.head_button = p('head_button', 6)
        self.axis_pan, self.axis_tilt = p('axis_pan', 3), p('axis_tilt', 4)
        self.pan_step, self.tilt_step = p('pan_step', 0.3), p('tilt_step', -0.3)
        self.torso_dn_button, self.torso_up_button = p('torso_dn_button', 1), p('torso_up_button', 2)
        self.torso_step = p('torso_step', 0.01)
        # Soft limits: pan +-2.857, tilt -0.371 to 1.296, torso 0.0115 to 0.325. ROS 1 had pan +-2.7,
        # tilt -0.4 to 1.4 and torso 0 to 0.3. The tilt range is the one tested in D31.
        max_pan = p('max_pan', 2.7)
        head_limits = {'head_pan_joint': (-max_pan, max_pan),
                       'head_tilt_joint': (p('min_tilt', -0.34), p('max_tilt', 1.27))}
        torso_limits = {'torso_lift_joint': (p('min_torso', 0.013), p('max_torso', 0.3))}
        self.limit_gain = p('limit_gain', 2.0)
        self.joy_timeout = p('joy_msg_timeout', 0.5)
        self.joint_state_timeout = p('joint_state_timeout', 0.2)
        self.last_stamp = None
        self.repeated = False
        self.joy = None
        self.joy_time = None
        self.was_active = False
        self.positions = {}  # joint name: (position, time received)
        self.pub = self.create_publisher(Twist, 'cmd_vel', 1)
        self.head = JointGroup(self, 'head_reference', head_limits)
        self.torso = JointGroup(self, 'torso_reference', torso_limits)
        self.joints = set(head_limits) | set(torso_limits)
        self.create_subscription(Joy, 'joy', self.on_joy, 10)
        self.create_subscription(JointState, 'joint_states', self.on_joint_states, 1)
        self.create_timer(1.0 / p('rate', 20.0), self.on_timer)
        self.get_logger().info(
            f'deadman button {self.deadman_button}, run button {self.run_button}, head button '
            f'{self.head_button} (base held at 0), torso up {self.torso_up_button} down '
            f'{self.torso_dn_button}; axes vx {self.axis_vx} vy {self.axis_vy} vw {self.axis_vw} '
            f'pan {self.axis_pan} tilt {self.axis_tilt}; max {self.max_walk}, run {self.max_run}, '
            f'pan {self.pan_step} tilt {self.tilt_step} torso {self.torso_step}; '
            f'limits {head_limits | torso_limits}')

    def on_joy(self, msg):
        stamp = (msg.header.stamp.sec, msg.header.stamp.nanosec)
        self.repeated = stamp == self.last_stamp
        self.last_stamp = stamp
        self.joy = msg
        self.joy_time = self.get_clock().now()

    def on_joint_states(self, msg):
        now = self.get_clock().now()
        for name, position in zip(msg.name, msg.position):
            if name in self.joints:
                self.positions[name] = (position, now)

    @staticmethod
    def get(values, index):
        return values[index] if 0 <= index < len(values) else 0

    def age(self, time):
        return (self.get_clock().now() - time).nanoseconds * 1e-9

    def limited(self, joint, velocity, lower, upper):
        position, time = self.positions.get(joint, (None, None))
        if position is None or not math.isfinite(position) or self.age(time) > self.joint_state_timeout:
            if velocity != 0.0:
                self.get_logger().warn(f'no current position of {joint}: not moving it',
                                       throttle_duration_sec=1.0)
            return 0.0
        return limit_velocity(velocity, position, lower, upper, self.limit_gain)

    def base_command(self):
        cmd = Twist()
        run = self.get(self.joy.buttons, self.run_button) == 1
        vx, vy, vw = self.max_run if run else self.max_walk
        cmd.linear.x = clamp(vx * self.get(self.joy.axes, self.axis_vx), vx)
        cmd.linear.y = clamp(vy * self.get(self.joy.axes, self.axis_vy), vy)
        cmd.angular.z = clamp(vw * self.get(self.joy.axes, self.axis_vw), vw)
        return cmd

    def head_velocities(self):
        return [self.pan_step * clamp(self.get(self.joy.axes, self.axis_pan), 1.0),
                self.tilt_step * clamp(self.get(self.joy.axes, self.axis_tilt), 1.0)]

    def torso_velocities(self):
        """None unless a torso button is held; with both held 0, as in ROS 1."""
        up = self.get(self.joy.buttons, self.torso_up_button) == 1
        down = self.get(self.joy.buttons, self.torso_dn_button) == 1
        return [self.torso_step * (up - down)] if up or down else None

    def on_timer(self):
        fresh = self.joy is not None and self.age(self.joy_time) <= self.joy_timeout
        active = fresh and not self.repeated and self.get(self.joy.buttons, self.deadman_button) == 1
        head_mode = active and self.get(self.joy.buttons, self.head_button) == 1
        if active:
            self.pub.publish(Twist() if head_mode else self.base_command())
        elif self.was_active:
            self.pub.publish(Twist())
            if not fresh:
                self.get_logger().warn('joystick silent: stopped the base, head and torso')
        self.was_active = active
        self.head.update(self.head_velocities() if head_mode else None)
        self.torso.update(self.torso_velocities() if active else None)

    def stop(self):
        if self.was_active:
            self.pub.publish(Twist())
        self.head.update(None)
        self.torso.update(None)


def main():
    rclpy.init()
    node = TeleopBase()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if rclpy.ok():
            node.stop()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
