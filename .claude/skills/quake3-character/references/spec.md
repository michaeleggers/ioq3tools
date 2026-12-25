# Spec (JSON)

All positions are world coordinates in the source .blend. "Left" is the character's left.

```json
{
 "name": "gangster",
 "forward": "+Y",
 "floor": 0.0,
 "meshes": ["Body", "Hat"],
 "joints": {"pelvis": [0,0,1.15], "...": []},
 "cut": {"neck_tilt": 30}
}
```

| Key | Meaning |
|---|---|
| `meshes` | list: joined and cut at waist and neck. Already separated: `{"lower": ["legs"], "upper": ["torso"], "head": ["head", "hair"]}` |
| `joints` centre | `pelvis`, `waist` (tag_torso, waist cut), `chest`, `neck` (base), `head` (tag_head, neck cut), `head_top` |
| `joints` left | `shoulder elbow wrist knuckle fingertip thumb_base thumb_tip hip knee ankle heel ball toe` |
| `joints_right` | only the right-side joints that are not a mirror image |
| `cut` | `waist_tilt`, `neck_tilt` in degrees (+ = higher at the back); `waist_half_width`, `neck_half_width` limit the cut so it misses hands or shoulders |
| `panels` | hanging cloth, three points each, top/middle/bottom: `{"front": [[..],[..],[..]], "back": [...]}` |
| `curl` | how far fingers close, 1 = open hand modelled, 0 = already a fist |
| `pose` | changes to the shared stances, see `animation.md` |

`heel`, `ball` and `toe` are points on the sole. `head_top` sets the size: the body is scaled to 60 Quake units, so for tall hats or
horns put it at the top of the skull.

Landmark sheet: front, side, chest close-up / left hand from above, left hand from the front, foot from the side.
