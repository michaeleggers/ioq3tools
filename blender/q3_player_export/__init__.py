"""Quake 3 Player Export: 3D View > Sidebar > Quake 3, and File > Export > Quake 3 Player Model."""
import os
import re

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from mathutils import Matrix

from . import export as ex
from . import rig_ui
from .md3 import Q3Error


# ------------------------------------------------------------------ data
class Q3AnimSlot(bpy.types.PropertyGroup):
    # .name (built in) is the Quake 3 animation name
    action: PointerProperty(type=bpy.types.Action, name="Action")
    fps: IntProperty(name="FPS", default=15, min=1, max=120, description="Playback speed written to animation.cfg")
    loop: BoolProperty(name="Loop", description="Repeat the animation for as long as the game plays it")
    drop_last: BoolProperty(name="Skip last frame", description="For loops whose last frame repeats the first one")


class Q3PlayerSettings(bpy.types.PropertyGroup):
    model_name: StringProperty(name="Name", default="mymodel", description="Folder and console name: \\model <name>")
    armature: PointerProperty(type=bpy.types.Object, name="Armature", poll=lambda s, o: o.type == 'ARMATURE')
    forward: EnumProperty(name="Faces", items=[(k, k, f"The character looks along {k}") for k in ex.FORWARD], default="-Y")
    scale: FloatProperty(name="Scale", default=30, min=.0001, soft_max=100,
                         description="Quake units per Blender unit. id's characters are about 60 units tall")
    floor: FloatProperty(name="Floor Z", default=0, unit='LENGTH', description="World height of the floor")
    sex: EnumProperty(name="Sex", items=[("m", "Male", ""), ("f", "Female", ""), ("n", "Neuter", "")],
                      description="Chooses the game's fallback voice and death messages")
    footsteps: EnumProperty(name="Footsteps", items=[(k, k.capitalize(), "") for k in ("normal", "boot", "flesh", "mech", "energy")])
    texture_size: EnumProperty(name="Max Texture", items=[(k, k, "") for k in ("256", "512", "1024", "2048")], default="2048")
    write_icon: BoolProperty(name="Render Menu Icon", default=True, description="Portrait for the player menu; the menu only lists models that have one")
    write_bot: BoolProperty(name="Bot Definition", default=True, description="Makes \\addbot <name> work")
    bot_ai: StringProperty(name="Bot AI", default="bots/major_c.c", description="Personality file to borrow from pak0.pk3")
    write_pk3: BoolProperty(name="Build .pk3", default=True)
    out_dir: StringProperty(name="Output", subtype='DIR_PATH', description="Where models/players/<name> and the .pk3 are written")
    install_dir: StringProperty(name="Copy to baseq3", subtype='DIR_PATH',
                                description="Optional: also copy the .pk3 here after each export, replacing the previous one")
    anims: CollectionProperty(type=Q3AnimSlot)
    anim_index: IntProperty()


# ------------------------------------------------------------------ operators
def rest_bounds(objects):
    pts = [o.matrix_world @ v.co for o in objects for v in o.data.vertices]
    return min(p.z for p in pts), max(p.z for p in pts)


class Q3_OT_detect(bpy.types.Operator):
    """Fill in whatever is still empty: armature, parts, animations, scale and floor. Existing choices are kept"""
    bl_idname = "q3_player.detect"
    bl_label = "Auto-Detect"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene, cfg = context.scene, context.scene.q3_player
        if not cfg.armature:
            arms = [o for o in scene.objects if o.type == 'ARMATURE']
            act = context.active_object
            cfg.armature = act if act in arms else (arms[0] if arms else None)
        fresh = not any(o.q3_part != 'NONE' for o in scene.objects)
        if fresh:
            words = {'LOWER': r"legs|lower", 'UPPER': r"torso|upper", 'HEAD': r"head"}
            for o in scene.objects:
                if o.type == 'MESH':
                    o.q3_part = next((p for p, w in words.items() if re.search(w, o.name.lower())), 'NONE')
            obs = [o for p, *_ in ex.PARTS for o in ex.part_objects(scene, p)]
            if obs:
                lo, hi = rest_bounds(obs)
                cfg.floor = round(lo, 3)
                cfg.scale = round(60 / max(hi - lo, 1e-6), 1 if hi - lo < 10 else 4)
        slots = {s.name: s for s in cfg.anims}
        for name, fps, loop, _n in ex.ANIMS:
            s = slots.get(name)
            if s is None:
                s = cfg.anims.add()
                s.name, s.fps, s.loop = name, fps, loop
            if s.action is None:
                pat = re.compile(r"(?<![A-Z])" + name + r"(?![A-Z0-9])")
                acts = sorted(bpy.data.actions, key=lambda a: a.name)
                s.action = next((a for a in acts if a.get("q3_name") == name), None) \
                    or next((a for a in acts if pat.search(a.name.upper())), None)
                if s.action:
                    s.fps = int(s.action.get("q3_fps", s.fps))
                    s.loop = bool(s.action.get("q3_loop", s.loop))
        err, _ = ex.check(context)
        self.report({'WARNING'} if err else {'INFO'}, "Still needed: " + "; ".join(err) if err else "Ready to export")
        return {'FINISHED'}


class Q3_OT_assign(bpy.types.Operator):
    """Assign the selected meshes to this part"""
    bl_idname = "q3_player.assign"
    bl_label = "Assign Selected"
    bl_options = {'REGISTER', 'UNDO'}
    part: EnumProperty(items=[('LOWER', "Lower", ""), ('UPPER', "Upper", ""), ('HEAD', "Head", "")])

    def execute(self, context):
        obs = [o for o in context.selected_objects if o.type == 'MESH']
        if not obs:
            self.report({'WARNING'}, "Select one or more meshes first")
            return {'CANCELLED'}
        for o in obs:
            o.q3_part = self.part
        return {'FINISHED'}


class Q3_OT_unassign(bpy.types.Operator):
    """Take this mesh out of the player model (the mesh itself is kept)"""
    bl_idname = "q3_player.unassign"
    bl_label = "Remove from Part"
    bl_options = {'REGISTER', 'UNDO'}
    object_name: StringProperty()

    def execute(self, context):
        o = context.scene.objects.get(self.object_name)
        if o:
            o.q3_part = 'NONE'
        return {'FINISHED'}


class Q3_OT_add_tag(bpy.types.Operator):
    """Create a tag empty on a bone. Its red axis is Quake's forward, green left, blue up; adjust it afterwards if needed"""
    bl_idname = "q3_player.add_tag"
    bl_label = "Add Tag"
    bl_options = {'REGISTER', 'UNDO'}
    tag: EnumProperty(items=[(t, t, "") for t in ex.TAGS])
    bone: StringProperty(name="Bone")

    def invoke(self, context, event):
        if not context.scene.q3_player.armature:
            self.report({'WARNING'}, "Choose the armature first")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop_search(self, "bone", context.scene.q3_player.armature.data, "bones")

    def execute(self, context):
        cfg = context.scene.q3_player
        arm = cfg.armature
        if not arm or self.bone not in arm.data.bones:
            self.report({'ERROR'}, "Choose a bone")
            return {'CANCELLED'}
        if self.tag in bpy.data.objects:
            self.report({'ERROR'}, f"'{self.tag}' already exists")
            return {'CANCELLED'}
        o = bpy.data.objects.new(self.tag, None)
        context.scene.collection.objects.link(o)
        o.empty_display_type = 'ARROWS'
        o.empty_display_size = 4 / cfg.scale
        o.parent, o.parent_type, o.parent_bone = arm, 'BONE', self.bone
        b = arm.pose.bones[self.bone]
        world = Matrix.Translation(arm.matrix_world @ b.head) @ ex.axes(cfg.forward).to_4x4()
        context.view_layer.update()
        o.matrix_world = world
        return {'FINISHED'}


class Q3_OT_export(bpy.types.Operator):
    """Write lower.md3, upper.md3, head.md3, animation.cfg, skins and textures"""
    bl_idname = "q3_player.export"
    bl_label = "Export Quake 3 Player"
    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})
    choose: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if context.mode not in {'OBJECT', 'POSE'}:
            cls.poll_message_set("Switch to Object Mode first")
            return False
        return True

    def invoke(self, context, event):
        cfg = context.scene.q3_player
        if self.choose or not cfg.out_dir:
            self.directory = bpy.path.abspath(cfg.out_dir)
            context.window_manager.fileselect_add(self)
            return {'RUNNING_MODAL'}
        self.directory = cfg.out_dir
        return self.execute(context)

    def execute(self, context):
        cfg = context.scene.q3_player
        out = bpy.path.abspath(self.directory or cfg.out_dir)
        if not out or not os.path.isabs(out):
            self.report({'ERROR'}, "Choose an output folder (save the .blend first to use a relative path)")
            return {'CANCELLED'}
        wm = context.window_manager
        wm.progress_begin(0, 100)
        try:
            info, warnings = ex.export(context, out, lambda f: wm.progress_update(int(f * 100)))
        except (Q3Error, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        finally:
            wm.progress_end()
        if not cfg.out_dir:
            cfg.out_dir = out
        for w in warnings:
            self.report({'WARNING'}, w)
        for i in info:
            self.report({'INFO'}, i)
        return {'FINISHED'}


# ------------------------------------------------------------------ interface
class Q3_UL_anims(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index):
        optional = item.name in {"BOTH_DEAD1", "BOTH_DEAD2", "BOTH_DEAD3"}
        layout.label(text=item.name, icon='CHECKMARK' if item.action else 'DOT' if optional else 'ERROR')


class Panel:
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', "Quake 3"


class Q3_PT_main(Panel, bpy.types.Panel):
    bl_label = "Quake 3 Player"
    bl_idname = "Q3_PT_main"

    def draw(self, context):
        col, cfg = self.layout.column(), context.scene.q3_player
        col.use_property_split, col.use_property_decorate = True, False
        col.operator("q3_player.detect", icon='VIEWZOOM')
        for p in ("model_name", "armature", "forward", "scale", "floor"):
            col.prop(cfg, p)


class Q3_PT_parts(Panel, bpy.types.Panel):
    bl_label = "Parts and Tags"
    bl_parent_id = "Q3_PT_main"

    def draw(self, context):
        for part, label, _ in ex.PARTS:
            box = self.layout.box()
            row = box.row()
            row.label(text=label + ".md3")
            row.operator("q3_player.assign").part = part
            for o in ex.part_objects(context.scene, part):
                row = box.row()
                row.label(text=o.name, icon='MESH_DATA')
                row.operator("q3_player.unassign", text="", icon='X', emboss=False).object_name = o.name
        for t in ex.TAGS:
            row = self.layout.row()
            if t in context.scene.objects:
                row.label(text=t, icon='CHECKMARK')
            else:
                row.label(text=t, icon='ERROR')
                row.operator("q3_player.add_tag").tag = t


class Q3_PT_anims(Panel, bpy.types.Panel):
    bl_label = "Animations"
    bl_parent_id = "Q3_PT_main"

    def draw(self, context):
        cfg = context.scene.q3_player
        if not cfg.anims:
            self.layout.label(text="Press Auto-Detect to list them", icon='INFO')
            return
        self.layout.template_list("Q3_UL_anims", "", cfg, "anims", cfg, "anim_index", rows=8)
        if cfg.anim_index < len(cfg.anims):
            item = cfg.anims[cfg.anim_index]
            col = self.layout.column()
            col.use_property_split, col.use_property_decorate = True, False
            for p in ("action", "fps", "loop", "drop_last"):
                col.prop(item, p)
            if item.name.startswith("BOTH_DEAD") and not item.name.startswith("BOTH_DEATH") and not item.action:
                col.label(text="Uses the last DEATH frame", icon='INFO')


class Q3_PT_export(Panel, bpy.types.Panel):
    bl_label = "Export"
    bl_parent_id = "Q3_PT_main"

    def draw(self, context):
        col, cfg = self.layout.column(), context.scene.q3_player
        col.use_property_split, col.use_property_decorate = True, False
        for p in ("sex", "footsteps", "texture_size", "write_icon", "write_bot"):
            col.prop(cfg, p)
        if cfg.write_bot:
            col.prop(cfg, "bot_ai")
        col.prop(cfg, "write_pk3")
        col.prop(cfg, "out_dir")
        if cfg.write_pk3:
            col.prop(cfg, "install_dir")
        err, warn = ex.check(context)
        for icon, msgs in (('ERROR', err), ('INFO', warn)):
            for m in msgs:
                col.label(text=m, icon=icon)
        row = col.row()
        row.scale_y, row.enabled = 1.5, not err
        row.operator("q3_player.export", icon='EXPORT')


def menu(self, context):
    self.layout.operator("q3_player.export", text="Quake 3 Player Model (lower/upper/head .md3)").choose = True


classes = (Q3AnimSlot, Q3PlayerSettings, Q3_OT_detect, Q3_OT_assign, Q3_OT_unassign, Q3_OT_add_tag, Q3_OT_export,
           Q3_UL_anims, Q3_PT_main, Q3_PT_parts, Q3_PT_anims, Q3_PT_export)


def register():
    rig_ui.register()           # first, so its panel is on top
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.q3_player = PointerProperty(type=Q3PlayerSettings)
    bpy.types.Object.q3_part = EnumProperty(name="Quake 3 Part", items=[
        ('NONE', "None", ""), ('LOWER', "Lower", ""), ('UPPER', "Upper", ""), ('HEAD', "Head", "")])
    bpy.types.TOPBAR_MT_file_export.append(menu)


def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(menu)
    del bpy.types.Object.q3_part
    del bpy.types.Scene.q3_player
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    rig_ui.unregister()
