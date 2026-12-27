# Adjusting the animations

Clips live in `clips()` in `scripts/q3anims.py`, one dict of parameters per frame, in units of a body 2.0 tall and rescaled per
limb. Change a single character through its spec or an `edit` function, not by editing the shared file.

**Stances** (`"pose"` in the spec; values replace the originals): `STAND` (gun), `STAND2` (gauntlet), `IDLE`, `IDLECR` (legs), `BASE`.

| Parameters | Meaning |
|---|---|
| `gF gL gU`, `gyaw gpitch groll` | gun hand, relative to the waist: forward, left, up |
| `hF hL hU`, `hy hp hr`, `sup` | free left hand; `sup` 1 = left hand on the gun |
| `rel relb lel lelb` | elbows: out, back |
| `pF pL pU`, `pyaw ppitch proll` | pelvis |
| `w s c n h` + `yaw pitch roll` | waist, spine, chest, neck, head |
| `l`/`r` + `F L U yaw pitch roll toe knee` | feet; `knee` turns the knee outward |
| `rcurl lcurl rthumb lthumb` | fingers |

Read the current numbers at the top of `q3anims.py` before changing one.

**One clip** (in a script like `build.py`):

```python
def edit(clips):                       # [(name, fps, loop_frames, [pose per frame])]
    for name, fps, loop, frames in clips:
        if name == "LEGS_WALK":
            for q in frames: q["pU"] -= .04
q3anims.build_anims(body, rig, parts, edit=edit)              # only={"LEGS_WALK"} rebuilds just that clip
```

Keep names, order and at least one frame. A user can also edit the baked actions by hand with the control rig
(`controls.md`) and press Export in the add-on's panel; do not rebuild afterwards, that replaces the actions.
