# Sounds of the launch's cues (D64)

`shutdown/`: `sound.launch.py` plays one of these at random when the launch stops (Ctrl-C of
`pr2.launch.py`). Any `.wav` added here joins the draw; keep it under 3.2 s (the player stops it at
3.5 s, before `pr2b_run.py` gives up on c2 at 4 s).

All are **CC0 1.0** (public domain dedication) on Freesound, taken from the site's MP3 preview on
2026-12-02, then trimmed to at most 3.2 s, cut below 300 Hz (the speaker cannot play it), faded out
and set to a -6 dBFS peak, as 24 kHz mono 16-bit:

| File | Freesound sound | Author | Taken from (s) |
| --- | --- | --- | --- |
| `scream_mikimo_249841.wav` | [Man falling.](https://freesound.org/people/mikimo/sounds/249841/) | mikimo | 0.15 to 3.3 |
| `scream_johnsonbrandediting_243377.wav` | [human male scream 1](https://freesound.org/people/JohnsonBrandEditing/sounds/243377/) | JohnsonBrandEditing | 0.2 to 3.4 |
| `scream_johnsonbrandediting_243381.wav` | [human male scream 3](https://freesound.org/people/JohnsonBrandEditing/sounds/243381/) | JohnsonBrandEditing | 0.05 to 2.4 |
| `scream_johnsonbrandediting_243380.wav` | [human male scream 4](https://freesound.org/people/JohnsonBrandEditing/sounds/243380/) | JohnsonBrandEditing | 0.25 to 2.3 |

Do not add film, music or sound library recordings here (the Wilhelm or Howie scream, film music):
they are not free to share. The ready sound is such a file, so it is not in the repository:
`pr2.launch.py ready_sound:=<file>`, by default `~/pr2_sounds/ready.wav`, and without it
sound_play's built-in bell.
