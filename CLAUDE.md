# ioq3tools

Tools for Quake 3 Arena modding. Four parts:

| Path | What |
|---|---|
| `install-ioquake3.sh`, `install-ioquake3.bat` | download, build and install ioquake3 into `ioquake3/` (Linux/macOS, Windows). Keep both in step |
| `blender/q3_player_export/` | Blender 4.4+ add-on: rigged character -> MD3 player model + pk3 |
| `.claude/skills/quake3-character/` | skill: any humanoid mesh -> rig, 25 animations, pk3, in-game test. Uses the add-on |
| `md3-explained/` | interactive web page about the MD3 format, plain HTML/JS, no build step. `md3.js` is the format, `app.js` the page |

`ioquake3/` and `*.pk3` are ignored by git. Never commit game data (pak files), it is copyrighted.
Note that `md3-explained/sarge.js` contains Sarge and the machine gun from the demo pak (`make_data.py` builds it), so it is ignored by git too.

To turn a character into a player model, use the `quake3-character` skill; its `SKILL.md` has the workflow and a table of
problems and fixes. The rest of this file is for changing the code.

## Code map

Add-on: `__init__.py` user interface and operators, `export.py` scene -> frames, tags, textures, pk3, `md3.py` binary writer,
`rig_ui.py` "Character Rig" panel: IK/FK and follow switches that keep the pose.

Skill `scripts/`: `build.py` command line, `q3char.py` measure, cut, rig, weights, tags, `q3controls.py` control rig (IK/FK,
foot roll, follow switches, shapes), `q3anims.py` clips and pose solver,
`q3review.py` contact sheets and numeric check, `q3test.py` plays the pk3 in the real engine.

## Changing the add-on

`blender/q3_player_export/` is the source. The zip in the skill's `assets/` is the build that users install and that
`build.py` falls back to when the add-on is not installed. After every change:

1. Raise `version` in `blender_manifest.toml`.
2. `blender --command extension build --source-dir blender/q3_player_export --output-dir .claude/skills/quake3-character/assets`
3. Delete the old zip (`build.py` takes the highest file name) and update the file name in `README.md`.

An add-on installed in Blender wins over the zip. To test the zip, use an empty profile:
`BLENDER_USER_RESOURCES=<empty dir> blender -b ...`

## Testing

There is no automated test suite. Build a character and look at it; the numeric check does not see ugly poses.

```
S=.claude/skills/quake3-character/scripts
blender -b CHAR.blend --python $S/build.py -- measure --name NAME --forward -Y --meshes "Body" --out OUT
blender -b CHAR.blend --python $S/build.py -- build --spec OUT/NAME.json --out OUT --sex m
python3 $S/q3test.py OUT/export/zz_NAME.pk3 --engine ioquake3/ioquake3 --out OUT
```

- Correct the landmarks in `OUT/NAME.json` between the first two steps (see `SKILL.md`).
- Then view `OUT/NAME_torso.png`, `_legs`, `_front`, `_deaths`, `_controls` and `OUT/NAME.jpg` (in-game).
- Blender can exit with 0 after a Python error: search the output for `Traceback` and `PROBLEM`.
- `OUT` belongs outside the repository. Source .blend files are never modified.
- After changes to shared code try bodies that differ: one mesh and pre-split, T- and A-pose, facing `-Y` and `+Y`.

## Things that are easy to get wrong

- The engine places `upper` at `tag_torso` and `head` at `tag_head`. Each is exported relative to its tag, not in whole-body space.
- `lower` has the frames BOTH + LEGS, `upper` BOTH + TORSO. In `animation.cfg` LEGS frames are numbered after the TORSO
  frames; the engine subtracts them again.
- Attack, drop and raise clips have fixed lengths (6, 5, 4 frames), because weapon models are synchronised to them.
- Any torso clip plays on any leg clip. Arms and their IK targets hang off `spine_01`, never the pelvis or root.
- `rig_ui.py` finds bones, properties and collections by the names in `q3controls.py`. Change both together.
- Clips move the `torso` control; `pelvis` only deforms. Every clip must key all switches and passive controls (`rest_keys`),
  or the clip edited before leaks into it.
- Drivers must stay "simple expressions", others are blocked until the user allows scripts in the .blend.
- The knee and elbow poles stand at an angle to the bend plane in the bind pose; FK -> IK has to keep that angle.
- The cut rings at waist and neck are rigid to their tag's bone, otherwise gaps open.
- Blender drops custom normals when an armature deforms the mesh. `Seams` in `export.py` gives both sides of a cut the same
  normal; without it a shading line shows.
- Blender renders another scene at the active scene's frame, so `q3review.py` steps both.
- In the engine `kill` always gibs. `q3test.py` dies by its own rockets to show the death animations.
- Long engine config files get truncated, so `q3test.py` chains small ones.

## Status

Tried on three characters: a pre-split one with a loincloth, a one-piece one in a suit, a one-piece base mesh in A-pose.
All three passed the check and were played in ioquake3 with the opengl1 renderer.

Not tested: the opengl2 renderer, separate hair or hat meshes, bulky or monster bodies, very large meshes. Swimming and turning
were only seen in Blender; the gesture and crouch-walk were not clearly visible in the in-game screenshots.

Not supported: LOD models, separate red/blue team textures, Team Arena's extra gestures, custom sounds.

