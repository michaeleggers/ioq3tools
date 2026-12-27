"""Command line entry. Never saves over the opened .blend.

  blender -b CHAR.blend --python build.py -- measure --name NAME --forward -Y --meshes "Obj A" "Obj B" --out DIR
      writes DIR/NAME.json (the spec, first guess) and DIR/NAME_landmarks.png
  blender -b CHAR.blend --python build.py -- landmarks --spec DIR/NAME.json --out DIR
      redraws DIR/NAME_landmarks.png after the spec was edited
  blender -b CHAR.blend --python build.py -- build --spec DIR/NAME.json --out DIR [--sex m|f|n]
      rigs, animates, checks, writes contact sheets, DIR/NAME_rigged.blend and DIR/export/zz_NAME.pk3
"""
import argparse
import importlib
import json
import os
import sys
import tempfile
import zipfile

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import q3anims
import q3char
import q3review

SHEETS = {
    "torso": (["TORSO_STAND:0", "TORSO_STAND2:0", "TORSO_ATTACK:1", "TORSO_ATTACK2:1,3", "TORSO_GESTURE:6,11,18", "TORSO_DROP:2,4", "TORSO_RAISE:1"],
              ((-1, -.45, .2),), 6, 300),
    "legs": (["LEGS_IDLE:0", "LEGS_IDLECR:0", "LEGS_WALK:0,4,8", "LEGS_WALKCR:0,3", "LEGS_RUN:0,2,4,6", "LEGS_BACK:0,3", "LEGS_SWIM:0,4",
              "LEGS_JUMP:4", "LEGS_LAND:1", "LEGS_TURN:2"], ((-1, -.45, .2),), 6, 300),
    "front": (["TORSO_STAND:0", "LEGS_IDLECR:0", "LEGS_WALK:0,4", "LEGS_RUN:0,2,4,6"], ((0, -1, .1), (.4, 1, .2)), 8, 230),
    "deaths": (["BOTH_DEATH1:4,12,19", "BOTH_DEAD1:0", "BOTH_DEATH2:8,18,24", "BOTH_DEAD2:0", "BOTH_DEATH3:8,17,24", "BOTH_DEAD3:0"],
               ((-1, -.45, .2),), 4, 330),
}


def exporter():
    """use the installed extension, else the copy in assets/ for this session only"""
    if hasattr(bpy.types.Scene, "q3_player"):
        return
    z = max(f for f in os.listdir(os.path.join(HERE, "..", "assets")) if f.startswith("q3_player_export"))
    d = tempfile.mkdtemp(prefix="q3addon_")
    zipfile.ZipFile(os.path.join(HERE, "..", "assets", z)).extractall(os.path.join(d, "q3_player_export"))
    sys.path.insert(0, d)
    importlib.import_module("q3_player_export").register()
    print("using the bundled exporter")


def main(argv):
    ap = argparse.ArgumentParser(prog="build.py")
    ap.add_argument("command", choices=["measure", "landmarks", "build"])
    ap.add_argument("--name"); ap.add_argument("--forward", default="-Y"); ap.add_argument("--meshes", nargs="+")
    ap.add_argument("--spec"); ap.add_argument("--out", required=True); ap.add_argument("--sex", default="m")
    # argparse takes "-Y" for an option
    a = ap.parse_args([f"--forward={argv[i + 1]}" if x == "--forward" else x for i, x in enumerate(argv) if not (i and argv[i - 1] == "--forward")])
    out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True)
    if a.command == "measure":
        obs = [bpy.data.objects[n] for n in a.meshes]
        spec = dict(name=a.name, forward=a.forward, floor=round(float(q3char.world_points(obs)[:, 2].min()), 4), meshes=a.meshes,
                    joints=q3char.measure(obs, a.forward))
        path = os.path.join(out, a.name + ".json")
        json.dump(spec, open(path, "w"), indent=1); print("wrote", path)
    else:
        spec = json.load(open(a.spec))
    n = spec["name"]
    q3review.overlay(spec, os.path.join(out, n + "_landmarks.png"), 520)
    if a.command != "build":
        return
    body, rig, parts = q3char.build_rig(spec)
    q3anims.build_anims(body, rig, parts)
    q3review.check(body, rig, parts)
    for k, (poses, views, cols, size) in SHEETS.items():
        q3review.sheet(body, rig, parts, poses, os.path.join(out, f"{n}_{k}.png"), views, cols, size)
    q3review.controls(body, rig, parts, os.path.join(out, f"{n}_controls.png"))
    exporter()
    q3char.setup_export(spec, body, rig, parts, a.sex)
    path = os.path.join(out, n + "_rigged.blend")
    if path == bpy.data.filepath:
        raise SystemExit("open the original file, not the rigged copy")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    print("wrote", path)
    print(bpy.ops.q3_player.export(directory=os.path.join(out, "export")))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
