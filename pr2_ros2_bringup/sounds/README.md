# Sounds of the launch's cues (D64)

The launch plays its sounds from `~/pr2_sounds/`, a folder per cue (`waiting/`, `ding/`, `ready/`,
`shutdown/`, D70; see the README.md there). This folder keeps the free ones under version control:
copy `ding.wav` to `~/pr2_sounds/ding/` and `shutdown/*.wav` to `~/pr2_sounds/shutdown/` on a new
machine. They are not installed and not read by the launch.

`shutdown/`: `sound.launch.py` plays one of the files in `~/pr2_sounds/shutdown/` at random when the
launch stops (Ctrl-C of `pr2.launch.py`). Any `.wav` added there joins the draw; keep it under 3.2 s
(the player stops it at 3.5 s, before `pr2b_run.py` gives up on c2 at 4 s).

All are **CC0 1.0** (public domain dedication) on Freesound, taken from the site's MP3 preview on
2026-12-02, then trimmed to at most 3.2 s, cut below 300 Hz (the speaker cannot play it), faded out
and set to a -6 dBFS peak, as 24 kHz mono 16-bit:

| File | Freesound sound | Author | Taken from (s) |
| --- | --- | --- | --- |
| `scream_mikimo_249841.wav` | [Man falling.](https://freesound.org/people/mikimo/sounds/249841/) | mikimo | 0.15 to 3.3 |
| `scream_johnsonbrandediting_243377.wav` | [human male scream 1](https://freesound.org/people/JohnsonBrandEditing/sounds/243377/) | JohnsonBrandEditing | 0.2 to 3.4 |
| `scream_johnsonbrandediting_243381.wav` | [human male scream 3](https://freesound.org/people/JohnsonBrandEditing/sounds/243381/) | JohnsonBrandEditing | 0.05 to 2.4 |
| `scream_johnsonbrandediting_243380.wav` | [human male scream 4](https://freesound.org/people/JohnsonBrandEditing/sounds/243380/) | JohnsonBrandEditing | 0.25 to 2.3 |
| `scream_wilhelm_craigsmith_675810.wav` | [S38-01 Man eaten by alligator; screams [Wilhelm screams]](https://freesound.org/s/675810/) | craigsmith | 30.71 to 32.15 |

The Wilhelm scream (2026-12-09) is the fifth of the six screams of the original 1951 recording session
(Sunset Editorial's sound effects tapes), which Craig Smith digitized and released as CC0 in 2023. The
session's MP3 preview was decoded on c2 with GStreamer and cut to that scream (1.44 s).

Do not add other film, music or sound library recordings here (the Howie scream, film music):
they are not free to share. The ready sound is such a file, so it is not in the repository:
`pr2.launch.py ready_sound:=<file or folder>`, by default `~/pr2_sounds/ready/`, and without one
sound_play's built-in bell.

The waiting music (D67), looped by `pr2.launch.py` until the robot is ready, is also kept outside
the repository, for its size: `waiting_sound:=<file or folder>`, by default `~/pr2_sounds/waiting/`,
and without one no music. It is "Local Forecast - Elevator" by Kevin MacLeod (incompetech.com), licensed
under Creative Commons: By Attribution 4.0 (credit it when it is played in public recordings),
converted to 24 kHz mono and high-passed at 250 Hz.

`ding.wav` (D67): the elevator's arrival ding-dong before the ready sound, synthesized by
`make_ding.py` (`python3 make_ding.py ding.wav`), so free like the code. Overlapping tones, bright
overtones or a level near full scale overdrive the speaker; the script's defaults avoid them.
