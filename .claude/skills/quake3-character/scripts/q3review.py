"""Look at and check a character made with q3char.py / q3anims.py. Renders in a throw-away scene."""
import os
import tempfile

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

import q3char

V = Vector


class Studio:
    def __init__(s, objects, size, xray=False):
        s.sc = bpy.data.scenes.new("Q3_TMP_view")
        s.made = []
        for o in objects:
            s.sc.collection.objects.link(o)
        s.cam = s.add("Q3_TMP_cam", bpy.data.cameras.new("Q3_TMP_cam"))
        s.cam.data.type = 'ORTHO'
        s.cam.data.clip_start, s.cam.data.clip_end = .001, 1e5
        s.sc.camera = s.cam
        r = s.sc.render
        r.engine = 'BLENDER_WORKBENCH'
        r.resolution_x = r.resolution_y = size
        r.resolution_percentage = 100
        r.image_settings.file_format = 'PNG'
        s.sc.view_settings.view_transform = 'Standard'
        sh = s.sc.display.shading
        sh.light, sh.color_type = 'STUDIO', 'TEXTURE'
        sh.show_xray, sh.xray_alpha = xray, .35
        s.tmp = os.path.join(tempfile.mkdtemp(prefix="q3view_"), "t.png")

    def add(s, name, data):
        o = bpy.data.objects.new(name, data)
        s.sc.collection.objects.link(o); s.made.append(o)
        return o

    def shot(s, target, direction, size):
        d = V(direction).normalized()
        s.cam.location = V(target) + d * size * 10
        s.cam.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
        s.cam.data.ortho_scale = size
        s.sc.render.filepath = s.tmp
        bpy.ops.render.render(write_still=True, scene=s.sc.name)
        im = bpy.data.images.load(s.tmp)
        w, h = im.size
        a = np.array(im.pixels[:], np.float32).reshape(h, w, 4)
        bpy.data.images.remove(im)
        return a

    def close(s):
        for o in s.made:
            d = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if d is not None:
                (bpy.data.cameras if isinstance(d, bpy.types.Camera) else bpy.data.meshes).remove(d)
        bpy.data.scenes.remove(s.sc)
        if os.path.exists(s.tmp):
            os.remove(s.tmp)
        os.rmdir(os.path.dirname(s.tmp))


def tile(images, cols, path):
    h, w = images[0].shape[:2]
    rows = -(-len(images) // cols)
    out = np.zeros((rows * h, cols * w, 4), np.float32); out[..., 3] = 1
    for i, a in enumerate(images):
        r, c = rows - 1 - i // cols, i % cols
        out[r * h:(r + 1) * h, c * w:(c + 1) * w, :3] = a[..., :3]
    im = bpy.data.images.new("Q3_TMP_sheet", cols * w, rows * h)
    im.pixels.foreach_set(out.ravel())
    im.filepath_raw, im.file_format = path, 'PNG'
    im.save()
    bpy.data.images.remove(im)
    print("wrote", path)


def box_mesh(name, dims, centre):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation(centre) @ Matrix.Diagonal((*dims, 1)))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    return me


LINKS = (("pelvis", "waist"), ("waist", "chest"), ("chest", "neck"), ("neck", "head"), ("head", "head_top"))
SIDE_LINKS = (("shoulder", "elbow"), ("elbow", "wrist"), ("wrist", "knuckle"), ("knuckle", "fingertip"), ("thumb_base", "thumb_tip"),
              ("hip", "knee"), ("knee", "ankle"), ("ankle", "ball"), ("ball", "toe"), ("ankle", "heel"))


def overlay(spec, path, size=700):
    """landmarks drawn through the see-through mesh: front, side, back, both hands' view, foot"""
    src = spec["meshes"]
    names = [src] if isinstance(src, str) else [n for v in src.values() for n in v] if isinstance(src, dict) else src
    obs = [bpy.data.objects[n] for n in names]
    old = [(o, o.hide_render) for o in obs]
    mods = [(m, m.show_render) for o in obs for m in o.modifiers]
    b = q3char.Body(spec)
    bm = bmesh.new()

    def stick(p, q):
        d = q - p
        if d.length < 1e-6:
            return
        m = Matrix.Translation((p + q) / 2) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        bmesh.ops.create_cone(bm, segments=6, radius1=.009 * b.k, radius2=.003 * b.k, depth=d.length, matrix=m)

    def ball(p, r=.012):
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r * b.k, matrix=Matrix.Translation(p))
    for a, c in LINKS:
        stick(b.C[a], b.C[c])
    for n in b.C:
        ball(b.C[n])
    for x in "LR":
        for a, c in SIDE_LINKS:
            stick(b.S[x][a], b.S[x][c])
        for n in b.S[x]:
            ball(b.S[x][n], .007 if n in ("knuckle", "fingertip", "thumb_base", "thumb_tip", "ball", "toe", "heel") else .012)
    # thin plates at the two cuts
    for z, w in ((b.C["waist"].z, .34), (b.C["head"].z, .24)):
        bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation((0, b.C["waist"].y, z)) @ Matrix.Diagonal((w * b.k, w * b.k, .003 * b.k, 1)))
    me = bpy.data.meshes.new("Q3_TMP_marks"); bm.to_mesh(me); bm.free()
    mat = bpy.data.materials.new("Q3_TMP_marks"); mat.diffuse_color = (1, .45, 0, 1); me.materials.append(mat)
    st = Studio(obs, size, xray=True)
    try:
        for m, _ in mods:
            m.show_render = False
        for o in obs:
            o.hide_render = False
        mk = st.add("Q3_TMP_marks", me); mk.matrix_world = b.matrix
        r, H = b.rot, b.height
        w = lambda p: b.matrix @ p
        c = w(V((0, 0, H / 2)))
        span = max(H, 2 * abs(b.S["L"]["fingertip"].x)) * 1.05
        hand = w(b.S["L"]["knuckle"].lerp(b.S["L"]["wrist"], .5))
        foot = w(b.S["L"]["ball"].lerp(b.S["L"]["ankle"], .5))
        tile([st.shot(c, r @ V((0, -1, 0)), span), st.shot(c, r @ V((1, 0, 0)), span), st.shot(w(V((0, 0, b.C["chest"].z))), r @ V((0, -1, 0)), H * .5),
              st.shot(hand, r @ V((0, 0, 1)), H * .2), st.shot(hand, r @ V((0, -1, 0)), H * .2), st.shot(foot, r @ V((1, 0, .2)), H * .2)], 3, path)
    finally:
        for m, v in mods:
            m.show_render = v
        for o, v in old:
            o.hide_render = v
        st.close()
        bpy.data.materials.remove(mat)


def sheet(body, rig, parts, poses, path, views=((.35, -1, .15),), cols=6, size=340, zoom=1.25, target=None):
    """poses: ["LEGS_RUN:0,3,6", ...]; views are directions from the character (canonical: -Y is its front)"""
    acts = {a["q3_name"]: a for a in bpy.data.actions if a.get("q3_char") == body.name}
    ad = rig.animation_data
    main = bpy.context.scene
    keep, keep_frame = (ad.action, ad.use_nla), main.frame_current
    basis = [(p, p.matrix_basis.copy()) for p in rig.pose.bones]
    tag = bpy.data.objects["tag_weapon"]
    st = Studio([rig, tag, *parts.values()], size)
    H, out = body.height, []
    try:
        u = 1 / body.units
        g = st.add("Q3_TMP_gun", box_mesh("Q3_TMP_gun", (13 * u, 1.6 * u, 2.2 * u), (3.5 * u, 0, 1.4 * u)))     # a typical weapon
        g.parent = tag
        fl = st.add("Q3_TMP_floor", box_mesh("Q3_TMP_floor", (4 * H, 4 * H, .001 * H), (0, 0, -.001 * H)))
        fl.matrix_world = body.matrix
        ad.use_nla = False
        for item in poses:
            name, frames = item.split(":")
            ad.action = acts[name]; ad.action_slot = acts[name].slots[0]
            for f in frames.split(","):
                main.frame_set(int(f))          # renders of another scene still use the active scene's frame
                st.sc.frame_set(int(f))
                vl = st.sc.view_layers[0]
                p = rig.evaluated_get(vl.depsgraph).pose.bones["pelvis"].matrix.translation.copy()
                c = body.matrix @ (V((p.x * .6, p.y * .6, H * .46)) if target is None else V(target))
                for d in views:
                    out.append(st.shot(c, body.rot @ V(d), H * zoom))
        tile(out, cols, path)
    finally:
        ad.action, ad.use_nla = keep
        for p, m in basis:
            p.matrix_basis = m
        st.close()
        main.frame_set(keep_frame)


def controls(body, rig, parts, path, size=520):
    """the control shapes drawn over the character: IK set in front and three-quarter view, FK set, hand and foot close-ups"""
    acts = {a["q3_name"]: a for a in bpy.data.actions if a.get("q3_char") == body.name}
    ad, sc = rig.animation_data, bpy.context.scene
    keep = (ad.action, ad.use_nla, sc.frame_current, [(p, p.matrix_basis.copy()) for p in rig.pose.bones])
    st = Studio(list(parts.values()), size)
    mats, H = {}, body.height

    def wires(fk, radius):
        """the shapes as thin tubes; a background Blender cannot draw bone shapes themselves"""
        old = [o for o in st.made if o.name.startswith("Q3_TMP_wire")]
        for o in old:
            st.made.remove(o); me = o.data
            bpy.data.objects.remove(o, do_unlink=True); bpy.data.meshes.remove(me)
        bpy.context.view_layer.update()
        ev, sets = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()), {}
        for pb in ev.pose.bones:
            cols = {c.name.split(".")[0] for c in rig.data.bones[pb.name].collections}
            if pb.custom_shape and not (cols & ({"Arm IK", "Leg IK"} if fk else {"Arm FK", "Leg FK"}) and pb.name[:3] != "toe"):
                sets.setdefault(tuple(pb.color.custom.normal), []).append(pb)
        for col, pbs in sets.items():
            bm = bmesh.new()
            for pb in pbs:
                m = body.matrix @ pb.matrix @ Matrix.Scale(pb.length if pb.use_custom_shape_bone_size else 1, 4)
                me = pb.custom_shape.data
                for e in me.edges:
                    p, q = (m @ me.vertices[i].co for i in e.vertices)
                    d = q - p
                    if d.length > 1e-7:
                        bmesh.ops.create_cone(bm, segments=5, radius1=radius, radius2=radius, depth=d.length, matrix=Matrix.Translation(
                            (p + q) / 2) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4())
            me = bpy.data.meshes.new("Q3_TMP_wire"); bm.to_mesh(me); bm.free()
            if col not in mats:
                mats[col] = bpy.data.materials.new("Q3_TMP_wire"); mats[col].diffuse_color = (*col, 1)
            me.materials.append(mats[col])
            st.add("Q3_TMP_wire", me).show_in_front = True
    try:
        ad.action, ad.use_nla = None, False
        for p, _ in keep[3]:
            p.matrix_basis = Matrix()
        r, w = body.rot, lambda p: body.matrix @ p
        q = body.S["L"]
        c, span = w(V((0, 0, H * .52))), max(H * 1.12, 2.3 * abs(q["fingertip"].x))
        wires(False, .0022 * H)
        out = [st.shot(c, r @ V((0, -1, 0)), span), st.shot(c, r @ V((.8, -1, .35)), span)]
        wires(False, .0008 * H)
        out += [st.shot(w(q["knuckle"]), r @ V((.5, -1, .5)), H * .28), st.shot(w(q["ball"].lerp(q["ankle"], .5)), r @ V((1, -.7, .6)), H * .30)]
        wires(True, .0022 * H)
        out.insert(2, st.shot(c, r @ V((.8, -1, .35)), span))
        ad.action = acts["TORSO_STAND"]; ad.action_slot = ad.action.slots[0]
        sc.frame_set(0); st.sc.frame_set(0)
        wires(False, .0022 * H)
        out.append(st.shot(c, r @ V((-1, -.8, .3)), span))
        tile(out, 3, path)
    finally:
        ad.action, ad.use_nla = keep[:2]
        for p, m in keep[3]:
            p.matrix_basis = m
        st.close(); sc.frame_set(keep[2])
        for m in mats.values():
            bpy.data.materials.remove(m)


def check(body, rig, parts):
    """numbers for every clip; prints PROBLEM lines, returns how many"""
    acts = sorted((a for a in bpy.data.actions if a.get("q3_char") == body.name), key=lambda a: a.name)
    sc, ad, bad = bpy.context.scene, rig.animation_data, 0
    keep = (sc.frame_current, ad.action, ad.use_nla)
    inv, k = np.array(body.matrix.inverted()), body.k

    def problem(t):
        nonlocal bad
        bad += 1; print("PROBLEM", t)
    if len(acts) != 25:
        problem(f"{len(acts)} clips instead of 25")
    lead = {}
    for p, o in parts.items():
        names = [g.name.split(".")[0] for g in o.vertex_groups]
        lead[p] = np.array([names[max(v.groups, key=lambda g: g.weight).group] if v.groups else "none" for v in o.data.vertices])
        if (lead[p] == "none").any():
            problem(f"{p}: {(lead[p] == 'none').sum()} vertices without weights")
    pairs = {}
    for a, b2 in (("lower", "upper"), ("upper", "head")):
        s = sorted(q3char.seam(parts[a].data, parts[b2].data, 1e-4 * body.height))
        kd = q3char.KDTree(len(parts[b2].data.vertices))
        for v in parts[b2].data.vertices:
            kd.insert(v.co, v.index)
        kd.balance()
        pairs[(a, b2)] = (np.array(s, int), np.array([kd.find(parts[a].data.vertices[i].co)[1] for i in s], int))
    edge = {p: np.array([e.vertices[:] for e in o.data.edges]) for p, o in parts.items()}
    rest = {p: np.array([v.co for v in o.data.vertices]) for p, o in parts.items()}
    try:
        ad.use_nla = False
        for a in acts:
            ad.action = a; ad.action_slot = a.slots[0]
            n, low, gap, prev, first, steps, stretch = a["q3_name"], {}, 0, None, None, [], (0, "")
            for f in range(int(a.frame_end) + 1):
                sc.frame_set(f)
                dg = bpy.context.evaluated_depsgraph_get()
                P = {}
                for p, o in parts.items():
                    ev = o.evaluated_get(dg)
                    co = np.empty(len(ev.data.vertices) * 3, np.float32); ev.data.vertices.foreach_get("co", co)
                    m = inv @ np.array(ev.matrix_world)
                    P[p] = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
                    z = P[p][:, 2]
                    i = int(z.argmin())
                    if z[i] < low.get("z", 9):
                        low = {"z": float(z[i]), "bone": lead[p][i], "f": f}
                    L0 = np.linalg.norm(rest[p][edge[p][:, 0]] - rest[p][edge[p][:, 1]], axis=1)
                    L1 = np.linalg.norm(P[p][edge[p][:, 0]] - P[p][edge[p][:, 1]], axis=1)
                    d = (L1 - L0) / k
                    j = int(d.argmax())
                    if d[j] > stretch[0]:
                        stretch = (float(d[j]), f"{p}/{lead[p][edge[p][j, 0]]} f{f}")
                for (x, y), (i, j) in pairs.items():
                    if len(i):
                        gap = max(gap, float(np.linalg.norm(P[x][i] - P[y][j], axis=1).max()) / k)
                allp = np.concatenate([P[p] for p in ("lower", "upper", "head")])
                if prev is not None:
                    steps.append(float(np.linalg.norm(allp - prev, axis=1).max()))
                first = allp if first is None else first
                prev = allp
            if a["q3_loop"] and steps and np.linalg.norm(first - prev, axis=1).max() > 1.6 * max(steps):
                problem(f"{n}: jump where the loop restarts")
            if low["z"] * body.units < -2:          # id's own Major dips about 2 units below
                problem(f"{n}: {-low['z'] * body.units:.1f} Quake units below the floor ({low['bone']}, frame {low['f']})")
            if n.startswith("LEGS_") and n not in ("LEGS_SWIM", "LEGS_JUMP", "LEGS_JUMPB") and low["z"] > .05 * k:
                problem(f"{n}: never touches the floor")
            if n.startswith("BOTH_DEAD") and not n.startswith("BOTH_DEATH"):
                t = np.concatenate([P[p][np.isin(lead[p], ["pelvis", "spine_01", "spine_02", "chest", "clavicle"])][:, 2] for p in ("lower", "upper")])
                if t.min() > .08 * k or np.median(t) > .34 * k:
                    problem(f"{n}: the trunk is not lying on the floor (lowest {t.min() / k:.2f}, middle {np.median(t) / k:.2f})")
                else:
                    print(f"{n}: trunk lowest {t.min() / k:.3f}, middle {np.median(t) / k:.2f}")
            if gap > 2e-3:
                problem(f"{n}: seam opens by {gap * k * body.units:.2f} Quake units")
            if stretch[0] > .12:
                problem(f"{n}: an edge stretches by {stretch[0]:.2f} reference units at {stretch[1]} - look for bad weights there")
    finally:
        ad.action, ad.use_nla = keep[1], keep[2]
        sc.frame_set(keep[0])
    print("check finished,", bad, "problem(s)")
    return bad
