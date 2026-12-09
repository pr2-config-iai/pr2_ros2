#!/usr/bin/env python3
"""Plays the launch's sound cues on the speaker (D64).

All sounds live in ~/pr2_sounds/, one folder per cue (waiting/, ding/, ready/, shutdown/; see its
README.md). Every --sound, --ready, --ding and --sounds takes a file or a folder: of a folder, one
file is drawn at random each time, so a file dropped into the folder joins the draw and an empty
folder silences the cue. They stay outside the repository (they need not be free to share); the
home directory is shared, so c2 finds them at the same path.

    sound_cue.py ready [--sound ~/pr2_sounds/ready] [--timeout 30]
        Plays the sound through sound_play (the action /sound_play, on c2) and waits until it has
        played; without one, sound_play's built-in bell (NEEDS_UNPLUGGING). Any format
        sound_play's GStreamer can decode.

    sound_cue.py waiting [--sound ~/pr2_sounds/waiting] [--ready ~/pr2_sounds/ready]
                         [--ding ~/pr2_sounds/ding] [--pause 0.8] [--volume 0.5] [--timeout 30]
        Loops --sound through sound_play while the robot comes up, then on SIGUSR1 plays --ding (the
        elevator has arrived), waits --pause seconds and plays --ready as `ready` does: sound_play
        plays one sound at a time, so the ding ends the loop. On
        SIGINT or SIGTERM it stops the loop and exits. (A looping goal succeeds at once and the loop
        goes on, as in ROS 1, so it is stopped with a PLAY_STOP goal, not by cancelling.) pr2.launch.py starts this at once and sends
        SIGUSR1 once all controllers have started, SIGTERM when they did not. Waits for sound_play as
        long as it takes (c2 comes up over ssh). Without a --sound, only the ready sound.

    sound_cue.py on-stop [--sounds ~/pr2_sounds/shutdown] [--device default:CARD=Speaker]
        Waits for SIGINT or SIGTERM, then plays one .wav, at random, from --sounds with
        aplay, straight to the speaker, and exits. sound.launch.py runs this next to sound_play: on
        Ctrl-C, sound_play stops too, so this does not go through it.

A missing sound_play, speaker, aplay or sound is reported and skipped: a cue never stops the launch.
"""
import argparse
import os
import random
import signal
import subprocess
import sys
import threading
import time

SOUNDS = '~/pr2_sounds'
# Below pr2b_run.py's stop timeout (4 s), with the longest sound (3.2 s, sounds/README.md) inside it.
APLAY_TIMEOUT = 3.5


def candidates(path, suffix=''):
    """The files of a sound argument: the file itself, or the files of the folder (hidden files and
    .md left out, only *suffix if given)."""
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.isdir(path):
        return sorted(os.path.join(path, f) for f in os.listdir(path)
                      if not f.startswith('.') and not f.endswith('.md') and f.endswith(suffix)
                      and os.path.isfile(os.path.join(path, f)))
    return [path] if os.path.isfile(path) else []


def pick(path, suffix=''):
    """One file of a sound argument, at random; the path itself if there is none (reported missing)."""
    files = candidates(path, suffix)
    return random.choice(files) if files else os.path.abspath(os.path.expanduser(path))


def sound_request(sound, command, volume):
    """A SoundRequest for the file, or for the built-in bell when it is missing."""
    from sound_play_msgs.msg import SoundRequest
    if os.path.isfile(sound):
        return SoundRequest(sound=SoundRequest.PLAY_FILE, command=command, volume=volume, arg=sound)
    return SoundRequest(sound=SoundRequest.NEEDS_UNPLUGGING, command=command, volume=volume)


def send_goal(node, client, request, timeout):
    """Sends the request to sound_play's action; the goal handle, or None if it was not accepted."""
    import rclpy
    from sound_play_msgs.action import SoundRequest as SoundRequestAction
    goal = SoundRequestAction.Goal()
    goal.sound_request = request
    sent = client.send_goal_async(goal)
    rclpy.spin_until_future_complete(node, sent, timeout_sec=timeout)
    handle = sent.result()
    if handle is None or not handle.accepted:
        return None
    return handle


def play_ready(node, client, sound, timeout, stop=None, what='the ready sound'):
    """Plays the sound (the bell without it) and waits until it has played, or until stop."""
    import rclpy
    from sound_play_msgs.msg import SoundRequest
    if os.path.isfile(sound):
        node.get_logger().info(f'Playing {sound}')
    else:
        node.get_logger().info(f'No {sound}, playing the built-in bell')
    handle = send_goal(node, client, sound_request(sound, SoundRequest.PLAY_ONCE, 1.0), timeout)
    if handle is None:
        node.get_logger().warning(f'sound_play did not accept {what}')
        return
    result = handle.get_result_async()
    end = time.monotonic() + timeout
    while not result.done() and time.monotonic() < end and not (stop and stop.is_set()):
        rclpy.spin_once(node, timeout_sec=0.1)


def ready(sound, timeout):
    """Plays the ready sound, or the built-in bell without it, through sound_play's action."""
    sound = pick(sound)
    import rclpy
    from rclpy.action import ActionClient
    from sound_play_msgs.action import SoundRequest as SoundRequestAction

    rclpy.init()
    node = rclpy.create_node('sound_cue')
    client = ActionClient(node, SoundRequestAction, 'sound_play')
    try:
        if not client.wait_for_server(timeout_sec=timeout):
            node.get_logger().warning('sound_play is not running, no ready sound')
            return 0
        play_ready(node, client, sound, timeout)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


def waiting(sound, ready_sound, ding, pause, volume, timeout):
    """Loops the waiting sound until SIGUSR1 (then the ding, a pause and the ready sound) or
    SIGINT/SIGTERM (then silence)."""
    sound, ready_sound, ding = pick(sound), pick(ready_sound), pick(ding)
    is_ready, stop = threading.Event(), threading.Event()
    signal.signal(signal.SIGUSR1, lambda *_: is_ready.set())
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    import rclpy
    from rclpy.action import ActionClient
    from rclpy.signals import SignalHandlerOptions
    from sound_play_msgs.action import SoundRequest as SoundRequestAction
    from sound_play_msgs.msg import SoundRequest

    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('sound_cue_waiting')
    client = ActionClient(node, SoundRequestAction, 'sound_play')
    loop = None
    try:
        while not client.wait_for_server(timeout_sec=0.5):
            if stop.is_set():
                return 0
        if not is_ready.is_set():
            if os.path.isfile(sound):
                node.get_logger().info(f'Looping {sound} until the robot is ready')
                loop = send_goal(node, client, sound_request(sound, SoundRequest.PLAY_START, volume), timeout)
                if loop is None:
                    node.get_logger().warning('sound_play did not accept the waiting sound')
            else:
                node.get_logger().info(f'No {sound}, no waiting sound')
            while not (is_ready.is_set() or stop.is_set()):
                rclpy.spin_once(node, timeout_sec=0.2)
        if stop.is_set():
            if loop is not None:
                stopped = send_goal(node, client, sound_request(sound, SoundRequest.PLAY_STOP, volume), 1.0)
                if stopped is not None:
                    rclpy.spin_until_future_complete(node, stopped.get_result_async(), timeout_sec=1.0)
            return 0
        # Each goal stops what sound_play is playing: the ding ends the loop.
        if os.path.isfile(ding):
            play_ready(node, client, ding, timeout, stop, 'the ding')
            stop.wait(pause)
        if not stop.is_set():
            play_ready(node, client, ready_sound, timeout, stop)
        return 0
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


def on_stop(sounds_path, device):
    """Blocks until SIGINT or SIGTERM, then plays a random shut down sound with aplay."""
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    sounds = candidates(sounds_path, '.wav')  # aplay plays WAV only
    if not sounds:
        print(f'sound_cue: no shut down sounds (.wav) in {sounds_path}', file=sys.stderr)
    while not stop.wait(1.0):
        pass
    if not sounds:
        return 0
    try:
        subprocess.run(['aplay', '-q', '-D', device, random.choice(sounds)], timeout=APLAY_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f'sound_cue: could not play the shut down sound: {error}', file=sys.stderr)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    r = sub.add_parser('ready', help='play the ready sound now, through sound_play')
    r.add_argument('--sound', default=SOUNDS + '/ready', help='file or folder (default: %(default)s)')
    r.add_argument('--timeout', type=float, default=30.0, help='seconds to wait for sound_play and the sound')
    w = sub.add_parser('waiting', help='loop a sound until SIGUSR1, then play the ready sound')
    w.add_argument('--sound', default=SOUNDS + '/waiting', help='looped file or folder (default: %(default)s)')
    w.add_argument('--ready', default=SOUNDS + '/ready', help='ready file or folder (default: %(default)s)')
    w.add_argument('--ding', default=SOUNDS + '/ding', help='played when ready, before --ready (default: %(default)s)')
    w.add_argument('--pause', type=float, default=0.8, help='seconds between the ding and --ready (default: %(default)s)')
    w.add_argument('--volume', type=float, default=0.5, help='volume of the loop, 0 to 1 (default: %(default)s)')
    w.add_argument('--timeout', type=float, default=30.0, help='seconds to wait for a goal and the ready sound')
    s = sub.add_parser('on-stop', help='play a random shut down sound on SIGINT or SIGTERM, with aplay')
    s.add_argument('--sounds', default=SOUNDS + '/shutdown', help='.wav file or folder (default: %(default)s)')
    s.add_argument('--device', default='default:CARD=Speaker', help='ALSA device (aplay -L)')
    args = parser.parse_args()
    if args.mode == 'ready':
        return ready(args.sound, args.timeout)
    if args.mode == 'waiting':
        return waiting(args.sound, args.ready, args.ding, args.pause, args.volume, args.timeout)
    return on_stop(args.sounds, args.device)


if __name__ == '__main__':
    sys.exit(main())
