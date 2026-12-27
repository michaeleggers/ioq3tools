---
name: quake3-character
description: Rig and animate any humanoid mesh as a Quake 3 Arena player model - splits it into head/upper/lower, builds the skeleton with an IK/FK control rig for hand animation, weights, tags and all 25 player animations, exports MD3 + pk3 and tests it in ioquake3. Use when the user wants a character in Quake 3, ioquake3, OpenArena, or as an MD3 player model.
license: GPL-3.0-or-later
metadata:
  author: local
  version: "1.1.0"
  domain: animation
  role: specialist
  triggers: quake 3, quake3, q3a, ioquake3, md3, player model, animation.cfg, tag_torso, pk3 character
---

# Quake 3 character

The scripts do the fixed work. Your work is judging pictures: where the joints are, where the body is cut, and whether
the result looks right. The numeric checks miss ugly poses, so never report success from them alone.

## Fits

A two-legged, two-armed character standing in a T- or A-pose, one mesh or several, with UVs and image textures.
Not for: characters posed in action (get a bind pose first), four legs, extra arms, tails that must move.
Above about 10,000 triangles suggest reducing the mesh first; the exporter splits big meshes but the game slows down.

## Workflow

Work from the .blend on disk in a background Blender. If the character is only in the user's open Blender, save a copy with
`bpy.ops.wm.save_as_mainfile(filepath=..., copy=True)` through the MCP. The sources are copied and hidden, never changed.
`S` below is this skill's `scripts` folder; put `--out` in the project, e.g. `export/<name>`.

1. **Look** at the character: object names, which way it faces (`-Y`, `+Y`, `+X`, `-X`), pose, separate parts, long skirts or loincloths.
2. **Measure**
   `blender -b CHAR.blend --python S/build.py -- measure --name NAME --forward -Y --meshes "Body" "Hair" --out DIR`
   NAME: lowercase, no spaces.
3. **Correct the landmarks.** Read `DIR/NAME_landmarks.png`, edit `DIR/NAME.json`, redraw with `landmarks --spec`. Repeat until right.
   Always check: neck plate below the jaw and above the collar (tilt it: `"cut": {"neck_tilt": 30}`), waist plate at the
   belt and not through arms, shoulders and hips inside the body, wrist at the wrist, thumb tip on the thumb, heel and toe
   on the shoe. Head, neck and thumb guesses are wrong most often. Spec format: `references/spec.md`.
4. **Build**
   `blender -b CHAR.blend --python S/build.py -- build --spec DIR/NAME.json --out DIR --sex m`
5. **Review** all four sheets (`_torso`, `_legs`, `_front`, `_deaths`) and every `PROBLEM` line. Fix the cause and rebuild; see below.
   `_controls` shows the animator's controls: rings should surround the body, hand boxes the hands, outlines the soles.
6. **Play it** (needs ioquake3 with pak0.pk3, which `install-ioquake3.sh` puts in `ioquake3/` of this repo; also gamescope, Pillow; about 15 seconds, no window, user's game folder untouched)
   `python3 S/q3test.py DIR/export/zz_NAME.pk3 --engine ioquake3/ioquake3 --out DIR`
   Read `DIR/NAME.jpg`: weapon in the hand, feet on the ground, all three deaths flat on the floor.
7. **Hand over**: the `zz_NAME.pk3` (user copies it to `baseq3`, then `/model NAME`, or `addbot NAME`), and the
   `_rigged.blend` with 25 editable actions and the control rig (IK/FK, foot roll, follow switches). Tell the user that the
   buttons for it need the add-on from `assets/` installed, 1.2.0 or newer, and give the start from `references/controls.md`. Copy into the game folder only if asked. Say what you did not check.

## When something looks wrong

| Seen | Change |
|---|---|
| `cut ... NOT CLOSED`, or "nothing left for head" | move `waist`/`head`, add `neck_tilt`/`waist_tilt`, or `cut.*_half_width` |
| Knees or elbows bend sideways | `knee`/`elbow` must lie on the limb's centre line; `toe` decides where knees point |
| Shoulder collapses, armpit stretches | move `shoulder` out/up; loose or overlapping meshes give bad weights |
| Gun inside the belly, arm through the chest | `"pose": {"STAND": {"gF": 0.25}}` (default 0.20), see `references/animation.md` |
| Fist turns inside out | thumb landmarks; hands modelled as fists: `"curl": 0` |
| Skirt or loincloth cut by the legs | add `panels` |
| Feet slide or float | `heel`, `ball`, `toe`, `floor` |
| Export: "Image ... cannot be read" | the .blend points to a missing texture; ask the user for it, or remove that image node in the rigged copy |
| Character is stiff or needs its own style | edit clips through `edit=`, see `references/animation.md`; by hand: `references/controls.md` |
| A control is far too big or small, or off the limb | wrong landmarks, or hair and capes in that part; the size limits are in `shapes()` in `q3controls.py` |

## Rules of the format

- lower, upper and head are separate models joined at `tag_torso` and `tag_head`. Any torso clip plays on any leg clip, so
  arms and IK targets hang off `spine_01`, never the pelvis or root, and the cut rings are rigid to their tag's bone.
- 25 clips in fixed order; feet stay in place (the game moves the player); loops do not repeat the first frame.
- Export only with the bundled `q3_player_export` add-on (`assets/`). FBX or generic MD3 exporters do not make a working player.
- One character per .blend: the tag names are fixed.
- On 4 legs/tails/wings do not force this rig; say so.
