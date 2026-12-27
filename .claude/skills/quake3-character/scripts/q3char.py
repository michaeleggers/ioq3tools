"""Quake 3 character rigging: measure -> prepare (split) -> rig -> skin -> tags. Blender 4.4+.

Works on COPIES in a collection "Q3_<name>"; the source meshes are only hidden.
All landmarks in a spec are WORLD coordinates; "left" is the character's own left.
Inside the armature, space is canonical: faces -Y, left = +X, floor z = 0, Blender units.
See references/spec.md for the spec format.
"""
import math
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

import q3controls

V = Vector
FORWARD = {"-Y": (0, -1, 0), "+Y": (0, 1, 0), "+X": (1, 0, 0), "-X": (-1, 0, 0)}
SIDE = ("shoulder", "elbow", "wrist", "knuckle", "fingertip", "thumb_base", "thumb_tip",
        "hip", "knee", "ankle", "heel", "ball", "toe")
CENTRE = ("pelvis", "waist", "chest", "neck", "head", "head_top")


# ------------------------------------------------------------------ frames
def turn(forward):
    """rotation taking canonical space (faces -Y) to world"""
    f = V(FORWARD[forward]); u = V((0, 0, 1)); left = u.cross(f)
    return Matrix((left, -f, u)).transposed()


def world_points(objects):
    out = []
    for o in objects:
        co = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", co)
        m = np.array(o.matrix_world)
        out.append(co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
    return np.concatenate(out)


class Slicer:
    """cross sections of the mesh by planes (works on very low polygon meshes, where few vertices sit near a plane)"""

    def __init__(self, objects, rot):
        P, E, base = [], [], 0
        r = np.array(rot)
        for o in objects:
            p = world_points([o]) @ r            # world -> canonical orientation
            e = np.empty(len(o.data.edges) * 2, np.int32); o.data.edges.foreach_get("vertices", e)
            P.append(p); E.append(e.reshape(-1, 2) + base); base += len(p)
        self.P, self.E = np.concatenate(P), np.concatenate(E)

    def cut(self, point, normal):
        n = np.asarray(normal, float); n /= np.linalg.norm(n)
        d = (self.P - np.asarray(point)) @ n
        a, b = self.E.T
        k = (d[a] <= 0) != (d[b] <= 0)
        a, b = a[k], b[k]
        t = d[a] / (d[a] - d[b])
        return self.P[a] + (self.P[b] - self.P[a]) * t[:, None]


# ------------------------------------------------------------------ measuring
def mid(p):
    return (p.min(0) + p.max(0)) / 2


def measure(objects, forward="-Y"):
    """First guess at every landmark (world coordinates) for a standing T- or A-pose. ALWAYS check it with
    q3review.overlay() and correct it: clothing, hair, weapons and unusual bodies fool it."""
    rot = turn(forward)
    S = Slicer(objects, rot)
    P = S.P
    lo, hi = P.min(0), P.max(0)
    H, z0 = hi[2] - lo[2], lo[2]
    # centre line from the legs/torso, not from the arms
    core = S.cut((0, 0, z0 + .62 * H), (0, 0, 1))
    cx = float(np.median(core[:, 0]))
    band = lambda f, w: (lambda c: c[abs(c[:, 0] - cx) < w * H])(S.cut((0, 0, z0 + f * H), (0, 0, 1)))
    J = {}
    # neck = smallest section between shoulders and chin (area, not width: a jaw is narrow but deep)
    fs = np.arange(.80, .905, .005)
    sec = [np.ptp(c[:, 0]) * np.ptp(c[:, 1]) if len(c) > 3 else 9e9 for c in (band(f, .13) for f in fs)]
    nf = float(fs[int(np.argmin(sec))])
    n = mid(band(nf, .13))
    J["head"] = n
    J["head_top"] = np.array((cx, n[1], hi[2]))
    J["neck"] = np.array((cx, n[1] + .006 * H, n[2] - .035 * H))
    # waist = narrowest section between hips and ribs
    ws = np.arange(.55, .66, .005)
    wid = [np.ptp(band(f, .17)[:, 0]) if len(band(f, .17)) > 3 else 9 for f in ws]
    wf = float(ws[int(np.argmin(wid))])
    w = mid(band(wf, .17))
    J["waist"] = np.array((cx, w[1], w[2]))
    J["pelvis"] = np.array((cx, w[1], w[2] - .075 * H))
    c = mid(band((wf + nf) / 2 + .02, .15))
    J["chest"] = np.array((cx, (c[1] + n[1]) / 2, z0 + (wf + (nf - wf) * .60) * H))
    # legs
    def leg(f):
        c = S.cut((0, 0, z0 + f * H), (0, 0, 1))
        c = c[(c[:, 0] > cx + .004 * H) & (c[:, 0] < cx + .27 * H)]
        return mid(c) if len(c) else np.array((cx + .06 * H, w[1], z0 + f * H))
    kn, an, th = leg(.28), leg(.055), leg(.42)
    J["knee"], J["ankle"] = kn, an
    J["hip"] = np.array((cx + max(.045 * H, (th[0] - cx) * .95), (w[1] + th[1]) / 2, z0 + .50 * H))
    foot = P[(P[:, 2] < z0 + .035 * H) & (P[:, 0] > cx)]
    if len(foot):
        toe, heel = foot[foot[:, 1].argmin()], foot[foot[:, 1].argmax()]
    else:
        toe, heel = an + (0, -.10 * H, 0), an + (0, .03 * H, 0)
    J["toe"] = np.array((toe[0], toe[1], z0 + .012 * H))
    J["heel"] = np.array((heel[0], heel[1], z0))
    b = heel + (toe - heel) * .70
    J["ball"] = np.array((b[0], b[1], z0 + .014 * H))
    # arms: walk from the shoulder along the line to the outermost point
    side = P[P[:, 2] > z0 + .35 * H]
    tip = side[side[:, 0].argmax()]
    sh = np.array((cx + .098 * H, n[1], z0 + (nf - .055) * H))
    for _ in range(3):
        ax = tip - sh
        L = np.linalg.norm(ax); u = ax / L

        def arm(t):
            q = sh + ax * t
            c = S.cut(q, u)
            c = c[np.linalg.norm(c - q, axis=1) < .075 * H]
            return mid(c) if len(c) > 2 else q
        a1 = arm(.22)
        el, wr, kc = arm(.42), arm(.755), arm(.88)
        # shoulder joint: extend the upper arm line back to the shoulder's x
        sh = np.array((sh[0], a1[1], np.clip(a1[2] + (a1[2] - el[2]) * .9, sh[2] - .03 * H, sh[2] + .03 * H)))
    J["shoulder"], J["elbow"], J["wrist"], J["knuckle"], J["fingertip"] = sh, el, wr, kc, tip
    # thumb: the hand point that sticks out furthest sideways from the hand axis
    hv = kc - wr; hl = np.linalg.norm(hv); hu = hv / hl
    t = (P - wr) @ hu
    off = P - wr - t[:, None] * hu
    d = np.linalg.norm(off, axis=1)
    k = (t > .1 * hl) & (t < 1.7 * hl) & (d < .10 * H)
    if k.any():
        tt = P[k][d[k].argmax()]
    else:
        tt = wr + hu * hl * .8 + np.array((0, -.04 * H, 0))
    J["thumb_tip"] = tt
    J["thumb_base"] = wr + hv * .25 + (tt - wr - hv * .25) * .25
    R = np.array(rot)
    return {k: [round(float(x), 4) for x in R @ v] for k, v in J.items()}


# ------------------------------------------------------------------ canonical landmarks
class Body:
    """spec -> landmarks in armature space, plus the proportions that scale the animations"""

    def __init__(s, spec, points=None):
        s.spec, s.name = spec, spec["name"]
        s.rot = turn(spec["forward"])
        j = {k: V(v) for k, v in spec["joints"].items()}
        missing = [k for k in SIDE + CENTRE if k not in j]
        if missing:
            raise ValueError(f"spec is missing joints: {missing}")
        floor = spec["floor"]
        s.height = j["head_top"].z - floor
        s.k = s.height / 2.0                               # the clips are authored for a 2.0 tall body
        pel = s.rot.transposed() @ j["pelvis"]
        s.matrix = Matrix.Translation(s.rot @ V((pel.x, pel.y - .04 * s.k, 0)) + V((0, 0, floor))) @ s.rot.to_4x4()
        inv = s.matrix.inverted()
        L = {k: inv @ p for k, p in j.items()}
        s.C = {k: L[k] for k in CENTRE}
        for k in s.C:
            s.C[k].x = 0
        mir = {k: V((-L[k].x, L[k].y, L[k].z)) for k in SIDE}
        for k, v in spec.get("joints_right", {}).items():
            mir[k] = inv @ V(v)
        s.S = {"L": {k: L[k].copy() for k in SIDE}, "R": mir}
        for x in "LR":
            q = s.S[x]
            t = q["toe"] - q["ankle"]
            splay = .8 * math.atan2(t.x, -t.y)
            s.define_bend(q, "hip", "knee", "ankle", V((math.sin(splay), -math.cos(splay), 0)))     # knees follow the toes
            s.define_bend(q, "shoulder", "elbow", "wrist", V((0, 1, 0)))                            # elbows point back
        q = s.S["L"]
        s.ankle_h = q["ankle"].z
        s.leg = (q["knee"] - q["hip"]).length + (q["ankle"] - q["knee"]).length
        s.arm = (q["elbow"] - q["shoulder"]).length + (q["wrist"] - q["elbow"]).length
        s.kl, s.ka = s.leg / .9140, s.arm / .5617
        s.kt = (q["shoulder"].z - s.C["waist"].z) / .405
        s.ks = abs(q["shoulder"].x) / .175
        s.kh = (q["knuckle"] - q["wrist"]).length / .077
        s.units = 60.0 / s.height                          # Quake units per Blender unit
        s.hand = {x: s.hand_axes(x) for x in "LR"}
        s.belly = .17 * s.k
        if points is not None:
            p = (points - np.array(s.matrix.translation)) @ np.array(s.rot)
            z = s.C["waist"].z + .135 * s.kt
            k = (abs(p[:, 2] - z) < .06 * s.k) & (abs(p[:, 0]) < .16 * s.k)
            if k.any():
                s.belly = float(s.C["waist"].y - p[k][:, 1].min())

    def define_bend(s, q, a, m, b, want):
        """In a nearly straight limb, landmark noise would decide which way the joint bends, and the limb would come
        out twisted in every pose. Below a clear bend, use the anatomical direction instead."""
        ax = q[b] - q[a]
        line = q[a] + ax * ((q[m] - q[a]).dot(ax) / ax.length_squared)
        off = q[m] - line
        d = (want - ax * (want.dot(ax) / ax.length_squared)).normalized()
        if off.length < .035 * s.k or off.dot(d) <= 0:
            q[m] = line + d * max(.010 * s.k, off.dot(d))

    def hand_axes(s, x):
        """columns: fingers, palm normal, thumb side"""
        q = s.S[x]
        f = (q["knuckle"] - q["wrist"]).normalized()
        t = q["thumb_tip"] - q["wrist"]
        t = (t - f * t.dot(f)).normalized()
        p = f.cross(t) * (1 if x == "L" else -1)
        return Matrix((f, p, t)).transposed()

    def grip(s, x):
        """middle of a closed fist, in the bind pose"""
        q, a = s.S[x], s.hand[x]
        return q["wrist"] + a.col[0] * .065 * s.kh + a.col[2] * .026 * s.kh + a.col[1] * .032 * s.kh


# ------------------------------------------------------------------ copies and cutting
def collection(name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def clear_character(name):
    """remove what an earlier run of this toolkit made for this character (never the sources)"""
    c = bpy.data.collections.get("Q3_" + name)
    if c:
        for o in list(c.objects):
            d = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if d is not None and d.users == 0:
                (bpy.data.meshes if isinstance(d, bpy.types.Mesh) else bpy.data.armatures).remove(d)


def world_copy(objs, name, col):
    """one new mesh object at the origin holding world-space copies (bind pose, no modifiers)"""
    bm, mats = bmesh.new(), []
    for o in objs:
        me = o.data.copy()
        me.transform(o.matrix_world)
        if o.matrix_world.determinant() < 0:
            me.flip_normals()
        remap = []
        for sl in (o.material_slots or []):
            if sl.material not in mats:
                mats.append(sl.material)
            remap.append(mats.index(sl.material))
        if remap:
            for p in me.polygons:
                p.material_index = remap[min(p.material_index, len(remap) - 1)]
        if me.uv_layers.active:
            me.uv_layers.active.name = "UVMap"
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    for layers in (bm.verts.layers.deform, bm.verts.layers.shape):      # weights and shape keys of an older rig
        for l in list(layers.values()):
            layers.remove(l)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    for m in mats:
        me.materials.append(m)
    me.shade_smooth()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


def split_body(objs, body, col):
    """cut a one-piece character at the waist and neck joints; both sides of a cut share the same vertices"""
    whole = world_copy(objs, "Q3_TMP_whole", col)
    me = whole.data
    me.transform(body.matrix.inverted())
    bm = bmesh.new(); bm.from_mesh(me)
    if len({v.co.to_tuple(6) for v in bm.verts}) < len(bm.verts) * .98:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5 * body.height)
    cuts = body.spec.get("cut", {})
    zs = {"waist": body.C["waist"].z + cuts.get("waist", 0), "neck": body.C["head"].z + cuts.get("neck", 0)}
    lim = {"waist": cuts.get("waist_half_width", .17 * body.height), "neck": cuts.get("neck_half_width", .12 * body.height)}
    tilt = {w: math.tan(math.radians(cuts.get(w + "_tilt", 0))) for w in zs}       # + = higher at the back
    y0 = {"waist": body.C["waist"].y, "neck": body.C["head"].y}
    above = lambda w, p: p.z - zs[w] - tilt[w] * (p.y - y0[w])
    near = {"waist": 9e9, "neck": .15 * body.height}
    barrier = set()
    for w in ("waist", "neck"):
        fs = [f for f in bm.faces if all(abs(v.co.x) < lim[w] and abs(above(w, v.co)) < near[w] for v in f.verts)]
        geom = list({v for f in fs for v in f.verts}) + list({e for f in fs for e in f.edges}) + fs
        r = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-6 * body.height, plane_co=(0, y0[w], zs[w]), plane_no=(0, -tilt[w], 1))
        cut = [e for e in r["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if not cut:
            raise RuntimeError(f"the {w} cut at z={zs[w]:.3f} hit nothing")
        barrier |= set(cut)
        ends = defaultdict(int)
        for e in cut:
            for v in e.verts:
                ends[v] += 1
        loose = [v.co for v, n in ends.items() if n == 1 and not v.is_boundary]
        print(f"{w} cut: {len(cut)} edges" + (f"; NOT CLOSED near canonical {[tuple(round(c, 3) for c in p) for p in loose[:4]]}: "
              f"move the landmark, or change cut['{w}_tilt'] / cut['{w}_half_width']" if loose else ""))
    # connected face regions that do not cross a cut
    bm.faces.ensure_lookup_table()
    label, regions = {}, []
    for f in bm.faces:
        if f in label:
            continue
        i, st, comp = len(regions), [f], []
        label[f] = i
        while st:
            g = st.pop(); comp.append(g)
            for e in g.edges:
                if e in barrier:
                    continue
                for h in e.link_faces:
                    if h not in label:
                        label[h] = i; st.append(h)
        regions.append(comp)
    part = {}
    for comp in regions:
        a = sum(f.calc_area() for f in comp) or 1e-9
        c = sum((f.calc_center_median() * f.calc_area() for f in comp), V()) / a
        name = "head" if above("neck", c) > 0 and abs(c.x) < lim["neck"] else "lower" if above("waist", c) < 0 and abs(c.x) < lim["waist"] * 1.6 else "upper"
        for f in comp:
            part[f.index] = name
    bm.faces.index_update()
    lay = bm.faces.layers.int.new("q3part")
    order = ("lower", "upper", "head")
    idx = {f: order.index(part[f.index]) for f in bm.faces}
    for f, i in idx.items():
        f[lay] = i
    out = {}
    for i, n in enumerate(order):
        b2 = bm.copy(); l2 = b2.faces.layers.int["q3part"]
        bmesh.ops.delete(b2, geom=[f for f in b2.faces if f[l2] != i], context='FACES')
        if not b2.faces:
            raise RuntimeError(f"nothing left for '{n}': check the waist/neck landmarks")
        b2.faces.layers.int.remove(l2)
        m2 = bpy.data.meshes.new(f"{body.name}_{n}")
        b2.to_mesh(m2); b2.free()
        m2.transform(body.matrix)
        for m in me.materials:
            m2.materials.append(m)
        o = bpy.data.objects.new(f"{body.name}_{n}", m2); col.objects.link(o)
        out[n] = o
    bm.free()
    bpy.data.objects.remove(whole, do_unlink=True); bpy.data.meshes.remove(me)
    print("split:", {n: (len(o.data.vertices), sum(len(p.vertices) - 2 for p in o.data.polygons)) for n, o in out.items()})
    return out


def prepare(spec):
    """-> (body, {lower, upper, head})"""
    src = spec["meshes"]
    names = [src] if isinstance(src, str) else src
    flat = [n for v in names.values() for n in v] if isinstance(names, dict) else list(names)
    objs = [bpy.data.objects[n] for n in flat]
    body = Body(spec, world_points(objs))
    clear_character(spec["name"])
    col = collection("Q3_" + spec["name"])
    if isinstance(names, dict):
        parts = {p: world_copy([bpy.data.objects[n] for n in v], f"{spec['name']}_{p}", col) for p, v in names.items()}
    else:
        parts = split_body(objs, body, col)
    for o in objs:
        o.hide_set(True); o.hide_render = True
    return body, parts


# ------------------------------------------------------------------ armature
def bone_table(b):
    C, k, B = b.C, b.k, {}
    up = V((0, 0, 1))
    B["root"] = (V((0, 0, 0)), V((0, -.25 * k, 0)), None, False)
    B["pelvis"] = (C["pelvis"], C["pelvis"].lerp(C["waist"], .98), "root", True)
    s2 = C["waist"].lerp(C["chest"], .5)
    B["spine_01"] = (C["waist"], s2, "pelvis", True)
    B["spine_02"] = (s2, C["chest"], "spine_01", True)
    B["chest"] = (C["chest"], C["neck"], "spine_02", True)
    B["neck"] = (C["neck"], C["head"], "chest", True)
    B["head"] = (C["head"], V((0, C["head"].y, C["head_top"].z)), "neck", True)
    inv = b.matrix.inverted()
    for side, pts in b.spec.get("panels", {}).items():
        a, m, t = (inv @ V(p) for p in pts)
        B[f"cloth_{side}_01"] = (a, m, "pelvis", True)
        B[f"cloth_{side}_02"] = (m, t, f"cloth_{side}_01", True)
    for x, sg in (("L", 1), ("R", -1)):
        q = b.S[x]
        clav = V((sg * .03 * k, C["neck"].y, q["shoulder"].z + .015 * k))
        B[f"clavicle.{x}"] = (clav, q["shoulder"], "chest", True)
        B[f"upperarm.{x}"] = (q["shoulder"], q["elbow"], f"clavicle.{x}", True)
        B[f"lowerarm.{x}"] = (q["elbow"], q["wrist"], f"upperarm.{x}", True)
        B[f"forearm_twist.{x}"] = (q["elbow"].lerp(q["wrist"], .5), q["wrist"], f"lowerarm.{x}", True)
        B[f"hand.{x}"] = (q["wrist"], q["knuckle"], f"lowerarm.{x}", True)
        B[f"fingers.{x}"] = (q["knuckle"], q["fingertip"], f"hand.{x}", True)
        B[f"thumb.{x}"] = (q["thumb_base"], q["thumb_tip"], f"hand.{x}", True)
        B[f"thigh.{x}"] = (q["hip"], q["knee"], "pelvis", True)
        B[f"calf.{x}"] = (q["knee"], q["ankle"], f"thigh.{x}", True)
        B[f"foot.{x}"] = (q["ankle"], q["ball"], f"calf.{x}", True)
        B[f"toe.{x}"] = (q["ball"], q["toe"], f"foot.{x}", True)
        B[f"foot_ik.{x}"] = (q["ankle"], q["ball"], "root", False)
        B[f"hand_ik.{x}"] = (q["wrist"], q["knuckle"], "spine_01", False)
        for n, j, d, p in (("knee_pole", "knee", -1, "root"), ("elbow_pole", "elbow", 1, "spine_01")):
            h = q[j] + V((0, d * .5 * k, 0))
            B[f"{n}.{x}"] = (h, h + V((0, d * .08 * k, 0)), p, False)
    up = q3controls.extend(b, B)
    for n, (h, t, _p, _d) in B.items():
        if (t - h).length < 1e-4 * b.height:
            raise ValueError(f"bone '{n}' has no length: check its landmarks")
    return B, up


def make_armature(b, col):
    arm = bpy.data.armatures.new("RIG_" + b.name)
    ob = bpy.data.objects.new("RIG_" + b.name, arm)
    col.objects.link(ob)
    ob.matrix_world = b.matrix
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    table, up = bone_table(b)
    for n, (h, t, _p, d) in table.items():
        e = arm.edit_bones.new(n)
        e.head, e.tail, e.use_deform = h, t, d
        a = (t - h).normalized()
        e.align_roll(up.get(n) or (V((0, -1, 0)) if abs(a.y) < .7 else V((0, 0, 1))))
    for n, (_h, _t, p, _d) in table.items():
        if p:
            arm.edit_bones[n].parent = arm.edit_bones[p]
    bpy.ops.object.mode_set(mode='OBJECT')
    return ob


def add_constraints(ob):
    pb = ob.pose.bones
    for x in "LR":
        for a, b, tgt, pole, end in (("thigh", "calf", "MCH_ankle", "knee_pole", "foot"),
                                     ("upperarm", "lowerarm", "hand_ik", "elbow_pole", "hand")):
            c = pb[f"{b}.{x}"].constraints.new('IK')
            c.target = c.pole_target = ob
            c.subtarget, c.pole_subtarget = f"{tgt}.{x}", f"{pole}.{x}"
            c.chain_count, c.iterations, c.use_stretch = 2, 200, False
            r = pb[f"{end}.{x}"].constraints.new('COPY_ROTATION')
            r.target, r.subtarget = ob, f"{tgt}.{x}"
        t = pb[f"forearm_twist.{x}"].constraints.new('COPY_ROTATION')
        t.target, t.subtarget = ob, f"hand.{x}"
        t.use_x = t.use_z = False
        t.euler_order = 'YXZ'
        t.target_space = t.owner_space = 'LOCAL'
        t.influence = .6
        # pole angles: search for the value that reproduces the bind pose exactly
        for a, b in (("thigh", "calf"), ("upperarm", "lowerarm")):
            c = next(k for k in pb[f"{b}.{x}"].constraints if k.type == 'IK')
            rest = ob.data.bones[f"{a}.{x}"].matrix_local.to_quaternion()

            def err(v):
                c.pole_angle = (v + math.pi) % math.tau - math.pi
                bpy.context.view_layer.update()
                e = pb[f"{a}.{x}"].matrix.to_quaternion().rotation_difference(rest).angle
                return min(e, math.tau - e)
            v = min((i * math.pi / 4 for i in range(-4, 4)), key=err)
            best, step = err(v), math.pi / 8
            while step > 1e-5:
                for t2 in (v - step, v + step):
                    e = err(t2)
                    if e < best - 1e-9:
                        v, best = t2, e
                        break
                else:
                    step /= 2
            err(v)
    bpy.context.view_layer.update()
    rot = max(math.degrees(min(a, math.tau - a)) for a in (pb[e.name].matrix.to_quaternion().rotation_difference(
        e.matrix_local.to_quaternion()).angle for e in ob.data.bones if not e.name.startswith("VIS_")))
    print(f"bind pose error {rot:.3f} deg")
    if rot > .5:
        raise RuntimeError("the IK does not reproduce the bind pose; check the knee/elbow landmarks")


# ------------------------------------------------------------------ weights
UPPER = {"spine_01", "spine_02", "chest", "neck", "head"}
ARM = {"clavicle", "upperarm", "lowerarm", "forearm_twist", "hand", "fingers", "thumb"}
LEG = {"thigh", "calf", "foot", "toe"}


def allowed(part, bone):
    stem = bone.split(".")[0]
    if part == "upper":
        return bone in UPPER or stem in ARM
    return bone in {"pelvis", "spine_01"} or stem in LEG or bone.startswith("cloth")


def heat(rig, parts, b):
    """bone heat on one welded copy of the body, so weights are continuous across the cuts.
    Welding the cut rings makes those edges non-manifold, and Blender's solver can refuse the
    whole mesh for it (or for a defect in one part); then solve each part on its own instead."""
    segs = [(e.name, e.head_local.copy(), e.tail_local.copy()) for e in rig.data.bones if e.use_deform]
    inv = b.matrix.inverted()

    def solve(me, tag):
        tmp = bpy.data.objects.new("Q3_TMP_skin", me)
        bpy.context.scene.collection.objects.link(tmp)
        bpy.ops.object.select_all(action='DESELECT')
        tmp.select_set(True); rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        names = {g.index: g.name for g in tmp.vertex_groups}
        data = [(v.co.copy(), {names[g.group]: g.weight for g in v.groups if g.weight > 1e-4}) for v in me.vertices]
        adj = defaultdict(list)
        for e in me.edges:
            x, y = e.vertices
            adj[x].append(y); adj[y].append(x)
        bpy.data.objects.remove(tmp, do_unlink=True)
        empty = [i for i, (_, w) in enumerate(data) if not w]
        print(f"bone heat {tag}: {len(data)} verts, {len(empty)} not reached")
        if len(empty) > .3 * len(data):
            print(f"  bone heat failed on {tag}; distance weights for it. Inspect the shoulders and hips closely.")
            for _, w in data:
                w.clear()
        else:
            for _ in range(60):
                left = []
                for i in empty:
                    src = [data[j][1] for j in adj[i] if data[j][1]]
                    if not src:
                        left.append(i); continue
                    for w in src:
                        for k, x in w.items():
                            data[i][1][k] = data[i][1].get(k, 0) + x / len(src)
                if len(left) == len(empty):
                    break
                empty = left
        # whatever is still empty (loose pieces, or everything): distance to bones
        for co, w in data:
            if w:
                continue
            p, d = inv @ co, []
            for n, h, t in segs:
                if (n.endswith(".L") and p.x < -.01 * b.k) or (n.endswith(".R") and p.x > .01 * b.k):
                    continue
                a = t - h
                u = max(0, min(1, (p - h).dot(a) / a.length_squared))
                d.append(((p - (h + a * u)).length + 1e-5, n))
            d.sort()
            tot = sum(1 / x ** 4 for x, _ in d[:3])
            for x, n in d[:3]:
                w[n] = 1 / x ** 4 / tot
        return data, len(empty) > .3 * len(data)

    bm = bmesh.new()
    for o in parts.values():
        bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4 * b.height)
    me = bpy.data.meshes.new("Q3_TMP_skin"); bm.to_mesh(me); bm.free()
    data, failed = solve(me, "welded")
    bpy.data.meshes.remove(me)
    if failed:
        print("  solving each part on its own")
        data = []
        for o in parts.values():
            bm = bmesh.new(); bm.from_mesh(o.data)
            me = bpy.data.meshes.new("Q3_TMP_skin"); bm.to_mesh(me); bm.free()
            d, _ = solve(me, o.name)
            data += d
            bpy.data.meshes.remove(me)
    return data


def boundary(me):
    cnt = defaultdict(int)
    for p in me.polygons:
        for k in p.edge_keys:
            cnt[k] += 1
    return {i for k, c in cnt.items() if c == 1 for i in k}


def seam(a, b, tol):
    """vertices of mesh a that coincide with vertices of mesh b"""
    kd = KDTree(len(b.vertices))
    for v in b.vertices:
        kd.insert(v.co, v.index)
    kd.balance()
    return {v.index for v in a.vertices if kd.find(v.co)[2] < tol}


def skin(rig, parts, b):
    data = heat(rig, parts, b)
    kd = KDTree(len(data))
    for i, (co, _) in enumerate(data):
        kd.insert(co, i)
    kd.balance()
    tol, inv = 1e-4 * b.height, b.matrix.inverted()
    rigid, soft = {p: {} for p in parts}, {p: [] for p in parts}
    for p, other, bone, z in (("lower", "upper", "spine_01", b.C["waist"].z), ("upper", "lower", "spine_01", b.C["waist"].z),
                              ("upper", "head", "head", b.C["head"].z)):
        s = seam(parts[p].data, parts[other].data, tol)
        how = "shared"
        if len(s) < 3:                  # parts modelled separately: use the open edge near the joint
            how = "open edge"
            s = {i for i in boundary(parts[p].data) if abs((inv @ parts[p].data.vertices[i].co).z - z) < .05 * b.height
                 and abs((inv @ parts[p].data.vertices[i].co).x) < .2 * b.height}
        print(f"seam {p}/{other}: {len(s)} verts ({how}) -> {bone}")
        rigid[p].update({i: bone for i in s})
        if s:
            t = KDTree(len(s))
            for i in s:
                t.insert(parts[p].data.vertices[i].co, i)
            t.balance()
            soft[p].append((t, bone, (.07 if bone == "spine_01" else .035) * b.k))
    for p, ob in parts.items():
        groups = {}
        for v in ob.data.vertices:
            if p == "head":
                w = {"head": 1.0}
            elif v.index in rigid[p]:
                w = {rigid[p][v.index]: 1.0}
            else:
                w = defaultdict(float)
                for k, x in data[kd.find(v.co)[1]][1].items():
                    w[k if allowed(p, k) else ("spine_01" if p == "upper" else "pelvis")] += x
                for t, bone, band in soft[p]:           # ease into the rigid seam ring, or clothing steps out beside it
                    d = t.find(v.co)[2] / band
                    if d < 1:
                        d = d * d * (3 - 2 * d)
                        w = defaultdict(float, {k: x * d for k, x in w.items()})
                        w[bone] += 1 - d
                top = sorted(w.items(), key=lambda t: -t[1])[:4]
                tot = sum(x for _, x in top) or 1
                w = {k: x / tot for k, x in top}
            for k, x in w.items():
                if x >= .004:
                    if k not in groups:
                        groups[k] = ob.vertex_groups.new(name=k)
                    groups[k].add([v.index], x, 'REPLACE')
        ob.parent = rig
        ob.matrix_parent_inverse = rig.matrix_world.inverted()
        ob.modifiers.new("Armature", 'ARMATURE').object = rig


# ------------------------------------------------------------------ tags
QAX = Matrix(((0, 1, 0), (-1, 0, 0), (0, 0, 1)))        # columns fwd, left, up in armature space


def add_tag(rig, col, name, bone, loc, rot):
    old = bpy.data.objects.get(name)
    if old:
        if col not in old.users_collection:
            raise RuntimeError(f"'{name}' already exists and belongs to something else. Use one .blend per character.")
        bpy.data.objects.remove(old, do_unlink=True)
    o = bpy.data.objects.new(name, None)
    col.objects.link(o)
    o.empty_display_type, o.empty_display_size = 'ARROWS', .06 * rig["q3_height"]
    o.parent, o.parent_type, o.parent_bone = rig, 'BONE', bone
    e = rig.data.bones[bone]
    o.matrix_basis = (e.matrix_local @ Matrix.Translation((0, e.length, 0))).inverted() @ (Matrix.Translation(loc) @ rot.to_4x4())
    return o


def build_rig(spec):
    """the whole rigging stage; returns (body, rig, parts)"""
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    body, parts = prepare(spec)
    col = collection("Q3_" + spec["name"])
    rig = make_armature(body, col)
    rig["q3_height"], rig["q3_char"] = body.height, spec["name"]
    skin(rig, parts, body)
    add_constraints(rig)
    q3controls.add_switches(rig)
    q3controls.dress(rig, body, parts)
    add_tag(rig, col, "tag_torso", "spine_01", body.C["waist"], QAX)
    add_tag(rig, col, "tag_head", "head", body.C["head"], QAX)
    h = body.hand["R"]                                   # gun: forward = fingers, left = palm normal, up = thumb
    add_tag(rig, col, "tag_weapon", "hand.R", body.grip("R"), h)
    bpy.context.view_layer.update()
    print(f"height {body.height:.3f}, Quake scale {body.units:.3f}; proportions vs. reference: legs {body.kl / body.k:.2f} "
          f"arms {body.ka / body.k:.2f} torso {body.kt / body.k:.2f} shoulders {body.ks / body.k:.2f}")
    return body, rig, parts


def setup_export(spec, body, rig, parts, sex="m"):
    """fill in the Quake 3 Player Export add-on's panel"""
    sc = bpy.context.scene
    if not hasattr(sc, "q3_player"):
        raise RuntimeError("Enable the 'Quake 3 Player Export' extension first (assets/q3_player_export-*.zip)")
    cfg = sc.q3_player
    for o in sc.objects:
        o.q3_part = 'NONE'
    for p, o in parts.items():
        o.q3_part = p.upper()
    cfg.armature, cfg.forward = rig, spec["forward"]
    cfg.anims.clear()
    bpy.ops.q3_player.detect()
    acts = {a["q3_name"]: a for a in bpy.data.actions if a.get("q3_char") == spec["name"]}
    for s in cfg.anims:
        a = acts.get(s.name)
        if a:
            s.action, s.fps, s.loop = a, a["q3_fps"], bool(a["q3_loop"])
    cfg.model_name, cfg.scale, cfg.floor, cfg.sex = spec["name"], body.units, spec["floor"], sex
    return cfg
