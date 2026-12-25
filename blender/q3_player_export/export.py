"""Scene -> Quake 3 player model.

lower.md3  legs, origin 24 units above the floor, frames BOTH_* + LEGS_*
upper.md3  torso relative to tag_torso,           frames BOTH_* + TORSO_*
head.md3   head relative to tag_head,             1 frame
animation.cfg uses id's numbering: LEGS_* are counted after the TORSO_* frames, the engine subtracts them again.
"""
import math
import os
import re
import shutil
import struct
import zipfile

import bpy
import numpy as np
from mathutils.kdtree import KDTree
from mathutils import Matrix, Vector

from . import md3
from .md3 import Q3Error

# name, default fps, loops, required frame count (the engine syncs weapon models to these)
ANIMS = (
    ("BOTH_DEATH1", 20, False, 0), ("BOTH_DEAD1", 20, False, 0),
    ("BOTH_DEATH2", 20, False, 0), ("BOTH_DEAD2", 20, False, 0),
    ("BOTH_DEATH3", 20, False, 0), ("BOTH_DEAD3", 20, False, 0),
    ("TORSO_GESTURE", 15, False, 0), ("TORSO_ATTACK", 15, False, 6), ("TORSO_ATTACK2", 15, False, 6),
    ("TORSO_DROP", 20, False, 5), ("TORSO_RAISE", 20, False, 4),
    ("TORSO_STAND", 15, False, 0), ("TORSO_STAND2", 15, False, 0),
    ("LEGS_WALKCR", 20, True, 0), ("LEGS_WALK", 25, True, 0), ("LEGS_RUN", 20, True, 0), ("LEGS_BACK", 20, True, 0),
    ("LEGS_SWIM", 15, True, 0), ("LEGS_JUMP", 18, False, 0), ("LEGS_LAND", 15, False, 0), ("LEGS_JUMPB", 20, False, 0),
    ("LEGS_LANDB", 15, False, 0), ("LEGS_IDLE", 15, True, 0), ("LEGS_IDLECR", 15, True, 0), ("LEGS_TURN", 20, True, 0),
)
PARTS = (("LOWER", "lower", "l_"), ("UPPER", "upper", "u_"), ("HEAD", "head", "h_"))
TAGS = ("tag_torso", "tag_head", "tag_weapon")
FORWARD = {"-Y": (0, -1, 0), "+Y": (0, 1, 0), "+X": (1, 0, 0), "-X": (-1, 0, 0)}


def clean_name(text):
    return re.sub(r"[^a-z0-9_-]", "_", text.lower())


# ------------------------------------------------------------------ settings -> facts
def part_objects(scene, part):
    return [o for o in scene.objects if o.type == 'MESH' and o.q3_part == part]


def axes(forward):
    """columns: forward, left, up in Blender space (= Quake's X, Y, Z)"""
    f = Vector(FORWARD[forward])
    up = Vector((0, 0, 1))
    return Matrix((f, up.cross(f), up)).transposed()


def to_quake(cfg):
    a = cfg.armature.matrix_world.translation
    origin = Vector((a.x, a.y, cfg.floor + 24.0 / cfg.scale))
    return Matrix.Scale(cfg.scale, 4) @ axes(cfg.forward).transposed().to_4x4() @ Matrix.Translation(-origin)


def clip_table(cfg):
    """[(name, action, start, count, loop frames, fps)] in id's order. A missing DEADn is the last frame of DEATHn."""
    slots = {s.name: s for s in cfg.anims}
    out, missing = [], []
    for name, *_ in ANIMS:
        s = slots.get(name)
        if s and s.action:
            a, b = (int(round(v)) for v in s.action.frame_range)
            if s.drop_last and b > a:
                b -= 1
            n = b - a + 1
            out.append((name, s.action, a, n, n if s.loop else 0, s.fps))
        elif name.startswith("BOTH_DEAD") and not name.startswith("BOTH_DEATH") and out and out[-1][0].startswith("BOTH_DEATH"):
            _, act, a, n, _, fps = out[-1]
            out.append((name, act, a + n - 1, 1, 0, fps))
        else:
            missing.append(name)
    return out, missing


def check(context):
    """(errors, warnings) - everything that can be known without baking"""
    scene, cfg = context.scene, context.scene.q3_player
    err, warn = [], []
    name = cfg.model_name
    if not name or clean_name(name) != name:
        err.append("Model name must be lowercase letters, digits, _ or -")
    if cfg.scale <= 0:
        err.append("Scale must be above zero")
    if not cfg.armature:
        err.append("No armature chosen")
    needed = [cfg.armature] if cfg.armature else []
    for part, label, _ in PARTS:
        obs = part_objects(scene, part)
        needed += obs
        if not obs:
            err.append(f"No mesh assigned to {label}")
        for o in obs:
            if not o.data.uv_layers:
                err.append(f"'{o.name}' has no UV map")
    for t in TAGS:
        o = scene.objects.get(t)
        if o is None:
            err.append(f"Missing empty '{t}'")
        else:
            needed.append(o)
    for o in needed:
        if not o.visible_get(view_layer=context.view_layer):
            err.append(f"'{o.name}' is hidden; Blender does not animate hidden objects")
    clips, missing = clip_table(cfg)
    if missing:
        err.append("No action for: " + ", ".join(missing))
    req = {n: c for n, _, _, c in ANIMS if c}
    for n, _act, _a, cnt, _l, _f in clips:
        if n in req and cnt != req[n]:
            warn.append(f"{n} has {cnt} frames; Quake 3 syncs weapons to exactly {req[n]}")
    return err, warn


# ------------------------------------------------------------------ geometry
def image_of(mat):
    """The base colour image of a material: whatever feeds the Principled base colour, else any image node."""
    if not mat or not mat.node_tree:
        return None
    nodes = mat.node_tree.nodes
    for n in nodes:
        if n.type == 'BSDF_PRINCIPLED':
            todo, seen = [l.from_node for l in n.inputs["Base Color"].links], set()
            while todo:
                k = todo.pop(0)
                if k in seen:
                    continue
                seen.add(k)
                if k.type == 'TEX_IMAGE' and k.image:
                    return k.image
                todo += [l.from_node for i in k.inputs for l in i.links]
    if any(n.type == 'BSDF_PRINCIPLED' for n in nodes):
        return None
    return next((n.image for n in nodes if n.type == 'TEX_IMAGE' and n.image), None)


def flat_colour(mat):
    if mat and mat.node_tree:
        for n in mat.node_tree.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                return [c ** (1 / 2.2) for c in n.inputs["Base Color"].default_value[:3]]
    return list(mat.diffuse_color[:3]) if mat else [.8, .8, .8]


def flood_order(tris, nverts):
    """triangle order that walks over the surface, so split surfaces stay compact and share few vertices"""
    by_vert = [[] for _ in range(nverts)]
    for i, t in enumerate(tris):
        for v in t:
            by_vert[v].append(i)
    seen, order = [False] * len(tris), []
    for s in range(len(tris)):
        if seen[s]:
            continue
        seen[s] = True
        queue = [s]
        for i in queue:                     # grows while iterating: breadth first
            order.append(i)
            for v in tris[i]:
                for j in by_vert[v]:
                    if not seen[j]:
                        seen[j] = True
                        queue.append(j)
    return order


class Part:
    """All meshes of lower, upper or head, with fixed topology and per-frame vertex positions."""

    def __init__(self, objects, prefix, dg):
        self.objects, self.counts, self.surfaces = objects, [], []
        used, base = set(), 0
        for ob in objects:
            ev = ob.evaluated_get(dg)
            me = ev.to_mesh()
            try:
                me.calc_loop_triangles()
                if not me.loop_triangles:
                    raise Q3Error(f"'{ob.name}' has no faces")
                uv = me.uv_layers.active.data
                by_mat = {}
                for t in me.loop_triangles:
                    by_mat.setdefault(t.material_index, []).append(
                        (tuple(t.vertices), [(round(uv[l].uv[0], 6), round(1 - uv[l].uv[1], 6)) for l in t.loops]))
                n = len(me.vertices)
                for mi, tris in sorted(by_mat.items()):
                    mat = ob.material_slots[mi].material if mi < len(ob.material_slots) else None
                    chunks = self._split(tris, n)
                    for k, (keys, tl) in enumerate(chunks):
                        name = prefix + clean_name(ob.name) + (f"_mat{mi}" if len(by_mat) > 1 else "") \
                            + (f"_part{k + 1}" if len(chunks) > 1 else "")
                        if name[-2] == "_":         # the engine cuts "_x" off the end of surface names,
                            name += "0"             # which would break the link to the .skin entry
                        while name in used:
                            name += "x"
                        used.add(name)
                        self.surfaces.append({"name": name, "material": mat, "tris": tl, "st": [u for _, u in keys],
                                              "index": np.array([v for v, _ in keys]) + base})
            finally:
                ev.to_mesh_clear()
            self.counts.append(n)
            base += n

    @staticmethod
    def _split(tris, nverts):
        """one MD3 vertex per (vertex, uv) pair, cut into engine-sized chunks"""
        out, vmap, tl = [], {}, []
        for i in flood_order([t[0] for t in tris], nverts):
            keys = list(zip(*tris[i]))
            if len(vmap) + len({k for k in keys if k not in vmap}) > md3.MAX_VERTS or len(tl) >= md3.MAX_TRIS:
                out.append((list(vmap), tl))
                vmap, tl = {}, []
            a, b, c = (vmap.setdefault(k, len(vmap)) for k in keys)
            tl.append((a, c, b))            # Quake front faces are clockwise
        out.append((list(vmap), tl))
        return out

    def sample(self, dg, mat):
        cos, nos = [], []
        for ob, n in zip(self.objects, self.counts):
            ev = ob.evaluated_get(dg)
            me = ev.to_mesh()
            try:
                if len(me.vertices) != n:
                    raise Q3Error(f"'{ob.name}' changes its vertex count during the animation; MD3 cannot store that")
                co, no = np.empty(n * 3, np.float32), np.empty(n * 3, np.float32)
                me.vertices.foreach_get("co", co)
                me.vertex_normals.foreach_get("vector", no)
            finally:
                ev.to_mesh_clear()
            full = mat @ ev.matrix_world
            m = np.array(full)
            nm = np.array(full.to_3x3().inverted_safe().transposed())
            cos.append(co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
            nos.append(no.reshape(-1, 3) @ nm.T)
        co, no = np.concatenate(cos), np.concatenate(nos)
        return co, no / np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-9)


class Seams:
    """One shared normal for vertices that touch across lower/upper and upper/head.

    Each part computes its normals without knowing its neighbour, which shows as a hard line at waist and neck.
    The seam rings move rigidly with their tag, so a normal fixed in tag space matches for every combination of
    torso and leg animations the game plays."""

    def __init__(self, parts, dg, q3, tag_matrix):
        self.rings = {label: [] for label in parts}
        world = {label: p.sample(dg, q3) for label, p in parts.items()}
        for a, b, tag in (("lower", "upper", "tag_torso"), ("upper", "head", "tag_head")):
            (ca, na), (cb, nb) = world[a], world[b]
            kd = KDTree(len(cb))
            for i, c in enumerate(cb):
                kd.insert(c, i)
            kd.balance()
            sums = {}                               # position -> [normal sum, vertices of a, vertices of b]
            for i, c in enumerate(ca):
                for co, j, _d in kd.find_range(c, .02):
                    if float(na[i] @ nb[j]) > .25:  # an edge sharper than 75 degrees is meant to be seen
                        e = sums.setdefault(tuple(round(x, 1) for x in co), [np.zeros(3), set(), set()])
                        e[1].add(i); e[2].add(j)
            if not sums:
                continue
            rot = np.array(tag_matrix(tag, dg).to_3x3())
            for label, k, n in ((a, 1, na), (b, 2, nb)):
                for e in sums.values():
                    e[0] = e[0] + np.mean([n[v] for v in e[k]], axis=0)
            for label, k in ((a, 1), (b, 2)):
                idx = np.array([v for e in sums.values() for v in e[k]])
                no = np.array([e[0] / np.linalg.norm(e[0]) for e in sums.values() for _ in e[k]]) @ rot
                self.rings[label].append((tag, idx, no))

    def apply(self, label, sample, space, tag_matrix, dg):
        """space: Quake world -> the space the sample is in"""
        co, no = sample
        for tag, idx, n in self.rings[label]:
            no[idx] = n @ np.array((space @ tag_matrix(tag, dg)).to_3x3()).T
        return co, no


# ------------------------------------------------------------------ playing clips
class Player:
    """Plays one action at a time on the armature and puts everything back afterwards."""

    def __init__(self, scene, arm):
        self.scene, self.arm = scene, arm

    def __enter__(self):
        ad = self.arm.animation_data or self.arm.animation_data_create()
        self.old = (self.scene.frame_current, self.scene.frame_subframe, ad.action, ad.action_slot,
                    [(t, t.mute, t.is_solo) for t in ad.nla_tracks], ad.use_nla,
                    [(b, b.matrix_basis.copy()) for b in self.arm.pose.bones])
        ad.use_nla = False
        return self

    def play(self, action):
        # reset first, so channels a clip does not key cannot leak in from the clip before
        for b in self.arm.pose.bones:
            b.matrix_basis = Matrix()
        ad = self.arm.animation_data
        ad.action = action
        if ad.action_slot is None:
            slots = list(ad.action_suitable_slots)
            if not slots:
                raise Q3Error(f"Action '{action.name}' has no animation for '{self.arm.name}'")
            ad.action_slot = slots[0]

    def frame(self, f):
        self.scene.frame_set(f)
        return bpy.context.evaluated_depsgraph_get()

    def __exit__(self, *_):
        frame, sub, action, slot, _tracks, use_nla, pose = self.old
        ad = self.arm.animation_data
        ad.action = action
        if action and slot:
            ad.action_slot = slot
        ad.use_nla = use_nla
        for b, m in pose:
            b.matrix_basis = m
        self.scene.frame_set(frame, subframe=sub)


# ------------------------------------------------------------------ textures and icons
def write_tga(path, px, w, h):
    """px: float RGBA, bottom row first (Blender's order and TGA's)"""
    a = (np.clip(np.asarray(px, np.float32).reshape(h, w, 4), 0, 1) * 255 + .5).astype(np.uint8)[:, :, [2, 1, 0, 3]]
    a[:, :, 3] = 255
    with open(path, "wb") as f:
        f.write(struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 8) + a.tobytes())


def write_textures(parts, folder, qdir, limit, warnings):
    """{material: in-game path}, [files]"""
    paths, by_image, files, used = {}, {}, [], set()
    for mat in dict.fromkeys(s["material"] for p in parts for s in p.surfaces):
        img = image_of(mat)
        if img in by_image and img is not None:
            paths[mat] = by_image[img]
            continue
        stem = clean_name(mat.name if mat else "default")[:24]
        while stem in used:
            stem += "x"
        used.add(stem)
        if img is None:
            warnings.append(f"Material '{mat.name if mat else 'none'}' has no base colour image; wrote a flat colour")
            fn = stem + ".tga"
            write_tga(os.path.join(folder, fn), (flat_colour(mat) + [1]) * 64, 8, 8)
        else:
            fn = stem + ".jpg"
            c = img.copy()
            try:
                if not c.size[0]:
                    raise Q3Error(f"Image '{img.name}' cannot be read. Is the file missing?")
                size = [1 << int(math.log2(min(limit, max(1, s)))) for s in img.size]      # the engine wants powers of two
                if tuple(size) != tuple(img.size):
                    c.scale(*size)
                c.file_format = 'JPEG'
                c.save(filepath=os.path.join(folder, fn), quality=92)
            finally:
                bpy.data.images.remove(c)
        files.append(fn)
        paths[mat] = f"{qdir}/{fn}"
        if img is not None:
            by_image[img] = paths[mat]
    return paths, files


def render_icon(cfg, dg, head, torso, folder):
    """64x64 portrait, rendered in a throw-away scene so the user's render settings are never touched"""
    sc = bpy.data.scenes.new("Q3_TMP_ICON")
    cam_data = bpy.data.cameras.new("Q3_TMP_ICON")
    cam = bpy.data.objects.new("Q3_TMP_ICON", cam_data)
    png, meshes, lo, hi = os.path.join(folder, "_icon_tmp.png"), [], None, None
    try:
        for ob in head + torso:
            ev = ob.evaluated_get(dg)
            me = bpy.data.meshes.new_from_object(ev, depsgraph=dg)
            meshes.append(me)
            me.transform(ev.matrix_world)
            sc.collection.objects.link(bpy.data.objects.new("Q3_TMP_ICON", me))
            if ob in head:
                co = np.empty(len(me.vertices) * 3, np.float32)
                me.vertices.foreach_get("co", co)
                co = co.reshape(-1, 3)
                lo = co.min(0) if lo is None else np.minimum(lo, co.min(0))
                hi = co.max(0) if hi is None else np.maximum(hi, co.max(0))
        size = float(max(hi - lo))
        ax = axes(cfg.forward)
        d = (ax.col[0] + ax.col[1] * .35 + ax.col[2] * .05).normalized()
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam_data.type, cam_data.ortho_scale = 'ORTHO', size * 1.25
        cam_data.clip_start, cam_data.clip_end = size * .01, size * 40
        cam.location = Vector((lo + hi) / 2) + d * size * 10
        cam.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
        sc.render.engine = 'BLENDER_WORKBENCH'
        sc.display.shading.light, sc.display.shading.color_type = 'FLAT', 'TEXTURE'
        sc.view_settings.view_transform = 'Standard'
        sc.render.resolution_x = sc.render.resolution_y = 64
        sc.render.resolution_percentage = 100
        sc.render.image_settings.file_format = 'PNG'
        sc.render.filepath = png
        bpy.ops.render.render(write_still=True, scene=sc.name)
        im = bpy.data.images.load(png)
        try:
            return np.array(im.pixels[:], np.float32)
        finally:
            bpy.data.images.remove(im)
    finally:
        for o in list(sc.collection.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for me in meshes:
            bpy.data.meshes.remove(me)
        bpy.data.cameras.remove(cam_data)
        bpy.data.scenes.remove(sc)
        if os.path.exists(png):
            os.remove(png)


# ------------------------------------------------------------------ the export
def export(context, out_dir, progress=lambda f: None):
    scene, cfg = context.scene, context.scene.q3_player
    errors, warnings = check(context)
    if errors:
        raise Q3Error("; ".join(errors))
    clips, _ = clip_table(cfg)
    name = cfg.model_name
    qdir = f"models/players/{name}"
    folder = os.path.join(out_dir, *qdir.split("/"))
    os.makedirs(folder, exist_ok=True)

    q3 = to_quake(cfg)
    tag = {t: scene.objects[t] for t in TAGS}

    def tag_matrix(t, dg):
        m = q3 @ tag[t].evaluated_get(dg).matrix_world
        r = m.to_3x3().normalized().to_4x4()
        r.translation = m.translation
        return r

    frames = {"lower": [], "upper": [], "head": []}
    tags = {"lower": [], "upper": [], "head": []}
    numbering, first, icon, parts = [], 0, None, None
    total = sum(c[3] for c in clips)
    with Player(scene, cfg.armature) as player:
        for cname, action, start, count, loop, fps in clips:
            player.play(action)
            numbering.append((first, count, loop, fps, cname))
            for i in range(count):
                dg = player.frame(start + i)
                if parts is None:
                    parts = {label: Part(part_objects(scene, key), prefix, dg) for key, label, prefix in PARTS}
                    seams = Seams(parts, dg, q3, tag_matrix)
                torso = tag_matrix("tag_torso", dg)
                inv = torso.inverted()
                if not cname.startswith("TORSO"):
                    frames["lower"].append(seams.apply("lower", parts["lower"].sample(dg, q3), Matrix(), tag_matrix, dg))
                    tags["lower"].append({"tag_torso": torso})
                if not cname.startswith("LEGS"):
                    frames["upper"].append(seams.apply("upper", parts["upper"].sample(dg, inv @ q3), inv, tag_matrix, dg))
                    tags["upper"].append({"tag_head": inv @ tag_matrix("tag_head", dg),
                                          "tag_weapon": inv @ tag_matrix("tag_weapon", dg), "tag_torso": Matrix()})
                if cname == "TORSO_STAND" and i == 0:
                    inv = tag_matrix("tag_head", dg).inverted()
                    frames["head"].append(seams.apply("head", parts["head"].sample(dg, inv @ q3), inv, tag_matrix, dg))
                    tags["head"].append({"tag_head": Matrix()})
                    if cfg.write_icon:
                        icon = render_icon(cfg, dg, parts["head"].objects, parts["upper"].objects, folder)
                progress((first + i + 1) / total)
            first += count

    files = []

    def text(fn, content):
        with open(os.path.join(folder, fn), "w", newline="\n") as f:
            f.write(content)
        files.append(fn)

    tex, tex_files = write_textures(parts.values(), folder, qdir, int(cfg.texture_size), warnings)
    files += tex_files
    info = []
    for label, p in parts.items():
        md3.write(os.path.join(folder, label + ".md3"), f"{qdir}/{label}.md3", p.surfaces, frames[label], tags[label])
        files.append(label + ".md3")
        tris = sum(len(s["tris"]) for s in p.surfaces)
        info.append(f"{label}.md3: {len(frames[label])} frames, {len(p.surfaces)} surfaces, {tris} triangles")
        for skin in ("default", "red", "blue"):
            text(f"{label}_{skin}.skin", "".join(f"{s['name']},{tex[s['material']]}\n" for s in p.surfaces)
                 + "".join(f"{t},\n" for t in tags[label][0]))
    text("animation.cfg", f"// animation config file\n\nsex\t{cfg.sex}\nfootsteps {cfg.footsteps}\n\n"
         "// first frame, num frames, looping frames, frames per second\n\n"
         + "".join(f"{a}\t{b}\t{c}\t{d}\t\t// {n}\n" for a, b, c, d, n in numbering))
    if icon is not None:
        for skin in ("default", "red", "blue"):
            write_tga(os.path.join(folder, f"icon_{skin}.tga"), icon, 64, 64)
            files.append(f"icon_{skin}.tga")

    packed = [(os.path.join(folder, f), f"{qdir}/{f}") for f in files]
    if cfg.write_bot:
        os.makedirs(os.path.join(out_dir, "scripts"), exist_ok=True)
        bot = os.path.join(out_dir, "scripts", name + ".bot")
        with open(bot, "w", newline="\n") as f:
            f.write(f"{{\nname\t\t{name.capitalize()}\nmodel\t\t{name}\naifile\t\t{cfg.bot_ai}\n}}\n")
        packed.append((bot, f"scripts/{name}.bot"))
    if cfg.write_pk3:
        pk3 = os.path.join(out_dir, f"zz_{name}.pk3")
        # explicit folder entries: the player menu finds models by listing the folders in models/players
        dirs = ["models/", "models/players/", qdir + "/"] + (["scripts/"] if cfg.write_bot else [])
        with zipfile.ZipFile(pk3, "w", zipfile.ZIP_DEFLATED) as z:
            for d in dirs:
                z.writestr(zipfile.ZipInfo(d, (2000, 1, 1, 0, 0, 0)), b"")
            for src, dst in packed:
                z.write(src, dst)
        info.append(f"Wrote {pk3}")
        if cfg.install_dir:
            target = bpy.path.abspath(cfg.install_dir)
            if not os.path.isdir(target):
                raise Q3Error(f"Exported, but the baseq3 folder does not exist: {target}")
            shutil.copyfile(pk3, os.path.join(target, os.path.basename(pk3)))
            info.append(f"Installed to {target}")
    return info, warnings
