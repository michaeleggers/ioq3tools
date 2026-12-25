#!/usr/bin/env python3
"""See an exported player model in the real engine without opening a window.

  python3 q3test.py MODEL.pk3 --engine ioquake3/ioquake3 --out DIR

Uses a private home folder, so the user's game folder and settings are not touched. Needs ioquake3 with the
retail pak0.pk3, gamescope and Pillow. Writes DIR/<model>.jpg (contact sheet) and prints engine messages about the model.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ap = argparse.ArgumentParser()
ap.add_argument("pk3")
ap.add_argument("--engine", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--map", default="q3dm1")
ap.add_argument("--pos", default="330 2240 82 -45", help="open spot: x y z yaw (console: viewpos)")
ap.add_argument("--timeout", type=int, default=75)
a = ap.parse_args()

names = zipfile.ZipFile(a.pk3).namelist()
model = next(m.group(1) for m in (re.match(r"models/players/([^/]+)/lower\.md3$", n) for n in names) if m)
engine = os.path.abspath(os.path.expanduser(a.engine))
os.makedirs(a.out, exist_ok=True)
home = tempfile.mkdtemp(prefix="q3home_")
base = os.path.join(home, "baseq3")
os.makedirs(base)
shutil.copy(a.pk3, base)

shots = []


def shot(n, wait=0):
    shots.append(n)
    return ([f"wait {wait}"] if wait else []) + [f"screenshotJPEG {n}", "wait 5"]


# front, side and back view, then every state that can be reached with console commands. Always at the same open spot.
spot = [f"setviewpos {a.pos}", "wait 50"]
L = ["wait 120", "cg_thirdPerson 1", "cg_thirdPersonRange 90", "cg_draw2D 0", "cg_drawGun 0", "cg_bobup 0", "give weapons", "give ammo", "g_knockback 0", "god", "wait 30", *spot]
L += ["cg_thirdPersonAngle 180", *shot("01_front", 20), "cg_thirdPersonAngle 0", *shot("02_back", 20), "cg_thirdPersonAngle 90", *shot("03_side", 20)]
for n, on, off, w in (("04_crouch", "+movedown", "-movedown", 40), ("05_run", "+forward", "-forward", 22), ("06_backwards", "+back", "-back", 22)):
    L += [on, *shot(n, w), *shot(n + "b", 6), off, "wait 15", *spot]
L += ["+speed", "+forward", *shot("07_walk", 25), "-forward", "-speed", *spot, "+movedown", "+forward", *shot("08_crouchwalk", 30), "-forward",
      "-movedown", *spot, "+moveup", *shot("09_jump", 12), "-moveup", "wait 50"]
L += ["weapon 2", "wait 60", "+attack", *shot("10_attack", 4), "-attack", "wait 30", "+button3", "wait 3", "-button3", *shot("11_gesture", 25),
      "wait 100", "weapon 1", *shot("12_gauntlet", 70), "god"]

# "kill" always blows the body apart, so die by rockets at the own feet; the game cycles through the three deaths
for i in (1, 2, 3):
    L += ["give weapons", "give ammo", "give health", *spot, "weapon 5", "+lookdown", "wait 45", "-lookdown", "give Quad Damage", "wait 5",
          "+attack", "wait 20", "-attack"]
    L += [*shot(f"13_death{i}a", 45), *shot(f"13_death{i}b", 45), *shot(f"13_death{i}c", 130)]
    L += ["wait 60", "+attack", "wait 10", "-attack", "wait 60"]
L += ["quit"]
# the engine truncates long config lines and files, so chain small files
for i in range(0, len(L), 25):
    nxt = [f"exec t{i // 25 + 1}.cfg"] if i + 25 < len(L) else []
    open(os.path.join(base, f"t{i // 25}.cfg"), "w").write("\n".join(L[i:i + 25] + nxt) + "\n")

args = []
for k, v in dict(fs_basepath=os.path.dirname(engine), fs_homepath=home, r_fullscreen=0, r_mode=-1, r_customwidth=640, r_customheight=640,
                 com_maxfps=60, s_initsound=0, sv_pure=0, model=model, headmodel=model, cg_forceModel=0, cl_renderer="opengl1", r_gamma=1.4,
                 com_introplayed=1, com_blood=0, bot_enable=0, g_gametype=0, logfile=2).items():
    args += ["+set", k, str(v)]
p = subprocess.Popen(["gamescope", "--backend", "headless", "-W", "640", "-H", "640", "--", engine, *args, "+devmap", a.map, "+exec", "t0.cfg"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
try:
    p.wait(a.timeout)
except subprocess.TimeoutExpired:
    print("engine did not quit in time; stopped it")
    os.killpg(p.pid, 15)
log = os.path.join(base, "qconsole.log")
text = open(log, errors="replace").read() if os.path.exists(log) else ""
bad = [l for l in text.splitlines() if model.lower() in l.lower() or re.search(r"ERROR|couldn't (load|find) (image|skin)|Failed to load model", l)]
print("engine messages:", *(sorted(set(bad))[:20] or ["none about this model"]), sep="\n  ")
got = [(n, os.path.join(base, "screenshots", n + ".jpg")) for n in shots]
got = [(n, f) for n, f in got if os.path.exists(f)]
print(f"{len(got)} of {len(shots)} screenshots")
if got:
    from PIL import Image, ImageDraw
    w, cols = 320, 7
    sheet = Image.new("RGB", (cols * w, -(-len(got) // cols) * w))
    for i, (n, f) in enumerate(got):
        im = Image.open(f).convert("RGB")
        c = min(im.size) * (.5 if "death" in n else .6)
        x, y = (im.width - c) / 2, (im.height - c) * .6
        im = im.crop((int(x), int(y), int(x + c), int(y + c))).resize((w, w))
        ImageDraw.Draw(im).text((6, 6), n, fill="yellow")
        sheet.paste(im, (i % cols * w, i // cols * w))
    path = os.path.join(a.out, model + ".jpg")
    sheet.save(path)
    print("wrote", path)
shutil.rmtree(home)
sys.exit(0 if got else 1)
