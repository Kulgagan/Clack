"""The film's clock. Picture (film.py) and sound (sound.py) both read their times from here, so a
sound can never drift off its picture. Seconds; the film runs at 30 fps."""
import os
FPS = 30
END = 18.0

# 1. Stuck: a waiting wheel ticks, stalls, and the buddy flies through it. The wheel becomes its halo.
TICKS = [.10, .23, .36, .49, .62, .84, 1.16]
ENTER, HOOK = .08, 1.40
STUCK_OUT = 1.42

# 2. Just ask: the buddy listens, then does four things
ASK = 1.98
LISTEN = (2.16, 3.0)
LAND = [3.06, 3.62, 4.16, 4.72]                 # each card lands on the wall ...
CLICK = [3.32, 3.86, 4.40, 4.96]                # ... and the buddy does its job
ASK_OUT = 5.62

# 3. Free: the cards roll over into a price drum
FLIP = 5.66
STEP1, STEP2 = 6.72, 7.16
FLICK, ZERO = 7.56, 9.34
# 4. Offline: the $0 row becomes the Wi-Fi switch
MORPH = 10.24
WIFI = [10.42, 10.50, 10.58, 10.66]             # dot and arcs rise
OFF = 11.12
DROP = [11.20, 11.31, 11.42]                    # arcs sink, outer first
OFFLINE = 11.58
# 5. Private: pull back, it was on your Mac all along; the lid closes
PULL = (12.72, 14.30)
MAC = 13.16 if os.environ.get('FORMAT') == 'wide' else 12.98    # wide: once the camera is far enough back to hold the line
CLOSE = (14.52, 15.20)
CLACK = 15.20
# 6. Logo on the lid
LOGO = 15.42
LETTERS = [15.52, 15.60, 15.68, 15.76, 15.84]
SOON = 16.08
GLARE = (16.16, 17.00)
WORDS = [16.48, 16.66, 16.84]
