#!/usr/bin/env python3
#
# Software License Agreement (BSD License)
#
# Copyright (c) 2008, Willow Garage, Inc.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
#  * Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
#  * Redistributions in binary form must reproduce the above
#    copyright notice, this list of conditions and the following
#    disclaimer in the documentation and/or other materials provided
#    with the distribution.
#  * Neither the name of the Willow Garage nor the names of its
#    contributors may be used to endorse or promote products derived
#    from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
# FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
# ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

# Author: Wim Meeussen
# Calibrates the PR-2 in a safe sequence

"""ROS 2 port of pr2_bringup's calibrate_pr2.py (decision D47).

The sequence, the hold positions, the flags, the topics (calibrated, calibration_status,
/diagnostics) and the messages are ROS 1's. Changes:
- The controllers are ros2_control controllers, loaded, configured, switched and unloaded through
  the controller manager's services (controller_manager's Python helpers), with their parameters
  from pr2_ros2_control's config/calibration_controllers.yaml (or the files given as arguments).
  Their names are the ROS 1 ones without the calibration_controllers/calibrate/ and .../hold/
  namespaces (controller names cannot have slashes): cal_<joint> and <joint>_position_controller.
- "Already calibrated": ROS 1's calibration controllers found that at load (a non-zero zero offset
  on the actuator, unless force_calibration), and is_calibrated reported it before they were
  started. A ros2_control controller cannot read interfaces before it is active, so until a group
  has been started, is_calibrated reads the joints' "calibrated" state interfaces on
  /dynamic_joint_states (pr2_ros2_control sets them from the same zero offsets); with
  --force_calibration it is false. After the start, it asks the controllers' is_calibrated service.
- The hold controllers' command is published once the controller's subscription has matched
  (ROS 1 latched it).
- The controllers are stopped and unloaded by explicit cleanup in the order of ROS 1's
  destructors, not by garbage collection.
- --keep_holding (new, D69; pr2.launch.py passes it): after a complete calibration the hold
  controllers stay active and loaded, so the arms and the torso keep a controller until
  hand_over_controllers.py replaces them with the default controllers in one switch. After a failure
  or Ctrl-C they are stopped as without it.
"""

import getopt
import sys

import rclpy
import yaml
from ament_index_python.packages import get_package_share_directory
from control_msgs.msg import DynamicJointState
from controller_manager.controller_manager_services import (
    configure_controller, list_controllers, load_controller, set_controller_parameters_from_param_files,
    switch_controllers, unload_controller)
from controller_manager_msgs.srv import SwitchController
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus
from pr2_controllers_msgs.srv import QueryCalibrationState
from rclpy.duration import Duration
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, Float64, String
from std_srvs.srv import Empty

CONTROLLER_MANAGER = '/controller_manager'
STRICT = SwitchController.Request.STRICT
BEST_EFFORT = SwitchController.Request.BEST_EFFORT

hold_position = {'r_shoulder_pan': -0.7, 'l_shoulder_pan': 0.7, 'r_elbow_flex': -2.0,
                 'l_elbow_flex': -2.0, 'r_upper_arm_roll': 0.0, 'l_upper_arm_roll': 0.0,
                 'r_shoulder_lift': 1.0, 'l_shoulder_lift': 1.0}

force_calibration = False
keep_holding = False  # --keep_holding: leave the hold controllers of a complete calibration active
node = None
param_files = []
controller_params = {}  # controller name -> its ros__parameters, from param_files

LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def get_controller_name(joint_name):
    return 'cal_%s' % joint_name


def get_holding_name(joint_name):
    return '%s_position_controller' % joint_name


def now():
    return node.get_clock().now()


def sleep(seconds):
    """rospy.sleep, handling callbacks meanwhile."""
    end = now() + Duration(seconds=seconds)
    while rclpy.ok():
        left = (end - now()).nanoseconds * 1e-9
        if left <= 0:
            break
        rclpy.spin_once(node, timeout_sec=left)


def joints_of(controller):
    """The joints whose calibrated state says whether the controller has anything to do."""
    p = controller_params.get(controller, {})
    joints = [p[k] for k in ('joint', 'flex_joint', 'roll_joint') if isinstance(p.get(k), str)]
    if isinstance(p.get('joints'), dict) and 'caster' in p['joints']:
        joints = [p['joints']['caster']]
    return joints


last_joint_states = None


def joint_states_cb(msg):
    global last_joint_states
    last_joint_states = msg


joint_calibrated = {}  # joint -> calibrated state interface value, from /dynamic_joint_states


def dynamic_joint_states_cb(msg):
    for name, values in zip(msg.joint_names, msg.interface_values):
        if 'calibrated' in values.interface_names:
            joint_calibrated[name] = values.values[values.interface_names.index('calibrated')]


motors_halted = None


def motor_state_cb(msg):
    global motors_halted
    motors_halted = msg.data
    node.get_logger().debug('motors halted = %d' % motors_halted)


pub_diag = None


def diagnostics(level, msg_short, msg_long):
    if level == 0:
        node.get_logger().info(msg_long)
    elif level == 1:
        node.get_logger().warning(msg_long)
    elif level == 2:
        node.get_logger().error(msg_long)
    d = DiagnosticArray()
    d.header.stamp = now().to_msg()
    ds = DiagnosticStatus()
    ds.level = bytes([level])
    ds.message = msg_long
    ds.name = msg_short
    d.status = [ds]
    pub_diag.publish(d)


def load_and_configure(name):
    """ROS 1's load_controller: parameters, load, configure. False (and nothing left loaded) on failure."""
    try:
        if not set_controller_parameters_from_param_files(node, CONTROLLER_MANAGER, name, param_files):
            node.get_logger().error('Could not set the parameters of %s from %s' % (name, param_files))
            return False
        if not load_controller(node, CONTROLLER_MANAGER, name).ok:
            node.get_logger().error('Could not load %s' % name)
            return False
        if not configure_controller(node, CONTROLLER_MANAGER, name).ok:
            node.get_logger().error('Could not configure %s' % name)
            unload(name)
            return False
        return True
    except Exception as e:
        node.get_logger().error('Loading %s: %s' % (name, e))
        return False


def controller_manager_up():
    """controller_manager's helpers wait forever for its services; not when it has gone (shutdown)."""
    client = node.create_client(SwitchController, CONTROLLER_MANAGER + '/switch_controller')
    try:
        if client.wait_for_service(timeout_sec=2.0):
            return True
        node.get_logger().error('%s is not available' % CONTROLLER_MANAGER)
        return False
    finally:
        node.destroy_client(client)


def switch(start, stop, strictness):
    if not controller_manager_up():
        return False
    try:
        return switch_controllers(node, CONTROLLER_MANAGER, stop, start, strictness, False, 5.0).ok
    except Exception as e:
        node.get_logger().error('Switching controllers (start %s, stop %s): %s' % (start, stop, e))
        return False


def unload(name):
    if not controller_manager_up():
        return
    try:
        unload_controller(node, CONTROLLER_MANAGER, name)
    except Exception as e:
        node.get_logger().error('Unloading %s: %s' % (name, e))


class HoldingController:
    def __init__(self, joint_name):
        self.joint_name = joint_name
        node.get_logger().debug('Loading holding controller: %s' % get_holding_name(joint_name))
        if load_and_configure(get_holding_name(joint_name)):
            node.get_logger().debug('Starting holding controller for joint %s.' % joint_name)
            switch([get_holding_name(joint_name)], [], STRICT)
            self.pub_cmd = node.create_publisher(Float64, '%s/command' % get_holding_name(joint_name), LATCHED)
        else:
            node.get_logger().error('Failed to load holding controller for joint %s.' % joint_name)
            raise Exception('Failure to load holding controller')

    def close(self, keep=False):  # ROS 1 __del__
        if keep:
            node.get_logger().info('Leaving %s active' % get_holding_name(self.joint_name))
        else:
            switch([], [get_holding_name(self.joint_name)], STRICT)
            unload(get_holding_name(self.joint_name))
        node.destroy_publisher(self.pub_cmd)

    def hold(self, position):
        # ROS 1 latched the command; here it waits (up to 5 s) for the controller's subscription.
        end = now() + Duration(seconds=5.0)
        while self.pub_cmd.get_subscription_count() == 0 and now() < end:
            rclpy.spin_once(node, timeout_sec=0.05)
        if self.pub_cmd.get_subscription_count() == 0:
            node.get_logger().warning('%s/command has no subscriber' % get_holding_name(self.joint_name))
        self.pub_cmd.publish(Float64(data=float(position)))


class StatusPub:
    def __init__(self):
        self.pub_status = node.create_publisher(String, 'calibration_status', 10)
        self.status = {}
        self.status['active'] = []
        self.status['done'] = []

    def publish(self, active=None):
        if active:
            self.status['active'] = active
        else:
            self.status['done'].extend(self.status['active'])
            self.status['active'] = []

        str = '====\n'
        str += 'Calibrating: %s\n' % ', '.join(self.status['active'])
        str += 'Calibrated: %s\n' % ', '.join(self.status['done'])
        self.pub_status.publish(String(data=str))


class CalibrateParallel:
    def __init__(self, joints, status):
        self.joints = []
        self.hold_controllers = []
        self.services = {}
        self.started = False
        self.status = status

        # spawn calibration controllers for all joints
        for j in joints:
            node.get_logger().debug('Loading controller: %s' % get_controller_name(j))
            if load_and_configure(get_controller_name(j)):
                # get service call to calibration controller to check calibration state
                service = '/%s/is_calibrated' % get_controller_name(j)
                node.get_logger().debug('Waiting for service: %s' % service)
                self.services[j] = node.create_client(QueryCalibrationState, service)
                while rclpy.ok() and not self.services[j].wait_for_service(timeout_sec=1.0):
                    node.get_logger().info('Waiting for service %s' % service)
                self.joints.append(j)
            else:
                node.get_logger().error('Failed to load calibration for joint %s. Skipping this joint' % j)

    def close(self, keep_holds=False):  # ROS 1 __del__
        # stop controllers that were started
        if self.started:
            switch([], [get_controller_name(j) for j in self.joints], BEST_EFFORT)

        # kill controllers that were loaded
        for j in self.joints:
            unload(get_controller_name(j))
            node.destroy_client(self.services[j])

        # (ROS 1: then the holding controllers were destroyed with this object)
        for h in self.hold_controllers:
            h.close(keep_holds)
        self.hold_controllers = []

    def joint_is_calibrated(self, j):
        if not self.started:
            # ROS 1's controllers: calibrated at load if the actuator had a zero offset, unless
            # force_calibration.
            if force_calibration:
                return False
            joints = joints_of(get_controller_name(j))
            return bool(joints) and all(joint_calibrated.get(n, 0.0) >= 0.5 for n in joints)
        future = self.services[j].call_async(QueryCalibrationState.Request())
        rclpy.spin_until_future_complete(node, future, timeout_sec=5.0)
        if future.result() is None:
            node.get_logger().warning('No answer from %s' % self.services[j].srv_name)
            return False
        return future.result().is_calibrated

    def is_calibrated(self):
        # check if joints are calibrated
        for j in self.joints:
            if self.joint_is_calibrated(j):
                node.get_logger().debug('joint %s is already calibrated' % j)
            else:
                node.get_logger().debug('joint %s needs to be calibrated' % j)
                return False
        return True

    def calibrate(self):
        # start all calibration controllers
        node.get_logger().debug('Start calibrating joints %s' % self.joints)
        if not switch([get_controller_name(j) for j in self.joints], [], STRICT):
            node.get_logger().error('Could not start the calibration controllers of %s (are their joints in '
                                    'commanded_joints?)' % self.joints)
        self.started = True

        # wait for joints to calibrate
        self.status.publish(self.joints)
        start_time = now()
        while not self.is_calibrated():
            if motors_halted and motors_halted == 1:
                diagnostics(2, 'Calibration on hold', 'Calibration is on hold because motors are halted. Enable the run-stop')
                start_time = now()
                sleep(1.0)
            elif now() > start_time + Duration(seconds=30.0):  # time for spine to go up is 29 seconds
                diagnostics(2, 'Calibration stuck', 'Joint %s is taking a long time to calibrate. It might be stuck and need some human help' % self.joints)
                sleep(1.0)
            sleep(0.1)

        node.get_logger().debug('Stop calibration controllers for joints %s' % self.joints)
        switch([], [get_controller_name(j) for j in self.joints], BEST_EFFORT)

        # hold joints in place
        node.get_logger().debug('Loading holding controllers for joints %s' % self.joints)
        self.hold_controllers = []
        for j in self.joints:
            if j in hold_position:
                holder = HoldingController(j)
                holder.hold(hold_position[j])
                self.hold_controllers.append(holder)
        self.status.publish()


class CalibrateSequence:
    def __init__(self, sequence, status):
        self.status = status

        # create CalibrateParallel for all groups in sequence
        self.groups = []
        for s in sequence:
            self.groups.append(CalibrateParallel(s, status))

    def close(self, keep_holds=False):
        for g in self.groups:
            g.close(keep_holds)
        self.groups = []

    def is_calibrated(self):
        # check if all groups in sequence are calibrated
        for g in self.groups:
            if not g.is_calibrated():
                return False
        return True

    def calibrate(self):
        # Check if this sequence needs calibration
        if self.is_calibrated():
            return True

        # calibrate all groups in sequence
        for g in self.groups:
            g.calibrate()


def main():
    global node, pub_diag, force_calibration, keep_holding, param_files, controller_params
    # ROS 1: disable_signals=True, so that the cleanup below runs on Ctrl-C.
    rclpy.init(args=sys.argv, signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('calibrate_pr2')
    node.create_subscription(JointState, 'joint_states', joint_states_cb, 10)
    node.create_subscription(DynamicJointState, 'dynamic_joint_states', dynamic_joint_states_cb, 10)
    node.create_subscription(Bool, 'pr2_ethercat/motors_halted', motor_state_cb, LATCHED)
    pub_diag = node.create_publisher(DiagnosticArray, '/diagnostics', 10)

    torso = arm = gripper = head = caster = torso_holder = None
    imustatus = True
    joints_status = False
    recalibrate = False
    interrupted = False
    running_controllers = []
    pub_calibrated = None
    try:
        calibration_start_time = now()

        # parse options
        allowed_flags = ['alpha-casters', 'alpha-head', 'alpha2b-head', 'arms=', 'force_calibration', 'recalibrate',
                         'keep_holding']
        opts, args = getopt.gnu_getopt(rclpy.utilities.remove_ros_args(sys.argv), 'h', allowed_flags)
        caster_list = ['caster_fl', 'caster_fr', 'caster_bl', 'caster_br']
        head_list = ['head_pan', 'head_tilt']
        arms = 'auto'
        for o, a in opts:
            if o == '-h':
                node.get_logger().info('Flags: ' + ' '.join(['--' + f for f in allowed_flags]))
                sys.exit(0)
            elif o == '--alpha-casters':
                caster_list = ['caster_fl_alpha2', 'caster_fr_alpha2', 'caster_bl_alpha2', 'caster_br_alpha2']
            elif o == '--alpha-head':
                head_list = ['head_pan_alpha2', 'head_tilt']
            elif o == '--alpha2b-head':
                head_list = ['head_pan_alpha2', 'head_tilt_alpha2b']
            elif o == '--arms':
                arms = a
            elif o == '--force_calibration':
                force_calibration = True
            elif o == '--recalibrate':
                recalibrate = True
                force_calibration = True
            elif o == '--keep_holding':
                keep_holding = True

        if recalibrate and keep_holding:
            print('--keep_holding cannot be used with --recalibrate (it starts the stopped controllers again)')
            sys.exit(1)

        if arms not in ['both', 'none', 'left', 'right', 'auto']:
            print('Arms must be "both", "none", "left", "right", or "auto"')
            sys.exit(1)

        # controller configuration (ROS 1: two files, loaded onto the parameter server)
        if len(args) < 2:
            node.get_logger().info('No yaml files specified for calibration and holding controllers, using defaults')
            param_files = [get_package_share_directory('pr2_ros2_control') + '/config/calibration_controllers.yaml']
        else:
            param_files = args[1:]
        for f in param_files:
            with open(f) as fh:
                for name, value in (yaml.safe_load(fh) or {}).items():
                    if isinstance(value, dict) and 'ros__parameters' in value:
                        controller_params[name.lstrip('/')] = value['ros__parameters']

        # status publishing
        if not recalibrate:
            pub_calibrated = node.create_publisher(Bool, 'calibrated', LATCHED)
            pub_calibrated.publish(Bool(data=False))
        status = StatusPub()

        # Auto arm selection, determined based on which joints exist.
        if arms == 'auto':
            started_waiting = now()
            while now() <= started_waiting + Duration(seconds=50.0):
                if last_joint_states:
                    break
                rclpy.spin_once(node, timeout_sec=0.1)
            js = last_joint_states
            if not js:
                node.get_logger().warning('Could not do auto arm selection because no joint state was received')
                arms = 'both'
            else:
                if 'r_shoulder_pan_joint' in js.name and 'l_shoulder_pan_joint' in js.name:
                    arms = 'both'
                elif 'r_shoulder_pan_joint' in js.name:
                    arms = 'right'
                elif 'l_shoulder_pan_joint' in js.name:
                    arms = 'left'
                else:
                    arms = 'none'
            node.get_logger().info('Arm selection was set to "auto".  Chose to calibrate using "%s"' % arms)

        # The joints' calibrated states, for is_calibrated before the controllers are started.
        if not force_calibration:
            started_waiting = now()
            while not joint_calibrated and now() <= started_waiting + Duration(seconds=50.0):
                rclpy.spin_once(node, timeout_sec=0.1)
            if not joint_calibrated:
                node.get_logger().warning('No /dynamic_joint_states received: calibrating every joint')

        # define calibration sequence objects
        torso = CalibrateSequence([['torso_lift']], status)
        gripper_list = []
        arm_list = []
        if arms == 'both':
            arm_list = [['r_shoulder_pan', 'l_shoulder_pan'], ['r_elbow_flex', 'l_elbow_flex'],
                        ['r_upper_arm_roll', 'l_upper_arm_roll'], ['r_shoulder_lift', 'l_shoulder_lift'],
                        ['r_forearm_roll', 'r_wrist', 'l_forearm_roll', 'l_wrist']]
            gripper_list = ['r_gripper', 'l_gripper']
        if arms == 'left':
            arm_list = [['l_shoulder_pan'], ['l_elbow_flex'], ['l_upper_arm_roll'], ['l_shoulder_lift'], ['l_forearm_roll', 'l_wrist']]
            gripper_list = ['l_gripper']
        if arms == 'right':
            arm_list = [['r_shoulder_pan'], ['r_elbow_flex'], ['r_upper_arm_roll'], ['r_shoulder_lift'], ['r_forearm_roll', 'r_wrist']]
            gripper_list = ['r_gripper']
        arm = CalibrateSequence(arm_list, status)
        gripper = CalibrateSequence([gripper_list], status)
        head = CalibrateSequence([head_list, ['laser_tilt']], status)
        caster = CalibrateSequence([caster_list], status)

        # if recalibrating, stop all running controllers first
        if recalibrate:
            controller_list = list_controllers(node, CONTROLLER_MANAGER).controller
            running_controllers = [c.name for c in controller_list
                                   if c.state == 'active' and not c.name.startswith('cal_')]
            print('Running controllers : ', running_controllers)
            if not switch([], running_controllers, STRICT):
                print('Failed to stop controllers')
                sys.exit(1)

        # calibrate imu and torso
        if not torso.is_calibrated():
            node.get_logger().info('Calibrating imu')
            status.publish(['imu'])
            imu_calibrate_srv = node.create_client(Empty, 'torso_lift_imu/calibrate')
            while rclpy.ok() and not imu_calibrate_srv.wait_for_service(timeout_sec=10.0):
                node.get_logger().info('Waiting for service torso_lift_imu/calibrate')
            future = imu_calibrate_srv.call_async(Empty.Request())
            rclpy.spin_until_future_complete(node, future)
            if future.result() is not None:
                status.publish()
                # only calibrate torso when imu calibration succeeds
            else:
                imustatus = False
            node.get_logger().info('Calibrating imu finished')
        else:
            node.get_logger().info('Not calibrating imu')

        # calibrate torso
        torso.calibrate()

        # calibrate arms
        if not arm.is_calibrated():
            torso_holder = HoldingController('torso_lift')
            torso_holder.hold(0.25)
            sleep(5.0)
            node.get_logger().info('Moving up spine to allow arms to calibrate')
            arm.calibrate()
            node.get_logger().info('Moving down spine after arm calibration')
            torso_holder.hold(0.01)
            sleep(20.0)

        # calibrate rest of robot
        gripper.calibrate()
        head.calibrate()
        caster.calibrate()

        joints_status = True
        status.publish()

    except KeyboardInterrupt:
        interrupted = True
        node.get_logger().error('Calibration interrupted')
    except SystemExit:
        interrupted = True  # -h, bad --arms: no spinning afterwards
        raise
    except Exception as e:
        node.get_logger().error('Calibration failed: %s' % str(e))

    finally:
        node.get_logger().info('Bringing down calibration node')

        # ROS 1: del arm, gripper, torso, torso_holder, caster, head (their destructors). With
        # --keep_holding and a complete calibration, the hold controllers stay active (D69).
        keep = keep_holding and joints_status and not interrupted
        for s in (arm, gripper, torso, torso_holder, caster, head):
            if s is not None:
                s.close(keep)

        if not imustatus and not joints_status:
            node.get_logger().error('Both mechanism and IMU calibration failed')
        elif not joints_status:
            node.get_logger().error('IMU calibration complete, but mechanism calibration failed')
        elif not imustatus:
            node.get_logger().error('Mechanism calibration complete, but IMU calibration failed.')
        else:
            node.get_logger().info('Calibration completed in %f sec' % ((now() - calibration_start_time).nanoseconds * 1e-9))

        if recalibrate and running_controllers:
            if not switch(running_controllers, [], STRICT):
                print('Could not start previously running controllers')

        if not recalibrate and not interrupted:
            if joints_status and pub_calibrated:
                pub_calibrated.publish(Bool(data=True))
            try:
                rclpy.spin(node)
            except KeyboardInterrupt:
                pass
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
