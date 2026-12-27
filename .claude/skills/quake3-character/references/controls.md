# The control rig: animating by hand

Built by `scripts/q3controls.py` into every `NAME_rigged.blend`. The buttons are in the add-on (1.2.0 or newer), 3D View
sidebar > *Quake 3* > *Character Rig*. Without the add-on the rig works too: the switches are the custom properties of the
gear above the head (bone `settings`).

**Start**: open `NAME_rigged.blend`, select the rig, Pose Mode, pick a clip at the top of the panel, turn on Auto Keying.
The timeline then shows only that clip, at its game speed. The X brings back all clips. Export in the *Quake 3 Player* panel.

| Control | Shape | Does |
|---|---|---|
| `root` | circle on the floor | everything; leave it at rest in game clips, the engine moves the player |
| `torso` | yellow belt with arrows | moves and turns the body, feet stay planted |
| `hips` | green saddle | tilts the pelvis only, chest stays |
| `spine_01 spine_02 chest neck head` | green rings | rotate |
| `clavicle`, `fingers`, `thumb` | arc, rings | rotate |
| `hand_ik`, `foot_ik` | box, sole outline | move and rotate the hand or foot |
| `elbow_pole`, `knee_pole` | diamond on a line | where the elbow or knee points |
| `foot_roll` | curved arrow behind the heel | rotate X: up onto the ball, then the toe tip; other way onto the heel. Z: swivel on the toes |
| `toe` | half circle | bends the toes |
| `*_fk` | ring per joint, orange / cyan | rotate joint by joint, active when the limb is in FK |

Blue is left, red is right. The grey outline is a typical gun at game size; it cannot be selected.

**IK or FK**: IK for planted feet and hands on the weapon, FK for free swings. Switching keeps the pose and converts the whole
clip, or only from the current frame on. Only keyed frames are converted, so between sparse keys the motion can differ a
little; *Key Every Frame* in the operator's options keeps it exact. FK to IK cannot copy an elbow or knee bent sideways, and
says so.

**Moves along with**: hands follow the torso (needed in TORSO clips, which play on any legs), the floor (a hand on the ground
in a death), or the left hand the gun. Feet follow the floor or the body (jumps, swimming). Knees follow the floor or the foot.

**Good to know**
- The generated clips have a key on every frame. To rework one freely, thin it out first: Graph Editor > Key > Decimate.
- TORSO clips export only the upper body, LEGS clips only the legs. Keep the lengths of ATTACK (6), DROP (5) and RAISE (4).
- Mirror a pose: Ctrl+C, then Ctrl+Shift+V. It does not copy the IK/FK and follow switches.
- To change a clip's length, set the action's frame range (Dope Sheet sidebar > Action) as well.
- Never key bones starting with `MCH_`, or the deform bones (hidden).
- Rebuilding the character replaces all of its actions.
