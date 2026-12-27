# Quake 3 Player Export
Blender 4.4+ extension. Sidebar (N) > Quake 3, or File > Export > Quake 3 Player Model.

1. Split the character into legs, torso and head meshes, skinned to one armature.
2. Press **Auto-Detect**. It fills in empty settings from object and action names (`legs`/`lower`, `torso`/`upper`,
   `head`; actions containing `LEGS_RUN`, `TORSO_ATTACK`, ...). Check **Faces**, **Scale** and **Floor Z**.
3. Add missing tags with **Add Tag**. Red axis = forward, green = left, blue = up.
   `tag_torso` goes on the waist bone, `tag_head` on the head bone, `tag_weapon` on the right hand.
4. Export. Set **Copy to baseq3** to install the .pk3 on every export.

Vertices at the waist seam should follow only the `tag_torso` bone, and at the neck seam only the `tag_head` bone;
otherwise gaps open when the game turns the parts.

Characters rigged by the quake3-character skill also get the panel **Character Rig**: choose a clip, switch arms and legs
between IK and FK, and choose what hands, feet and knees follow. The pose is kept.

Not covered: LOD models, separate red/blue textures, Team Arena's extra gestures, custom sounds.
