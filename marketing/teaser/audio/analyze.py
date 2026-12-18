#!/usr/bin/env python3
"""analyze.py: look at the sound without hearing it: spectrogram, short-term loudness and stereo
balance over time, with every cue marked. -> out/sfx-analysis.png"""
import json, os, sys
import numpy as np, soundfile as sf
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy import signal
here = os.path.dirname(os.path.abspath(__file__))
x, sr = sf.read(os.path.join(here, 'teaser-sfx.wav'))
cues = json.load(open(os.path.join(here, 'cues.json')))
m = x.mean(1)
f, t, S = signal.spectrogram(m, sr, nperseg=2048, noverlap=1792)
fig, ax = plt.subplots(4, 1, figsize=(30, 15), sharex=True, gridspec_kw={'height_ratios': [3, 1.2, 1, 1]})
ax[0].pcolormesh(t, f, 10 * np.log10(S + 1e-14), vmin=-120, vmax=-40, shading='auto', cmap='magma')
ax[0].set_yscale('symlog', linthresh=300); ax[0].set_ylim(30, 20000)
hop = 480; n = len(m) // hop
def rms(sig): return np.array([np.sqrt(np.mean(sig[i*hop:(i+1)*hop]**2)) for i in range(n)])
tt = np.arange(n) * hop / sr
ax[1].plot(tt, 20*np.log10(rms(m)+1e-9), lw=0.8); ax[1].set_ylim(-70, 0); ax[1].grid(True); ax[1].set_ylabel('RMS dB')
hi = signal.sosfilt(signal.butter(4, 6000/(sr/2), 'highpass', output='sos'), m)
ax[2].plot(tt, 20*np.log10(rms(hi)+1e-9), lw=0.8, color='purple'); ax[2].set_ylim(-80, -10); ax[2].grid(True); ax[2].set_ylabel('>6k dB')
bal = 20*np.log10((rms(x[:,1])+1e-9)/(rms(x[:,0])+1e-9))
ax[3].plot(tt, np.clip(bal, -12, 12), lw=0.8, color='green'); ax[3].set_ylim(-12, 12); ax[3].grid(True); ax[3].set_ylabel('R-L dB')
for e in cues['events']:
    for a in ax[:2]:
        a.axvline(e['t'], color='cyan', alpha=0.25, lw=0.6)
    ax[1].text(e['t'], -5 - 8 * (hash(e['type']) % 6), e['type'], fontsize=7, rotation=90, va='top')
ax[3].set_xticks(np.arange(0, cues['film'] + 0.01, 0.25))
plt.tight_layout(); os.makedirs('out', exist_ok=True); plt.savefig('out/sfx-analysis.png', dpi=55)
print('saved out/sfx-analysis.png')
