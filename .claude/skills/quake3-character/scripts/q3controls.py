"""The animator's side of the rig: IK/FK limbs, foot roll, hips, "follows" switches and the shapes one clicks on.

The deforming bones keep their names; everything here only steers them. Bones starting with MCH_ are mechanism (hidden),
VIS_ are drawn but cannot be selected. The switches are custom properties of the bone "settings":
  arm_fk.L/.R leg_fk.L/.R          0 = IK, 1 = FK
  hand_space.* foot_space.* knee_space.*   index into SPACES
The add-on's "Character Rig" panel (rig_ui.py) relies on these names.
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import convex_hull_2d

V = Vector
UP = V((0, 0, 1))
LIMBS = {"arm": ("upperarm", "lowerarm", "hand"), "leg": ("thigh", "calf", "foot")}
FK = [f"{b}_fk.{x}" for bones in LIMBS.values() for b in bones for x in "LR"]
# control -> what it can follow: (label, bone). The first is the normal parent; clips are baked with it.
SPACES = {
    "hand_ik.L": ("hand_space.L", [("Torso", "spine_01"), ("Floor", "root"), ("Gun", "hand.R")]),
    "hand_ik.R": ("hand_space.R", [("Torso", "spine_01"), ("Floor", "root")]),
    "foot_ik.L": ("foot_space.L", [("Floor", "root"), ("Body", "torso")]),
    "foot_ik.R": ("foot_space.R", [("Floor", "root"), ("Body", "torso")]),
    "knee_pole.L": ("knee_space.L", [("Floor", "root"), ("Foot", "foot_ik.L")]),
    "knee_pole.R": ("knee_space.R", [("Floor", "root"), ("Foot", "foot_ik.R")]),
}
ROLL_BREAK = math.radians(50)       # the foot rolls over the ball up to here, then over the toe tip
PASSIVE = ["root", "hips", "foot_roll.L", "foot_roll.R", *FK]       # controls the baked clips leave at rest


# ------------------------------------------------------------------ bones
def extend(b, B):
    """add the control bones to q3char.bone_table's {name: (head, tail, parent, deform)}; returns {name: roll axis}"""
    C, k, up = b.C, b.k, {}

    def reparent(n, p):
        h, t, _, d = B[n]
        B[n] = (h, t, p, d)

    def twin(n, of, parent):
        B[n] = (B[of][0], B[of][1], parent, False)
    twin("torso", "pelvis", "root")
    B["hips"] = (C["waist"], C["waist"].lerp(C["pelvis"], .98), "torso", False)
    reparent("pelvis", "hips"); reparent("spine_01", "torso")
    for x in "LR":
        q = b.S[x]
        for limb, bones in LIMBS.items():
            parent = f"clavicle.{x}" if limb == "arm" else "pelvis"
            for n in bones:
                twin(f"{n}_fk.{x}", f"{n}.{x}", parent)
                parent = f"{n}_fk.{x}"
        # reverse foot: foot_ik > heel > toe tip > ball > ankle; all share one frame: Y = where the foot points, Z = up
        f = q["toe"] - q["heel"]
        f = V((f.x, f.y, 0)).normalized() * .06 * k
        parent = f"foot_ik.{x}"
        for n, at in (("heel", "heel"), ("toetip", "toe"), ("ball", "ball")):
            p = q[at] if n == "ball" else V((q[at].x, q[at].y, 0))
            B[f"MCH_{n}.{x}"] = (p, p + f, parent, False)
            parent = f"MCH_{n}.{x}"
        twin(f"MCH_ankle.{x}", f"foot.{x}", parent)
        B[f"MCH_toe.{x}"] = (q["ball"], q["ball"] + f, f"foot.{x}", False)      # keeps the toes flat while the ball rolls
        reparent(f"toe.{x}", f"MCH_toe.{x}")
        h = V((q["heel"].x, q["heel"].y, .02 * k)) - f * .6
        B[f"foot_roll.{x}"] = (h, h + f, f"foot_ik.{x}", False)
        for n in ("MCH_heel", "MCH_toetip", "MCH_ball", "MCH_toe", "foot_roll"):
            up[f"{n}.{x}"] = UP
        for n, j in (("knee", "knee"), ("elbow", "elbow")):                     # line from the joint to its pole
            B[f"VIS_{n}.{x}"] = (q[j], B[f"{n}_pole.{x}"][0], f"{'calf' if n == 'knee' else 'lowerarm'}.{x}", False)
    for ctl, (_prop, spaces) in SPACES.items():
        twin(f"MCH_space_{ctl}", ctl, spaces[0][1])
        for label, bone in spaces[1:]:
            twin(f"MCH_{label.lower()}_{ctl}", ctl, bone)
        reparent(ctl, f"MCH_space_{ctl}")
    g = b.grip("R")
    B["VIS_gun"] = (g, g + b.hand["R"].col[0] * .1 * k, "hand.R", False)
    top = V((0, C["head"].y, C["head_top"].z + .10 * k))
    B["settings"] = (top, top + V((0, 0, .06 * k)), "root", False)
    return up


def solver_parent(bones, name):
    """the bone a control hangs on while every switch is at rest"""
    p = bones[name].parent
    while p and p.name.startswith("MCH_"):
        p = p.parent
    return p.name if p else None


# ------------------------------------------------------------------ switches
def drive(ob, owner, path, expression, index=-1, **variables):
    """variables: name=settings property, or name=(bone, 'ROT_X')"""
    fc = owner.driver_add(path, index) if index >= 0 else owner.driver_add(path)
    d = fc.driver
    d.type = 'SCRIPTED'
    for n, src in variables.items():
        v = d.variables.new(); v.name = n
        if isinstance(src, tuple):
            v.type = 'TRANSFORMS'
            t = v.targets[0]
            t.id, t.bone_target, t.transform_type, t.transform_space, t.rotation_mode = ob, src[0], src[1], 'LOCAL_SPACE', 'XYZ'
        else:
            t = v.targets[0]
            t.id, t.data_path = ob, f'pose.bones["settings"]["{src}"]'
    d.expression = expression
    if not d.is_simple_expression:      # anything else is blocked until the user allows scripts in the .blend
        raise RuntimeError(f"driver '{expression}' would need Python")


def add_switches(ob):
    """after q3char.add_constraints: everything that makes the switches and the foot roll work"""
    pb = ob.pose.bones
    st = pb["settings"]
    for limb in LIMBS:
        for x in "LR":
            st[f"{limb}_fk.{x}"] = 0.0
            st.id_properties_ui(f"{limb}_fk.{x}").update(min=0.0, max=1.0, default=0.0, description="0 = IK, 1 = FK")
    for prop, spaces in SPACES.values():
        st[prop] = 0
        st.id_properties_ui(prop).update(min=0, max=len(spaces) - 1, default=0, description="Moves along with: " + ", ".join(
            f"{i} = {label}" for i, (label, _) in enumerate(spaces)))
    for x in "LR":
        for limb, (a, m, e) in LIMBS.items():
            fk = f"{limb}_fk.{x}"
            ik = next(c for c in pb[f"{m}.{x}"].constraints if c.type == 'IK')
            drive(ob, ik, "influence", "1 - fk", fk=fk)
            for n in (a, m, e):
                c = pb[f"{n}.{x}"].constraints.new('COPY_ROTATION')
                c.name = "FK"
                c.target, c.subtarget = ob, f"{n}_fk.{x}"
                drive(ob, c, "influence", "fk", fk=fk)
        r = (f"foot_roll.{x}", 'ROT_X')
        brk = f"{ROLL_BREAK:.4f}"
        for n in ("heel", "toetip", "ball", "toe"):
            pb[f"MCH_{n}.{x}"].rotation_mode = 'XYZ'
        drive(ob, pb[f"MCH_heel.{x}"], "rotation_euler", "max(r, 0)", 0, r=r)
        drive(ob, pb[f"MCH_ball.{x}"], "rotation_euler", f"max(min(r, 0), -{brk})", 0, r=r)
        drive(ob, pb[f"MCH_toe.{x}"], "rotation_euler", f"-max(min(r, 0), -{brk}) * (1 - fk)", 0, r=r, fk=f"leg_fk.{x}")
        drive(ob, pb[f"MCH_toetip.{x}"], "rotation_euler", f"min(r + {brk}, 0)", 0, r=r)
        drive(ob, pb[f"MCH_toetip.{x}"], "rotation_euler", "z", 2, z=(f"foot_roll.{x}", 'ROT_Z'))
        for j in ("knee", "elbow"):
            c = pb[f"VIS_{j}.{x}"].constraints.new('STRETCH_TO')
            c.target, c.subtarget, c.volume = ob, f"{j}_pole.{x}", 'NO_VOLUME'
            c.rest_length = ob.data.bones[f"VIS_{j}.{x}"].length
    for ctl, (prop, spaces) in SPACES.items():
        for i, (label, _) in enumerate(spaces[1:], 1):
            c = pb[f"MCH_space_{ctl}"].constraints.new('COPY_TRANSFORMS')
            c.name = label
            c.target, c.subtarget = ob, f"MCH_{label.lower()}_{ctl}"
            drive(ob, c, "influence", f"s == {i}", s=prop)
    ob["q3_controls"] = 1


def rest_keys(bag, first=0):
    """key what a baked clip does not animate, or a pose from the clip edited before would leak into it"""
    def key(path, i, v, group):
        fc = bag.fcurves.new(path, index=i, group_name=group)
        fc.keyframe_points.add(1)
        fc.keyframe_points[0].co = (first, v)
        return fc.keyframe_points[0]
    for n in PASSIVE:
        roll = n.startswith("foot_roll")
        for i, v in enumerate((0, 0, 0) if roll else (1, 0, 0, 0)):
            key(f'pose.bones["{n}"].rotation_{"euler" if roll else "quaternion"}', i, v, n)
        if n in ("root", "hips"):
            for i in range(3):
                key(f'pose.bones["{n}"].location', i, 0, n)
    for prop in [f"{limb}_fk.{x}" for limb in LIMBS for x in "LR"] + [p for p, _ in SPACES.values()]:
        key(f'pose.bones["settings"]["{prop}"]', 0, 0, "settings").interpolation = 'CONSTANT'


# ------------------------------------------------------------------ shapes
def circle(n=32):
    return [(math.cos(i * math.tau / n), math.sin(i * math.tau / n)) for i in range(n)]


class Shape:
    """wire figure in armature space"""

    def __init__(s):
        s.v, s.e = [], []

    def line(s, pts, closed=False):
        o = len(s.v)
        s.v += [V(p) for p in pts]
        s.e += [(o + i, o + i + 1) for i in range(len(pts) - 1)] + ([(o + len(pts) - 1, o)] if closed else [])
        return s

    def ring(s, c, a, b, n=32):
        return s.line([c + a * p + b * q for p, q in circle(n)], True)

    def box(s, c, x, y, z):
        """half axes x, y, z"""
        for w in (-1, 1):
            s.line([c + x * w + y * i + z * j for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], True)
        for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            s.line([c - x + y * i + z * j, c + x + y * i + z * j])
        return s


class Skin:
    """vertices of the finished parts in armature space, by leading bone"""

    def __init__(s, parts, b):
        P, N = [], []
        inv = b.matrix.inverted()
        for o in parts.values():
            names = [g.name.split(".")[0] if g.name[-2:] in (".L", ".R") else g.name for g in o.vertex_groups]
            for v in o.data.vertices:
                if v.groups:
                    p = inv @ v.co
                    n = names[max(v.groups, key=lambda g: g.weight).group]
                    P.append(p); N.append(n)
        s.P, s.N, s.k = np.array(P), np.array(N), b.k

    def near(s, bones, side=0):
        m = np.isin(s.N, bones)
        if side:
            m &= s.P[:, 0] * side > 0
        return s.P[m]

    def around(s, bones, side, c, a, b, lo, hi, slab=.04):
        """(centre, half axis a, half axis b) of the flesh around c in the plane a, b. lo, hi limit the size (reference
        units), because hair, capes and pauldrons belong to some bone too"""
        p = s.near(bones, side)
        n = np.array(a.cross(b))
        out, mid = [], V(c)
        if len(p):
            d = p - np.array(c)
            d = d[abs(d @ n) < slab * s.k]
        for ax in (a, b):
            if len(p) and len(d) > 5:
                l, h = np.percentile(d @ np.array(ax), (6, 94))
                r = min(max((h - l) / 2 * 1.3, lo * s.k), hi * s.k)
                if (h - l) / 2 * 1.3 <= hi * s.k:
                    mid = mid + ax * float((l + h) / 2)
            else:
                r = (lo + hi) / 2 * s.k
            out.append(ax * float(r))
        return mid, *out


def shapes(b, parts, bones):
    """{bone: Shape}"""
    k, C, S, sk = b.k, b.C, {}, Skin(parts, b)
    X, Y = V((1, 0, 0)), V((0, 1, 0))
    r = .36 * k
    S["root"] = Shape().ring(V(), X * r, Y * r).line([V((-.05 * k, -r, 0)), V((0, -r - .09 * k, 0)), V((.05 * k, -r, 0))])
    # trunk
    trunk = ["pelvis", "spine_01", "spine_02", "chest", "clavicle", "thigh"]
    c, a, d = sk.around(trunk, 0, C["pelvis"], X, Y, .17, .25)
    corner = [V((x, y, 0)) for x, y in ((-1, -.6), (-.6, -1), (.6, -1), (1, -.6), (1, .6), (.6, 1), (-.6, 1), (-1, .6))]
    S["torso"] = Shape().line([c + a * 1.25 * p.x + d * 1.35 * p.y for p in corner], True)
    for sg in (-1, 1):                      # little arrows: this one also moves
        e = c + a * 1.25 * sg
        S["torso"].line([e + V((0, -.03 * k, 0)), e + V((sg * .045 * k, 0, 0)), e + V((0, .03 * k, 0))])
    low = C["pelvis"] - UP * .05 * k
    c, a, d = sk.around(trunk, 0, low, X, Y, .15, .23)
    S["hips"] = Shape().line([c + a * p + d * q - UP * .035 * k * math.cos(2 * math.atan2(q, p)) for p, q in circle(40)], True)
    for n, at, lo, hi in (("spine_01", bones["spine_01"].head_local, .13, .19), ("spine_02", bones["spine_02"].head_local, .13, .20),
                          ("chest", C["chest"].lerp(C["neck"], .15), .15, .22), ("neck", C["neck"].lerp(C["head"], .5), .06, .09)):
        c, a, d = sk.around(trunk + ["neck"], 0, at, X, Y, lo, hi)
        S[n] = Shape().ring(c, a, d)
    c, a, d = sk.around(["head"], 0, C["head"].lerp(C["head_top"], .62), X, Y, .10, .15)
    S["head"] = Shape().ring(c, a, d)
    S["settings"] = Shape()
    t, w = b.C["head_top"].z + .13 * k, .030 * k
    c = V((0, C["head"].y, t))
    S["settings"].line([c + (X * p + UP * q) * w * (1.35 if i % 6 in (1, 2, 3) else 1) for i, (p, q) in enumerate(circle(48))], True)
    S["settings"].ring(c, X * w * .45, UP * w * .45, 16)
    for x, sg in (("L", 1), ("R", -1)):
        q, M = b.S[x], lambda n: bones[f"{n}.{x}"].matrix_local.to_3x3()

        def limb_ring(name, at, t, lo, hi, flesh):
            m, bone = M(at), bones[f"{at}.{x}"]
            c, a, d = sk.around(flesh, sg, bone.head_local.lerp(bone.tail_local, t), m.col[0], m.col[2], lo, hi, .03)
            S[f"{name}.{x}"] = Shape().ring(c, a, d, 24)
        limb_ring("upperarm_fk", "upperarm", .45, .045, .085, ["upperarm"])
        limb_ring("lowerarm_fk", "lowerarm", .45, .040, .075, ["lowerarm", "forearm_twist"])
        limb_ring("hand_fk", "hand", .15, .040, .070, ["hand", "forearm_twist"])
        limb_ring("thigh_fk", "thigh", .45, .07, .12, ["thigh"])
        limb_ring("calf_fk", "calf", .45, .05, .10, ["calf"])
        limb_ring("foot_fk", "foot", .25, .05, .09, ["foot", "calf"])
        limb_ring("fingers", "fingers", .35, .030, .055, ["fingers"])
        limb_ring("thumb", "thumb", .55, .016, .028, ["thumb"])
        # collar bone: an arc over the shoulder
        h, t = bones[f"clavicle.{x}"].head_local, bones[f"clavicle.{x}"].tail_local
        lift = UP * .075 * k
        arc = [h.lerp(t, .25 + .75 * i / 12) + lift * (1 + .35 * math.sin(math.pi * i / 12)) for i in range(13)]
        wide = Y * .022 * k
        S[f"clavicle.{x}"] = Shape().line([p - wide for p in arc] + [p + wide for p in reversed(arc)], True)
        # hand: a box around it, in the hand's own axes
        ax, p = b.hand[x], sk.near(["hand", "fingers", "thumb"], sg)
        lo, hi = V((-.02, -.03, -.045)) * k, V((.17, .03, .055)) * k
        if len(p) > 5:
            d = (p - np.array(q["wrist"])) @ np.array(ax)
            l2, h2 = np.percentile(d, 3, 0), np.percentile(d, 97, 0)
            lo = V([max(min(float(v), -.01 * k), 1.6 * w) for v, w in zip(l2, lo)])
            hi = V([min(max(float(v), .01 * k), 1.6 * w) for v, w in zip(h2, hi)])
        c, hf = (lo + hi) / 2, (hi - lo) / 2 * 1.12
        S[f"hand_ik.{x}"] = Shape().box(q["wrist"] + ax @ c, *(ax.col[i] * hf[i] for i in range(3)))
        # foot: outline of the sole on the floor
        f = bones[f"MCH_heel.{x}"].matrix_local.to_3x3()
        fwd, side = V(f.col[1]), V(f.col[0])
        p = sk.near(["foot", "toe"], sg)
        p = p[p[:, 2] < .10 * k] if len(p) else p
        mid = q["heel"].lerp(q["toe"], .5); mid.z = 0
        if len(p) > 5:
            pts = [V((v[0], v[1])) for v in p]
            hull = [V((pts[i].x, pts[i].y, 0)) for i in convex_hull_2d(pts)]
            mid = sum(hull, V()) / len(hull)
            out = [v + (v - mid).normalized() * .025 * k for v in hull]
        else:
            ln = (q["toe"] - q["heel"]).length * .6
            out = [mid + fwd * ln * a + side * .05 * k * c for a, c in circle(16)]
        S[f"foot_ik.{x}"] = Shape().line(out, True)
        # foot roll: a curved double arrow behind the heel
        h = bones[f"foot_roll.{x}"].head_local
        rr = .055 * k
        pt = lambda a, e=1.0: h - fwd * rr * e * math.cos(a) + UP * rr * e * math.sin(a)
        s = Shape().line([pt(math.radians(a)) for a in range(-10, 76, 5)])
        for a, back in ((-10, 16), (75, -16)):
            s.line([pt(math.radians(a + back), 1.22), pt(math.radians(a)), pt(math.radians(a + back), .78)])
        S[f"foot_roll.{x}"] = s
        t = q["toe"]
        S[f"toe.{x}"] = Shape().line([V((t.x, t.y, .035 * k)) + side * .05 * k * math.cos(a) + fwd * .045 * k * math.sin(a)
                                      for a in (math.pi * i / 12 for i in range(13))], True)
        for n in ("knee", "elbow"):
            h, w = bones[f"{n}_pole.{x}"].head_local, .026 * k
            s = Shape()
            for u, v in ((X, Y), (Y, UP), (UP, X)):
                s.line([h + u * w, h + v * w, h - u * w, h - v * w], True)
            S[f"{n}_pole.{x}"] = s
    for n in bones.keys():
        if n.startswith("cloth"):
            h, t = bones[n].head_local, bones[n].tail_local
            m, w = h.lerp(t, .6), .07 * k
            S[n] = Shape().line([m - X * w, m + X * w, t.lerp(m, .3) + X * w * .8, t.lerp(m, .3) - X * w * .8], True)
    # a typical weapon at its real size in the game, to aim the hands by
    g, ax, u = b.grip("R"), b.hand["R"], 1 / b.units
    F, L, U = (V(ax.col[i]) * u for i in range(3))
    s = Shape().box(g + F * 1.5 + U * 1.6, F * 5.5, L * .8, U * 1.1).box(g + F * 10 + U * 1.8, F * 3, L * .35, U * .35)
    S["VIS_gun"] = s.line([g - F * .8 + U * .5, g - F * 1.6 - U * 2.5, g + F * .2 - U * 2.5, g + F * .8 + U * .5])
    return S


# normal, selected, active
COLOURS = {
    "main": ((.95, .75, .10), (1, .90, .45), (1, 1, .75)), "body": ((.35, .80, .30), (.6, 1, .5), (.8, 1, .75)),
    "L": ((.10, .45, 1.0), (.45, .75, 1), (.75, .92, 1)), "R": ((.95, .15, .15), (1, .5, .45), (1, .8, .75)),
    "L_fk": ((.10, .80, .85), (.5, 1, 1), (.8, 1, 1)), "R_fk": ((1.0, .45, .10), (1, .7, .4), (1, .88, .7)),
    "vis": ((.85, .85, .85), (.9, .9, .9), (1, 1, 1)),
}


def colour_of(n):
    if n.startswith("VIS_"):
        return "vis"
    if n in ("root", "torso", "settings"):
        return "main"
    if n[-2:] in (".L", ".R"):
        return n[-1] + ("_fk" if "_fk." in n else "")
    return "body"


def layers(n):
    """the bone collections of a bone"""
    x, stem = n[-1], n.split(".")[0]
    side = n[-2:] in (".L", ".R")
    if n.startswith("MCH_"):
        return ["Mechanism"]
    if n in ("root", "torso", "hips", "settings"):
        return ["Body"]
    if n in ("spine_01", "spine_02", "chest", "neck", "head"):
        return ["Spine", "Deform"]
    if n == "VIS_gun":
        return ["Gun outline"]
    if n.startswith("cloth"):
        return ["Cloth", "Deform"]
    if stem in ("clavicle", "fingers", "thumb"):
        return ["Shoulders and fingers", "Deform"]
    if side and (stem in ("hand_ik", "elbow_pole", "VIS_elbow")):
        return [f"Arm IK.{x}"]
    if side and (stem in ("foot_ik", "knee_pole", "foot_roll", "VIS_knee")):
        return [f"Leg IK.{x}"]
    if stem == "toe":
        return [f"Leg IK.{x}", f"Leg FK.{x}", "Deform"]
    if stem.endswith("_fk"):
        return [f"{'Arm' if stem[:-3] in LIMBS['arm'] else 'Leg'} FK.{x}"]
    return ["Deform"]


ORDER = ["Body", "Spine", "Shoulders and fingers", "Arm IK.L", "Arm IK.R", "Leg IK.L", "Leg IK.R", "Arm FK.L", "Arm FK.R", "Leg FK.L",
         "Leg FK.R", "Cloth", "Gun outline", "Deform", "Mechanism"]
HIDDEN = {"Arm FK.L", "Arm FK.R", "Leg FK.L", "Leg FK.R", "Deform", "Mechanism"}


def dress(ob, b, parts):
    """shapes, colours, bone collections and locks"""
    arm, bones = ob.data, ob.data.bones
    figures = shapes(b, parts, bones)
    for o in [o for o in bpy.data.objects if o.name.startswith(f"WGT_{b.name}_") and not o.users_collection]:
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True); bpy.data.meshes.remove(me)
    used = {n: layers(n) for n in bones.keys()}
    have = {l for v in used.values() for l in v}
    cols = {n: arm.collections.new(n) for n in ORDER if n in have}
    for n, v in used.items():
        for l in v:
            cols[l].assign(bones[n])
    for n, c in cols.items():
        c.is_visible = n not in HIDDEN
    for pb in ob.pose.bones:
        n, stem = pb.name, pb.name.split(".")[0]
        roll, moves = stem == "foot_roll", n in ("root", "torso", "hips") or stem.endswith(("_ik", "_pole"))
        pb.rotation_mode = 'XYZ' if roll or n.startswith("MCH_") and pb.rotation_mode == 'XYZ' else 'QUATERNION'
        pb.lock_scale = (True,) * 3
        pb.lock_location = (not moves,) * 3
        if stem.endswith("_pole") or n == "settings":
            pb.lock_rotation, pb.lock_rotation_w = (True,) * 3, True
        elif roll:
            pb.lock_rotation = (False, True, False)
        f = figures.get(n)
        line = n.startswith("VIS_") and n != "VIS_gun"
        if line:
            f = Shape().line([(0, 0, 0), (0, 1, 0)])
        if f is None:
            continue
        me = bpy.data.meshes.new(f"WGT_{b.name}_{n}")
        inv = Matrix() if line else bones[n].matrix_local.inverted()
        me.from_pydata([inv @ v for v in f.v], f.e, [])
        w = bpy.data.objects.new(me.name, me)       # in no scene: the outliner stays clean and nothing exports it
        pb.custom_shape, pb.use_custom_shape_bone_size = w, line
        if hasattr(pb, "custom_shape_wire_width"):
            pb.custom_shape_wire_width = 1.0 if n.startswith("VIS_") else 2.0
        c = COLOURS[colour_of(n)]
        pb.color.palette = 'CUSTOM'
        pb.color.custom.normal, pb.color.custom.select, pb.color.custom.active = c
        if n.startswith("VIS_"):
            bones[n].hide_select = True
    ob.show_in_front = True
