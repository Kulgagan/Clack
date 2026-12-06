"""A fast preview of the cut, made by ffmpeg alone from the same edit as post/assemble.py.

  python3 post/preview.py            # -> signal-lost-preview.mp4 (1920x1080, letterboxed, with audio/mix.wav)
  python3 post/preview.py --print    # only print the ffmpeg command

One filter graph: the image sequences trimmed and concatenated in EDIT order (the card cropped out of its
letterbox; a labelled slate for any shot not rendered yet), the RGBA overlays laid in at their film frames
(blended in RGB, straight alpha, as the browser drew them), the head (if any) trimmed off, a vignette, the film's look (post/look.cube, from
post/look_lut.py), the letterbox and the mix. No halation, bloom or grain: this is for timing, sync and the
cut, in about a minute instead of the full grade's ten.
"""
import os, sys, subprocess, shlex
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from assemble import EDIT, PRE, START, OVERLAYS, SEQ, ROOT, W, H, BAR, src_path

FONT = os.path.join(ROOT, "..", "launch-video", "assets", "fonts", "SFNS.ttf")
LUT = os.path.join(HERE, "look.cube")


def runs(frames):
    """[1,2,3,7,8] -> [(1,3),(7,2)]: contiguous (first, count) runs."""
    out = []
    for f in frames:
        if out and f == out[-1][0] + out[-1][1]: out[-1][1] += 1
        else: out.append([f, 1])
    return [tuple(r) for r in out]


def build(out):
    args, chains, labels = ["ffmpeg", "-v", "error", "-stats", "-y"], [], []
    k = 0
    for name, n in EDIT:
        frames = list(range(1, n + 1)) if isinstance(n, int) else n
        for a, cnt in runs(frames):
            pat = src_path(name, 0).replace("0000.png", "%04d.png")
            have = all(os.path.exists(src_path(name, i)) for i in range(a, a + cnt))
            if have:
                args += ["-framerate", "24", "-start_number", str(a), "-i", pat]
                crop = f",crop={W}:{H}:0:{BAR}" if name == "card" else ""
                chains.append(f"[{k}:v]trim=end_frame={cnt},setpts=PTS-STARTPTS{crop},format=rgb48le,setsar=1[s{k}]")
            else:
                args += ["-f", "lavfi", "-i", f"color=c=0x0e0e10:s={W}x{H}:r=24:d={cnt / 24:.6f}"]
                chains.append(f"[{k}:v]drawtext=fontfile={FONT}:text='{name} {a}-{a + cnt - 1} (not rendered yet)':"
                              f"x=40:y=30:fontsize=28:fontcolor=0x787880,format=rgb48le,setsar=1[s{k}]")
            labels.append(f"[s{k}]"); k += 1
    chains.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[c0]")
    cur = "c0"
    for j, (seq, first, n) in enumerate(OVERLAYS):
        args += ["-framerate", "24", "-start_number", "1", "-i", os.path.join(SEQ, seq, "%04d.png")]
        chains.append(f"[{k}:v]trim=end_frame={n},setpts=PTS-STARTPTS+{(first - 1 + PRE) / 24:.6f}/TB,format=rgba[o{j}]")
        chains.append(f"[{cur}][o{j}]overlay=eof_action=pass:format=rgb[c{j + 1}]")
        cur = f"c{j + 1}"; k += 1
    # the sources start PRE frames before the edit clock's 0 (the overlays are laid on it), the film START frames in
    chains.append(f"[{cur}]trim=start_frame={START},setpts=PTS-STARTPTS,vignette=angle=PI/8,lut3d=file={LUT}:interp=tetrahedral,"
                  f"pad=1920:1080:0:{BAR}:black,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]")
    args += ["-i", os.path.join(ROOT, "audio", "mix.wav"), "-filter_complex", ";".join(chains),
             "-map", "[v]", "-map", f"{k}:a", "-r", "24", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-tune", "film", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
             "-color_range", "tv", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out]
    return args


if __name__ == "__main__":
    out = os.path.join(ROOT, "signal-lost-preview.mp4")
    cmd = build(out)
    if "--print" in sys.argv: print(shlex.join(cmd)); sys.exit()
    if not os.path.exists(LUT): subprocess.run([sys.executable, os.path.join(HERE, "look_lut.py")], check=True)
    subprocess.run(cmd, check=True)
    print("wrote", out)
