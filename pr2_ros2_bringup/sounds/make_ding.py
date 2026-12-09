"""Synthesizes the elevator arrival ding (D67): struck bell tones with inharmonic partials,
24 kHz mono 16-bit, at --peak dBFS.

    python3 make_ding.py ding.wav     # the ding-dong in the repository: E6, then C6

The defaults are the user's choice, heard on the robot: two tones one after the other, the first
stopped when the second starts, with soft overtones and well below full scale. Tones that ring
together (a chord), bright overtones or -6 dBFS overdrive the speaker.

    python3 make_ding.py bell.wav --notes 1046.5@0 --duration 1.8 --brightness 1 --peak -6   # one bell tone
"""
import argparse
import wave

import numpy as np

RATE = 24000
# (frequency ratio, amplitude, decay time constant in s at decay 1): higher partials die faster
PARTIALS = [(1.0, 1.0, 0.55), (2.0, 0.35, 0.30), (2.76, 0.22, 0.18), (4.07, 0.10, 0.10), (5.40, 0.05, 0.07)]


def tone(t, f, decay, brightness):
    x = np.zeros_like(t)
    for i, (r, a, tau) in enumerate(PARTIALS):
        x += a * brightness ** i * np.exp(-t / (tau * decay)) * np.sin(2 * np.pi * f * r * t)
    return x * np.minimum(t / 0.003, 1.0) * (t >= 0)    # 3 ms attack, no click


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('out')
    p.add_argument('--notes', nargs='+', default=['1318.5@0', '1046.5@0.45'], help='frequency@start (Hz@s), played in turn')
    p.add_argument('--duration', type=float, default=2.2, help='s')
    p.add_argument('--decay', type=float, default=1.0, help='scales how long the tones ring')
    p.add_argument('--peak', type=float, default=-12.0, help='peak level, dBFS')
    p.add_argument('--overlap', action='store_true', help='let each tone ring on under the next (default: stop it in 40 ms)')
    p.add_argument('--brightness', type=float, default=0.3, help='scales the upper partials (<1: softer)')
    a = p.parse_args()
    t = np.arange(int(RATE * a.duration)) / RATE
    notes = [(float(f), float(s)) for f, s in (n.split('@') for n in a.notes)]
    x = np.zeros_like(t)
    for i, (f, s) in enumerate(notes):
        y = tone(t - s, f, a.decay, a.brightness)
        if not a.overlap and i + 1 < len(notes):
            y *= np.clip((notes[i + 1][1] - t) / 0.04, 0.0, 1.0)
        x += y
    x *= np.minimum((a.duration - t) / 0.05, 1.0)       # 50 ms fade at the end
    x = x / np.abs(x).max() * 10 ** (a.peak / 20)
    with wave.open(a.out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((x * 32767).astype('<i2').tobytes())


if __name__ == '__main__':
    main()
