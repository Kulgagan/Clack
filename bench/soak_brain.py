"""The brain for bench/soak.py: exactly clack_brain, but what it says is played as silence.

Calls: clack_brain.__main__.main. Needs: the same arguments. Used by: soak.py.
"""

import numpy as np

from clack_brain.__main__ import main
from clack_brain.tts import player

real = player.AudioPlayer.enqueue
player.AudioPlayer.enqueue = lambda self, tag, audio: real(self, tag, np.zeros_like(audio))
main()
