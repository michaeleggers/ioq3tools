"""The "Character Rig" panel: choose a clip, switch limbs between IK and FK, choose what hands and feet follow.

Works on rigs made by the quake3-character skill (object property "q3_controls"). Every switch keeps the pose: the
new controls are placed where the limb already is, on every key of the clip.
"""
import math

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from mathutils import Matrix

LIMBS = {
    "arm": dict(label="Arm", bones=("upperarm", "lowerarm", "hand"), ik="hand_ik", pole="elbow_pole", trunk=("clavicle",)),
    "leg": dict(label="Leg", bones=("thigh", "calf", "foot"), ik="foot_ik", pole="knee_pole", trunk=("foot_roll", "toe")),
}
TRUNK = ("root", "torso", "hips", "spine_01", "spine_02", "chest")
FOLLOW = {      # control -> (property, choices); the order is the property's value
    "hand_ik": ("hand_space", (("Torso", "The hand moves with the waist. Use this in TORSO clips"),
                               ("Floor", "The hand stays in place while the body moves, e.g. on the ground in a death"),
                               ("Gun", "The left hand moves with the right hand, so it stays on the weapon"))),
    "foot_ik": ("foot_space", (("Floor", "The foot stays planted while the body moves"),
                               ("Body", "The foot moves with the torso control, e.g. in jumps or swimming"))),
    "knee_pole": ("knee_space", (("Floor", "The knee target stays in place"), ("Foot", "The knee target moves with the foot"))),
}


def rig_of(context):
    o = context.object
    if o and o.type != 'ARMATURE':
        o = o.find_armature() or o.parent
    if not (o and o.type == 'ARMATURE' and "q3_controls" in o):
        o = context.scene.q3_player.armature
    return o if o and o.type == 'ARMATURE' and "q3_controls" in o and "settings" in o.pose.bones else None


def rig_clips(ob):
    return sorted((a for a in bpy.data.actions if a.get("q3_name") and a.get("q3_char") == ob.get("q3_char")), key=lambda a: a.name)


# ------------------------------------------------------------------ keys
def channelbag(ob):
    ad = ob.animation_data
    if ad and ad.action and ad.action_slot:
        for layer in ad.action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(ad.action_slot)
                if bag:
                    return bag
    return None


def curves(bag, bones):
    pre = tuple(f'pose.bones["{b}"].' for b in bones)
    return [fc for fc in bag.fcurves if fc.data_path.startswith(pre)]


def clear_keys(fcurves, a, b):
    for fc in fcurves:
        for i in range(len(fc.keyframe_points) - 1, -1, -1):
            if a <= round(fc.keyframe_points[i].co.x) <= b:
                fc.keyframe_points.remove(fc.keyframe_points[i], fast=True)
        fc.update()


class Retarget:
    """Read poses first, then write other controls so that they give the same pose."""

    def __init__(s, context, ob, scope, every_frame, watch):
        s.context, s.ob, s.scene = context, ob, context.scene
        s.pb, s.bones = ob.pose.bones, ob.data.bones
        s.now, s.bag, s.last = s.scene.frame_current, channelbag(ob), {}
        s.frames = [s.now]
        if s.bag:
            a, b = (round(v) for v in ob.animation_data.action.frame_range)
            if scope == 'HERE':
                a = min(max(a, s.now), b)
            s.first, s.end = a, b
            if every_frame:
                s.frames = list(range(a, b + 1))
            else:
                keyed = {round(k.co.x) for fc in curves(s.bag, watch) for k in fc.keyframe_points}
                s.frames = sorted({f for f in keyed if a <= f <= b} | {a, b} | ({s.now} if a <= s.now <= b else set()))

    def read(s, names):
        """{frame: {bone: pose matrix}}. The current frame comes first and unmoved, so changes not keyed yet are kept."""
        out = {}
        for f in sorted(s.frames, key=lambda f: f != s.now):
            if s.bag and f != s.now:
                s.scene.frame_set(f)
            ev = s.ob.evaluated_get(s.context.evaluated_depsgraph_get())
            out[f] = {n: ev.pose.bones[n].matrix.copy() for n in names}
        if s.scene.frame_current != s.now:
            s.scene.frame_set(s.now)
        return out

    def under(s, M, bone, parent=None):
        """where the bone would be with nothing keyed on it"""
        p = parent or s.bones[bone].parent.name
        return M[p] @ s.bones[p].matrix_local.inverted() @ s.bones[bone].matrix_local

    def write(s, f, bone, basis):
        pb = s.pb[bone]
        loc, rot, _ = basis.decompose()
        euler = pb.rotation_mode != 'QUATERNION'
        if not euler and bone in s.last and s.last[bone].dot(rot) < 0:
            rot.negate()
        s.last[bone] = rot
        if euler:
            pb.rotation_euler = rot.to_euler(pb.rotation_mode)
        else:
            pb.rotation_quaternion = rot
        moves = not all(pb.lock_location)
        if moves:
            pb.location = loc
        if s.bag:
            pb.keyframe_insert("rotation_euler" if euler else "rotation_quaternion", frame=f, group=bone)
            if moves:
                pb.keyframe_insert("location", frame=f, group=bone)

    def switch(s, prop, value):
        st = s.pb["settings"]
        if s.bag:
            path = f'pose.bones["settings"]["{prop}"]'
            old = next((fc for fc in s.bag.fcurves if fc.data_path == path), None)
            if s.first > round(s.ob.animation_data.action.frame_range[0]) and (old is None or not len(old.keyframe_points)):
                st.keyframe_insert(f'["{prop}"]', frame=round(s.ob.animation_data.action.frame_range[0]), group="settings")
            if old:
                clear_keys([old], s.first, s.end)
        st[prop] = value
        if s.bag:
            st.keyframe_insert(f'["{prop}"]', frame=s.first, group="settings")
            for fc in s.bag.fcurves:
                if fc.data_path == path:
                    for k in fc.keyframe_points:
                        k.interpolation = 'CONSTANT'

    def finish(s, before, check):
        """show the result; returns the largest rotation error in degrees"""
        s.ob.update_tag()
        if s.bag:
            s.scene.frame_set(s.now)
        s.context.view_layer.update()
        after, worst = s.read(check), 0
        for f in s.frames:
            for n in check:
                q = before[f][n].to_quaternion().rotation_difference(after[f][n].to_quaternion())
                worst = max(worst, min(q.angle, math.tau - q.angle))
        return math.degrees(worst)


def across(p, a, axis):
    """p seen from the line through a along the unit vector axis"""
    return (p - a) - axis * (p - a).dot(axis)


def pole_place(ob, limb, side, M, reach):
    """where the pole gives this pose. In the bind pose it stands at some angle to the plane the limb bends in, and the
    constraint's pole angle is set for that, so the same angle is needed in every pose"""
    rest = {n: ob.data.bones[f"{n}.{side}"].matrix_local for n in LIMBS[limb]["bones"]}
    up = LIMBS[limb]["bones"][0]

    def joints(at):
        a, m, e = (at[n].translation for n in LIMBS[limb]["bones"])
        ax = (e - a).normalized()
        return a, m, ax, across(m, a, ax)
    a, _, ax, bend = joints(rest)
    turn = bend.normalized().cross(ax)
    pole = across(ob.data.bones[f"{LIMBS[limb]['pole']}.{side}"].head_local, a, ax).normalized()
    u, v = pole.dot(bend.normalized()), pole.dot(turn)
    rest_bend = bend
    a, m, ax, bend = joints({n: M[f"{n}.{side}"] for n in rest})
    if bend.length < .01 * reach:       # straight: ask the upper bone where its joint points
        bend = across(a + M[f"{up}.{side}"].to_3x3() @ rest[up].to_3x3().inverted() @ rest_bend, a, ax)
    bend.normalize()
    return a + ax * (m - a).dot(ax) + (bend * u + bend.cross(ax) * v) * reach


# ------------------------------------------------------------------ operators
class RigOperator:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'POSE'} and rig_of(context) is not None


side_prop = EnumProperty(items=[('L', "Left", ""), ('R', "Right", "")], options={'HIDDEN'})
scope_items = [('CLIP', "Whole Clip", "Convert the clip from its first to its last frame"),
               ('HERE', "From This Frame On", "Leave the frames before the current one as they are")]
every_prop = BoolProperty(name="Key Every Frame", default=False,
                          description="Follow the old motion exactly between the keys too, instead of only on them")


class Q3_OT_rig_ikfk(RigOperator, bpy.types.Operator):
    """Switch this limb between IK (move the hand or foot) and FK (rotate each joint) without changing the pose"""
    bl_idname = "q3_rig.ikfk"
    bl_label = "Switch IK / FK"
    limb: EnumProperty(items=[(k, v["label"], "") for k, v in LIMBS.items()], options={'HIDDEN'})
    side: side_prop
    mode: EnumProperty(items=[('IK', "IK", ""), ('FK', "FK", "")])
    scope: EnumProperty(name="Convert", items=scope_items)
    every_frame: every_prop

    def execute(self, context):
        ob, L, x = rig_of(context), LIMBS[self.limb], self.side
        deform = [f"{b}.{x}" for b in L["bones"]]
        fk = [f"{b}_fk.{x}" for b in L["bones"]]
        ik, pole, roll, toe = f"{L['ik']}.{x}", f"{L['pole']}.{x}", f"foot_roll.{x}", f"toe.{x}"
        leg = self.limb == "leg"
        watch = [*TRUNK, *(f"{b}.{x}" for b in L["trunk"]), *fk, ik, pole] + ([] if leg else ["hand_ik.R"])
        t = Retarget(context, ob, self.scope, self.every_frame, watch)
        parents = {ob.data.bones[n].parent.name for n in (fk[0], ik, pole)}
        M = t.read({*deform, *parents} | ({toe} if leg else set()))
        target = fk if self.mode == 'FK' else [ik, pole] + ([roll] if leg else [])
        if t.bag:
            clear_keys(curves(t.bag, target + ([toe] if leg else [])), t.first, t.end)
        reach = .5 * (ob.data.bones[deform[0]].length + ob.data.bones[deform[1]].length)
        for f in t.frames:
            m = M[f]
            if self.mode == 'FK':
                m.update(zip(fk, (m[d] for d in deform)))
                for n in fk:
                    t.write(f, n, t.under(m, n).inverted() @ m[n])
            else:
                t.write(f, ik, t.under(m, ik).inverted() @ m[deform[2]])
                p = t.under(m, pole).inverted() @ pole_place(ob, self.limb, x, m, reach)
                t.write(f, pole, Matrix.Translation(p))
                if leg:
                    t.write(f, roll, Matrix())
            if leg:
                t.write(f, toe, t.under(m, toe, deform[2]).inverted() @ m[toe])
        t.switch(f"{self.limb}_fk.{x}", float(self.mode == 'FK'))
        off = t.finish(M, deform + ([toe] if leg else []))
        cols = ob.data.collections_all
        for m in ('IK', 'FK'):
            c = cols.get(f"{L['label']} {m}.{x}")
            if c:
                c.is_visible = m == self.mode
        if off > 2:
            self.report({'WARNING'}, f"The pose changed by up to {off:.0f} degrees: IK bends the {'knee' if leg else 'elbow'} like a hinge and "
                                     "cannot copy a sideways or twisted one")
        return {'FINISHED'}


class Q3_OT_rig_follow(RigOperator, bpy.types.Operator):
    """Choose what this control moves along with. The pose stays the same"""
    bl_idname = "q3_rig.follow"
    bl_label = "Follow"
    control: EnumProperty(items=[(k, k, "") for k in FOLLOW], options={'HIDDEN'})
    side: side_prop
    space: StringProperty(options={'HIDDEN'})
    scope: EnumProperty(name="Convert", items=scope_items)
    every_frame: every_prop

    @classmethod
    def description(cls, context, p):
        return next(d for n, d in FOLLOW[p.control][1] if n == p.space) + ". Switching keeps the pose"

    def execute(self, context):
        ob, x = rig_of(context), self.side
        prop, choices = FOLLOW[self.control]
        ctl = f"{self.control}.{x}"
        i = [n for n, _ in choices].index(self.space)
        slot = f"MCH_space_{ctl}"
        base = ob.data.bones[slot].parent.name
        alt = f"MCH_{self.space.lower()}_{ctl}"
        if i and alt not in ob.data.bones:
            self.report({'ERROR'}, f"{ctl} cannot follow {self.space}")
            return {'CANCELLED'}
        t = Retarget(context, ob, self.scope, self.every_frame, [*TRUNK, ctl, f"foot_ik.{x}", "hand_ik.R", "elbow_pole.R"])
        M = t.read({ctl, base} | ({alt} if i else set()))
        if t.bag:
            clear_keys(curves(t.bag, [ctl]), t.first, t.end)
        for f in t.frames:
            frame = M[f][alt] if i else t.under(M[f], ctl, base)
            t.write(f, ctl, frame.inverted() @ M[f][ctl])
        t.switch(f"{prop}.{x}", i)
        t.finish(M, [ctl])
        return {'FINISHED'}


def mark_clips(scene, ob, show):
    """the clip names on the timeline belong to the view of all clips; over a single clip they would name the wrong one"""
    names = {a["q3_name"] for a in rig_clips(ob)}
    for m in list(scene.timeline_markers):
        if m.name in names:
            scene.timeline_markers.remove(m)
    if show:
        for t in ob.animation_data.nla_tracks:
            for s in t.strips:
                if s.name in names:
                    scene.timeline_markers.new(s.name, frame=round(s.frame_start))


_items = []         # Blender does not keep the strings of a dynamic menu alive


def clip_items(self, context):
    ob = rig_of(context)
    _items[:] = [(a.name, a["q3_name"], "") for a in rig_clips(ob)] if ob else []
    return _items


class Q3_OT_rig_clip(RigOperator, bpy.types.Operator):
    """Edit one clip: shows only this animation, with its own length and speed"""
    bl_idname = "q3_rig.clip"
    bl_label = "Edit Clip"
    clip: EnumProperty(name="Clip", items=clip_items)

    def execute(self, context):
        ob, sc = rig_of(context), context.scene
        act = bpy.data.actions[self.clip]
        ad = ob.animation_data or ob.animation_data_create()
        for b in ob.pose.bones:             # nothing of the clip before may stay behind
            b.matrix_basis = Matrix()
        ad.use_nla = False
        ad.action = act
        if ad.action_slot is None and len(ad.action_suitable_slots):
            ad.action_slot = ad.action_suitable_slots[0]
        a, b = (round(v) for v in act.frame_range)
        sc.frame_start, sc.frame_end = a, max(a, b)
        sc.render.fps, sc.render.fps_base = int(act.get("q3_fps", 20)), 1
        mark_clips(sc, ob, False)
        sc.frame_set(a)
        for x in "LR":                      # show the controls that work in this clip
            for limb, L in LIMBS.items():
                fk = ob.pose.bones["settings"].get(f"{limb}_fk.{x}", 0) > .5
                for m in ('IK', 'FK'):
                    c = ob.data.collections_all.get(f"{L['label']} {m}.{x}")
                    if c:
                        c.is_visible = (m == 'FK') == fk
        return {'FINISHED'}


class Q3_OT_rig_all(RigOperator, bpy.types.Operator):
    """Back to all clips, one after the other on the timeline"""
    bl_idname = "q3_rig.all_clips"
    bl_label = "Show All Clips"

    def execute(self, context):
        ob, sc = rig_of(context), context.scene
        ad = ob.animation_data
        ad.action, ad.use_nla = None, True
        strips = [s for t in ad.nla_tracks for s in t.strips]
        if strips:
            sc.frame_start, sc.frame_end = 0, round(max(s.frame_end for s in strips))
        mark_clips(sc, ob, True)
        sc.render.fps = 20
        sc.frame_set(0)
        return {'FINISHED'}


# ------------------------------------------------------------------ interface
class Q3_PT_rig(bpy.types.Panel):
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', "Quake 3"
    bl_label = "Character Rig"
    bl_idname = "Q3_PT_rig"

    @classmethod
    def poll(cls, context):
        return rig_of(context) is not None

    def draw(self, context):
        col, ob = self.layout.column(), rig_of(context)
        st, ad, wm = ob.pose.bones["settings"], ob.animation_data, context.window_manager
        act = ad.action if ad else None
        name = act.get("q3_name", act.name) if act else "All clips"
        row = col.row(align=True)
        row.operator_menu_enum("q3_rig.clip", "clip", text=name, icon='ACTION')
        if act:
            row.operator("q3_rig.all_clips", text="", icon='X')
            part = name.split("_")[0]
            hint = {"TORSO": "Only the upper body is exported", "LEGS": "Only the legs are exported"}.get(part)
            if hint:
                col.label(text=hint, icon='INFO')
        else:
            col.label(text="Choose a clip to edit it", icon='INFO')
        col.separator()
        col.prop(wm, "q3_rig_scope", text="")
        grid = col.column(align=True)
        head = grid.row()
        for t in ("", "Right", "Left"):
            head.label(text=t)

        def buttons(row, op, now, choices, **kw):
            sub = row.row(align=True)
            for value, on in choices:
                o = sub.operator(op, text=value, depress=on)
                for k, v in kw.items():
                    setattr(o, k, v)
                setattr(o, "mode" if op.endswith("ikfk") else "space", value)
                o.scope = wm.q3_rig_scope
        for limb, L in LIMBS.items():
            row = grid.row()
            row.label(text=L["label"])
            for x in "RL":
                fk = st.get(f"{limb}_fk.{x}", 0) > .5
                buttons(row, "q3_rig.ikfk", fk, (("IK", not fk), ("FK", fk)), limb=limb, side=x)
        col.separator()
        col.label(text="Moves along with (IK)")
        for ctl, label in (("hand_ik", "Hand"), ("foot_ik", "Foot"), ("knee_pole", "Knee")):
            prop, choices = FOLLOW[ctl]
            for x, side in (("R", "Right"), ("L", "Left")):
                row = col.split(factor=.34)
                row.label(text=f"{side} {label.lower()}")
                now = st.get(f"{prop}.{x}", 0)
                row.enabled = st.get(f"{'arm' if ctl == 'hand_ik' else 'leg'}_fk.{x}", 0) < 1
                some = [(n, i == now) for i, (n, _) in enumerate(choices) if i == 0 or f"MCH_{n.lower()}_{ctl}.{x}" in ob.data.bones]
                buttons(row, "q3_rig.follow", now, some, control=ctl, side=x)


class Q3_PT_rig_layers(bpy.types.Panel):
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', "Quake 3"
    bl_label = "Visible Controls"
    bl_parent_id = "Q3_PT_rig"

    def draw(self, context):
        cols = rig_of(context).data.collections_all
        col = self.layout.column(align=True)
        done = set()
        for c in cols:
            if c.name in done or c.name in {"Deform", "Mechanism"}:
                continue
            row = col.row(align=True)
            stem = c.name[:-2]
            pair = [cols.get(f"{stem}.{x}") for x in "RL"] if c.name[-2:] in (".L", ".R") else [c]
            for p in pair:
                if p:
                    done.add(p.name)
                    text = f"{stem} {'Right' if p.name[-1] == 'R' else 'Left'}" if len(pair) == 2 else p.name
                    row.prop(p, "is_visible", text=text, toggle=True)


classes = (Q3_OT_rig_ikfk, Q3_OT_rig_follow, Q3_OT_rig_clip, Q3_OT_rig_all, Q3_PT_rig, Q3_PT_rig_layers)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.q3_rig_scope = EnumProperty(name="Convert", items=scope_items,
                                                        description="How much of the clip the buttons below convert")


def unregister():
    del bpy.types.WindowManager.q3_rig_scope
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
