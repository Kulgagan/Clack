"""Fetch CC0 Poly Haven textures/HDRIs used by the film (2k)."""
import json, os, sys, urllib.request
TEX = ["caban", "jogging_melange", "dirty_carpet", "concrete_panels", "fabric_pattern_07", "floral_jacquard",
       "concrete_floor_worn_001", "gravel_stones", "rusty_metal_02"]   # + the station (s00)
HDRI = ["neuer_zollhof", "dresden_station_night"]
MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough", "Displacement": "disp"}
here = os.path.dirname(os.path.abspath(__file__))
def get(url): return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "asset-fetch/1.0"}), timeout=120).read()
for t in TEX:
    files = json.loads(get(f"https://api.polyhaven.com/files/{t}"))
    for m, short in MAPS.items():
        if m not in files: continue
        f = files[m]["2k"]; f = f.get("jpg") or f.get("png")
        out = os.path.join(here, "tex", f"{t}_{short}.jpg")
        if not os.path.exists(out): open(out, "wb").write(get(f["url"]))
        print(out)
for h in HDRI:
    f = json.loads(get(f"https://api.polyhaven.com/files/{h}"))["hdri"]["2k"]["hdr"]
    out = os.path.join(here, "hdri", f"{h}_2k.hdr")
    if not os.path.exists(out): open(out, "wb").write(get(f["url"]))
    print(out)
