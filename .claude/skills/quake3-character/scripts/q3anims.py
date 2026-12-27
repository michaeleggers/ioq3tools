"""The 25 Quake 3 Arena player animations for any biped rigged with q3char.py.

Poses are authored for a reference body 2.0 units tall and rescaled per limb by Solver, so numbers below are
"reference units": F forward, L left, U up from the floor; angles in degrees: yaw + = turn left,
pitch + = lean forward, roll + = lean left. Every clip becomes one editable Action, starting at frame 0, in place.
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import q3controls

V = Vector
TAU = math.tau
sin, cos, pi, rad = math.sin, math.cos, math.pi, math.radians


def D3(f, l, u):               # character directions -> armature space (faces -Y, left +X)
    return V((l, -f, u))


def R(yaw=0, pitch=0, roll=0):
    return (Matrix.Rotation(rad(yaw), 3, 'Z') @ Matrix.Rotation(rad(pitch), 3, 'X') @ Matrix.Rotation(rad(roll), 3, 'Y'))


# =================================================================== base pose
BASE = dict(
    pF=0, pL=0, pU=0, pyaw=0, ppitch=0, proll=0,
    wyaw=0, wpitch=0, wroll=0, syaw=0, spitch=0, sroll=0, cyaw=0, cpitch=0, croll=0,
    nyaw=0, npitch=0, nroll=0, hyaw=0, hpitch=0, hroll=0,
    lF=0, lL=.13, lU=0, lyaw=6, lpitch=0, lroll=0, ltoe=0, lknee=8,
    rF=0, rL=-.13, rU=0, ryaw=-6, rpitch=0, rroll=0, rtoe=0, rknee=-8,
    # right hand = the gun, in tag_torso space (origin at the waist)
    gF=.20, gL=-.19, gU=.135, gyaw=0, gpitch=0, groll=0,
    # left hand: sup=1 locks it to the gun's fore-grip, 0 = free (tag_torso space)
    sup=1, supF=.19, supU=-.015, hF=.25, hL=.25, hU=.2, hy=0, hp=0, hr=0,
    # world=1: gF.. / hF.. are floor-space coordinates instead (used by the deaths)
    world=0,
    rel=.45, lel=.45, relb=.5, lelb=.1,      # elbow pole: outward / backward amounts
    rcurl=70, lcurl=45, rthumb=25, lthumb=10,
    settle=0,
)
# shooting stance above the waist: left shoulder leading, head and gun straight ahead
STAND = dict(syaw=-12, cyaw=-20, nyaw=12, hyaw=20, spitch=3, cpitch=5, npitch=-2, hpitch=-6)
# guard stance for the gauntlet: fist cocked at the hip, left hand up
STAND2 = dict(syaw=-10, cyaw=-14, nyaw=10, hyaw=14, spitch=6, cpitch=8, npitch=-4, hpitch=-10,
              gF=.10, gL=-.27, gU=.13, gyaw=8, gpitch=-6, rel=.7, relb=.9,
              sup=0, hF=.33, hL=.13, hU=.33, hy=-25, hp=-55, hr=10, lel=.7, lelb=.0, lcurl=80)
IDLE = dict(pU=-.105, pyaw=-18, wyaw=18, lF=.19, lL=.17, lyaw=4, rF=-.18, rL=-.20, ryaw=-32, lknee=10, rknee=-18)
IDLECR = dict(pU=-.42, pF=-.05, pyaw=-14, wyaw=14, ppitch=16, wpitch=-6, lF=.20, lL=.17, lyaw=6, rF=-.26, rL=-.16,
              ryaw=-22, rpitch=38, rtoe=-38, lknee=16, rknee=-16)


def mk(*ds, **kw):
    d = dict(BASE)
    for x in ds:
        d.update(x)
    d.update(kw)
    return d


# =================================================================== interpolation (monotone cubic: no overshoot)
def pchip(xs, ys, x):
    n = len(xs)
    if n == 1 or x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (a + b) / (a / d[i - 1] + b / d[i])
    i = max(k for k in range(n - 1) if xs[k] <= x)
    t = (x - xs[i]) / h[i]
    return ((1 + 2 * t) * (1 - t) ** 2 * ys[i] + t * (1 - t) ** 2 * h[i] * m[i]
            + t * t * (3 - 2 * t) * ys[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])


def keyed(base, keys, n):
    """keys: [(frame, {changes})]; changes accumulate from key to key."""
    cur, tab = dict(base), []
    for f, ch in keys:
        cur = dict(cur); cur.update(ch)
        tab.append((f, cur))
    xs = [f for f, _ in tab]
    return [{k: pchip(xs, [d[k] for _, d in tab], i) for k in base} for i in range(n)]


# =================================================================== gait
def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def leg_cycle(p, A, s, lift, off, strike, kick, lead=0.0):
    p %= 1
    if p < s:
        q = p / s
        F = A * (1 - 2 * q)
        pitch = strike * (1 - q) ** 4 + off * smooth((q - .45) / .55)
        return F + lead, 0.0, pitch, -max(0, pitch) * .8
    q = (p - s) / (1 - s)
    F = -A + 2 * A * smooth(q * .98 + .01)
    U = lift * sin(pi * q ** .75) ** 1.2
    pitch = pchip([0, .3, .75, 1], [off, off + kick, 5, strike], q)
    return F + lead, U, pitch, -max(0, off * .8 * (1 - q * 3))


def gait(n, base, A, s, lift, off, strike, kick, width, bob, bobph, yaw, sway=.012, back=False, lead=0.0, arm=1.0,
         roll=2.5):
    out = []
    for i in range(n):
        ph = i / n
        d = mk(base)
        g = 1 - ph if back else ph
        for k, off_ph, sg in (("l", 0, 1), ("r", .5, -1)):
            F, U, pit, toe = leg_cycle(g + off_ph, A, s, lift, off, strike, kick, lead)
            d[k + "F"], d[k + "U"], d[k + "pitch"], d[k + "toe"], d[k + "L"] = F, U, pit, toe, sg * width
        c = cos(TAU * g)
        mid = s / 2
        d["pU"] += bob * cos(2 * TAU * (g - mid)) * bobph
        d["pL"] += sway * cos(TAU * (g - mid))
        d["pyaw"] -= yaw * c
        d["wyaw"] += yaw * c * .8
        d["proll"] += roll * cos(TAU * (g - mid))
        d["wroll"] -= roll * cos(TAU * (g - mid))
        # visible in the Blender preview only (the torso plays its own clip in game)
        d["gU"] += .008 * arm * cos(2 * TAU * (g - mid))
        out.append(d)
    return out


# =================================================================== clips
def clips(start):
    """start: the stand pose's hands in floor space (from Solver.floor_hands), so deaths begin where the fight stopped"""
    S, I = STAND, IDLE
    C = []

    def add(name, fps, loop, frames):
        C.append((name, fps, len(frames) if loop else 0, frames))

    b = mk(S, I)
    # ---- DEATH1: shot in the chest, staggers back, lands on her back
    d1 = keyed(mk(S, I, start), [
        (0, {}),
        (3, dict(sup=0, spitch=-12, cpitch=-24, npitch=14, hpitch=18, cyaw=0, syaw=0, nyaw=0, hyaw=0, pF=-.05, pU=-.10,
                 gF=.22, gL=-.42, gU=1.22, gpitch=-25, gyaw=-20, hF=.34, hL=.40, hU=1.30, hy=20, hp=-40, rcurl=40, lcurl=20)),
        (8, dict(pF=-.24, pU=-.17, ppitch=-12, pyaw=-5, wyaw=5, rF=-.50, rU=0, rpitch=12, spitch=-4, cpitch=-8, hpitch=10,
                 gF=.05, gL=-.60, gU=1.12, hF=.10, hL=.60, hU=1.24, lF=.10, lpitch=-12)),
        (13, dict(pF=-.46, pU=-.48, ppitch=-34, pyaw=0, wyaw=0, spitch=6, cpitch=10, hpitch=22, lF=.12, lpitch=-25,
                  gF=-.35, gL=-.66, gU=.85, hF=-.25, hL=.66, hU=.98, rF=-.42, rpitch=8)),
        (17, dict(pF=-.60, pU=-.86, ppitch=-56, wpitch=-6, spitch=8, cpitch=12, npitch=16, hpitch=24, lF=.16, lpitch=-32,
                  gF=-.80, gL=-.62, gU=.30, hF=-.70, hL=.64, hU=.55, rF=-.28, rpitch=0, settle=.7)),
        (21, dict(pF=-.66, ppitch=-88, wpitch=-2, spitch=0, cpitch=0, npitch=0, hpitch=-8, lF=.20, lU=.10, lpitch=-55,
                  gF=-1.18, gL=-.62, gU=.10, hF=-1.10, hL=.62, hU=.12, hp=0, settle=1, rF=-.16, rL=-.20)),
        (24, dict(spitch=3, cpitch=6, npitch=6, hpitch=8, lF=.22, lU=.04, gU=.13, hU=.16)),
        (30, dict(spitch=0, cpitch=0, npitch=0, hpitch=-4, hyaw=28, lF=.23, lU=0, lpitch=-62, lyaw=24, rF=-.20, rL=-.24,
                  rknee=-34, ryaw=-26, gU=.055, hU=.055, gF=-1.22, hF=-1.02, gyaw=-80, gpitch=0, groll=90, hy=70, hp=0, hr=-90,
                  rcurl=30, lcurl=25)),
    ], 31)
    add("BOTH_DEATH1", 20, 0, d1)
    add("BOTH_DEAD1", 20, 0, [d1[-1]])
    # ---- DEATH2: gut shot, drops to her knees, topples onto her face
    d2 = keyed(mk(S, I, start), [
        (0, {}),
        (3, dict(sup=0, spitch=18, cpitch=22, npitch=6, hpitch=8, cyaw=-6, syaw=-4, nyaw=4, hyaw=6, pF=-.06, pU=-.14, ppitch=12,
                 gF=.20, gL=-.12, gU=1.06, gyaw=45, gpitch=10, hF=.20, hL=.14, hU=1.02, hy=-55, hp=10, lel=.8, rel=.8)),
        (8, dict(pU=-.34, pF=.02, ppitch=14, lF=.06, lpitch=30, ltoe=-30, rF=-.28, rpitch=45, rtoe=-40, pyaw=-4, wyaw=4,
                 gU=.86, gF=.26, hU=.84, hF=.26, ryaw=-10)),
        (12, dict(pU=-.545, pF=.04, ppitch=4, lF=-.34, lpitch=62, ltoe=-50, rF=-.38, rpitch=62, rtoe=-50, spitch=14, cpitch=16,
                  hpitch=14, gU=.66, gF=.22, hU=.66, hF=.22, lL=.14, rL=-.14, pyaw=0, wyaw=0, lyaw=0, ryaw=0)),
        (16, dict(ppitch=-3, spitch=0, cpitch=-4, npitch=-8, hpitch=-14, gU=.60, gL=-.26, hL=.28, hU=.60, gF=.12, hF=.12,
                  gyaw=10, gpitch=40, hy=-10, hp=40, rcurl=35, lcurl=25)),
        (20, dict(ppitch=38, pF=.24, pU=-.64, spitch=6, cpitch=4, npitch=0, hpitch=0, gF=.80, gL=-.36, gU=.42, hF=.74, hL=.38, hU=.36,
                  gpitch=10, hp=10)),
        (24, dict(ppitch=86, pF=.46, pU=-.86, wpitch=0, spitch=0, cpitch=-3, npitch=-6, hpitch=-14, hyaw=25, lF=-.66, rF=-.70, lpitch=84, rpitch=84,
                  ltoe=0, rtoe=0, gF=1.22, gL=-.46, gU=.07, hF=1.02, hL=.50, hU=.07, gpitch=0, hp=0, settle=1)),
        (26, dict(cpitch=-6, hpitch=-18)),
        (30, dict(ppitch=89, cpitch=0, npitch=-4, hpitch=-6, hyaw=52, nyaw=14, lF=-.74, rF=-.72, rL=-.22, lL=.15, lpitch=100, rpitch=100, lyaw=12,
                  ryaw=-16, gF=1.30, gL=-.42, gU=.05, hF=.92, hL=.52, hU=.05, groll=-90, hr=90, gyaw=25, hy=10)),
    ], 31)
    add("BOTH_DEATH2", 20, 0, d2)
    add("BOTH_DEAD2", 20, 0, [d2[-1]])
    # ---- DEATH3: hit in the shoulder, spins round and collapses on her side
    d3 = keyed(mk(S, I, start), [
        (0, {}),
        (3, dict(sup=0, cyaw=30, syaw=16, nyaw=-10, hyaw=-14, cpitch=-8, croll=-8, pyaw=10, wyaw=6, pU=-.12, hpitch=8,
                 gF=.42, gL=-.30, gU=1.36, gpitch=-40, gyaw=20, hF=-.10, hL=.52, hU=1.18, hy=60, hp=-10, rcurl=30, lcurl=20)),
        (8, dict(pyaw=78, wyaw=10, pF=-.02, pL=.05, pU=-.16, ryaw=60, rF=.24, rL=-.02, lyaw=70, lF=-.06, lL=.16, lpitch=20, ltoe=-20,
                 cyaw=18, syaw=10, gF=.52, gL=.12, gU=1.36, hF=-.42, hL=.22, hU=1.16, gyaw=80, hy=140, rknee=0, lknee=0)),
        (14, dict(pyaw=150, pL=.12, pF=-.02, pU=-.28, proll=-12, ryaw=150, rF=.08, rL=.24, lyaw=140, lF=-.16, lL=-.04, lpitch=20,
                  ltoe=-20, ppitch=8, spitch=10, cpitch=14, cyaw=6, syaw=4, wyaw=0, hyaw=0, nyaw=0, hpitch=10,
                  gF=-.12, gL=.58, gU=.95, hF=-.50, hL=.04, hU=.90, gyaw=150, hy=150, gpitch=20, hp=20)),
        (20, dict(pyaw=170, proll=-52, pU=-.62, pF=.04, pL=.28, lF=-.16, lL=-.12, lpitch=30, rF=.02, rL=.10, rpitch=20, rtoe=-10,
                  gF=-.18, gL=1.0, gU=.32, hF=-.34, hL=.56, hU=.62, croll=10, spitch=12, cpitch=12, settle=.3)),
        (25, dict(pyaw=176, proll=-86, pF=.08, pL=.42, ppitch=0, croll=3, spitch=10, cpitch=10, hroll=-10, npitch=6, hpitch=6,
                  lF=-.30, lL=-.18, lU=.12, lpitch=30, ltoe=0, rF=-.12, rL=-.32, rU=.03, rpitch=30, rtoe=0, lroll=-70, rroll=-75, lyaw=176, ryaw=176,
                  gF=-.30, gL=1.14, gU=.07, hF=-.34, hL=.80, hU=.16, gpitch=0, hp=0, gyaw=130, hy=150, rel=-.6, relb=-.5, settle=1)),
        (28, dict(croll=6, hroll=-4, hU=.20)),
        (32, dict(croll=0, hroll=-14, lF=-.36, lL=-.20, lU=.04, rF=-.08, rL=-.38, rU=.03, gU=.05, hF=-.34, hL=.84, hU=.05,
                  gyaw=110, groll=60, hy=120, hr=-60)),
    ], 33)
    add("BOTH_DEATH3", 20, 0, d3)
    add("BOTH_DEAD3", 20, 0, [d3[-1]])

    # ---- TORSO
    add("TORSO_GESTURE", 15, 0, keyed(b, [      # war cry: weapon overhead, fist pump, back on guard
        (0, {}),
        (5, dict(sup=0, gF=.22, gL=-.26, gU=.10, gpitch=25, spitch=10, cpitch=12, hpitch=0, hF=.26, hL=.20, hU=.12, hp=-20, lcurl=80, lel=.7)),
        (11, dict(gF=.06, gL=-.30, gU=.86, gpitch=-70, spitch=-6, cpitch=-14, npitch=-6, hpitch=-10, cyaw=-6, syaw=-4, nyaw=4, hyaw=6,
                  rel=1.0, relb=0, hF=.16, hL=.33, hU=.14, hp=-50, hy=-20, lelb=.8)),
        (15, dict(gU=.74, cpitch=-8, hpitch=-6)),
        (19, dict(gU=.90, cpitch=-16, hpitch=-14)),
        (23, dict(gU=.74, cpitch=-8, hpitch=-6)),
        (27, dict(gU=.88, cpitch=-15, hpitch=-12)),
        (36, dict(b)),
    ], 37))
    # MUST stay 6 @ 15 / 6 @ 15 / 5 @ 20 / 4 @ 20: the engine syncs the weapon models to these
    kick = keyed(b, [(0, dict(gF=.125, gU=.15, gpitch=-7, cpitch=0, spitch=0, cyaw=-25, hpitch=-3)),
                     (1, dict(gF=.13, gU=.16, gpitch=-9, cpitch=-1)),
                     (3, dict(gF=.175, gU=.142, gpitch=-3, cpitch=3, spitch=2, cyaw=-22, hpitch=-5)), (5, dict(b))], 6)
    add("TORSO_ATTACK", 15, 0, kick)
    g = mk(STAND2, I)
    add("TORSO_ATTACK2", 15, 0, keyed(g, [       # gauntlet punch
        (0, dict(gF=.30, gL=-.18, gU=.27, gpitch=0, cyaw=6, syaw=2, nyaw=-2, hyaw=-6)),
        (1, dict(gF=.53, gL=-.06, gU=.35, gyaw=4, gpitch=-2, cyaw=24, syaw=12, nyaw=-12, hyaw=-24, cpitch=12, hF=.16, hL=.22, hU=.26, relb=.2)),
        (2, dict(gF=.55)),
        (5, dict(g))], 6))
    low = dict(gF=.10, gL=-.24, gU=-.02, gpitch=55, gyaw=-10, sup=0, hF=.22, hL=.12, hU=.06, hp=10, hy=-30,
               cpitch=12, spitch=8, hpitch=0, cyaw=-26)
    add("TORSO_DROP", 20, 0, keyed(b, [(0, {}), (4, low)], 5))
    add("TORSO_RAISE", 20, 0, keyed(mk(b, low), [(0, {}), (3, dict(b))], 4))
    add("TORSO_STAND", 15, 0, [b])
    add("TORSO_STAND2", 15, 0, [g])

    # ---- LEGS
    add("LEGS_WALKCR", 20, 1, gait(16, mk(S, pU=-.38, pF=-.03, ppitch=16, wpitch=-6, lyaw=8, ryaw=-8, lknee=16, rknee=-16),
                                   A=.27, s=.58, lift=.10, off=34, strike=-6, kick=8, width=.14, bob=.012, bobph=1, yaw=9))
    add("LEGS_WALK", 25, 1, gait(16, mk(S, pU=-.055, ppitch=3, wpitch=0, lyaw=4, ryaw=-4), A=.30, s=.60, lift=.12, off=36,
                                 strike=-14, kick=14, width=.095, bob=.016, bobph=1, yaw=9))
    add("LEGS_RUN", 20, 1, gait(12, mk(S, pU=-.085, ppitch=13, wpitch=-3, lyaw=3, ryaw=-3), A=.42, s=.40, lift=.36, off=44,
                                strike=-10, kick=42, width=.085, bob=.032, bobph=-1, yaw=14, lead=.04, arm=2, roll=3.5))
    add("LEGS_BACK", 20, 1, gait(12, mk(S, pU=-.10, ppitch=-2, wpitch=2, lyaw=5, ryaw=-5), A=.33, s=.46, lift=.22, off=34,
                                 strike=-4, kick=20, width=.10, bob=.022, bobph=-1, yaw=10, back=True, lead=-.04))
    swim = []
    for i in range(12):
        d = mk(S, ppitch=52, wpitch=-26, pU=-.02, pF=-.10)
        for k, o, sg in (("l", 0, 1), ("r", .5, -1)):
            a = TAU * (i / 12 + o)
            # feet trail behind and flutter vertically
            d[k + "F"], d[k + "L"] = -1.04 + .03 * cos(a), sg * .10
            d[k + "U"] = .34 + .15 * sin(a)
            d[k + "pitch"] = 78 + 14 * cos(a + .6)
            d[k + "toe"] = 12
        d["proll"] = 4 * sin(TAU * i / 12); d["wroll"] = -3 * sin(TAU * i / 12)
        swim.append(d)
    add("LEGS_SWIM", 15, 1, swim)

    air = dict(pU=-.02, ppitch=6, wpitch=0, pyaw=-6, wyaw=6, lF=.20, lU=.30, lpitch=22, ltoe=10, lL=.12, rF=-.20, rU=.16, rpitch=48,
               rtoe=10, rL=-.12, lyaw=4, ryaw=-6)
    add("LEGS_JUMP", 18, 0, keyed(mk(S), [
        (0, dict(pU=-.14, ppitch=12, wpitch=-4, lF=.10, lU=.10, lpitch=15, rF=-.16, rpitch=38, rtoe=-30)),
        (2, dict(pU=0, lF=.27, lU=.42, lpitch=18, ltoe=0, rF=-.26, rU=.05, rpitch=62, rtoe=0, ppitch=8, pyaw=-8, wyaw=8)),
        (5, dict(lF=.27, lU=.46, rF=-.28, rU=.20, rpitch=66)),
        (8, air)], 9))
    add("LEGS_LAND", 15, 0, keyed(mk(S, air), [
        (0, dict(lF=.17, lU=.03, lpitch=16, rF=-.12, rU=.02, rpitch=26, pU=-.03)),
        (1, dict(pU=-.24, ppitch=16, wpitch=-6, lU=0, rU=0, lpitch=0, rpitch=16, rtoe=-16, ltoe=0, lF=.16, rF=-.14)),
        (2, dict(pU=-.27, ppitch=18, lknee=14, rknee=-18)),
        (4, dict(I, ppitch=2, wpitch=0, rpitch=0, rtoe=0, pU=-.10))], 5))
    airb = dict(pU=-.04, ppitch=10, wpitch=-6, pyaw=5, wyaw=-5, lF=.10, lU=.18, lpitch=30, ltoe=8, lL=.13, rF=.24, rU=.28, rpitch=12,
                rtoe=8, rL=-.13)
    add("LEGS_JUMPB", 20, 0, keyed(mk(S), [
        (0, dict(pU=-.16, ppitch=14, wpitch=-8, lF=.10, lpitch=26, ltoe=-24, rF=.18, rU=.08, rpitch=0)),
        (2, dict(pU=0, ppitch=2, wpitch=0, lF=.16, lU=.05, lpitch=52, ltoe=0, rF=.32, rU=.38, rpitch=0, pyaw=6, wyaw=-6)),
        (5, dict(rF=.33, rU=.46, lU=.20, lpitch=46, ppitch=6)),
        (9, airb)], 10))
    add("LEGS_LANDB", 15, 0, keyed(mk(S, airb), [
        (0, dict(lF=.08, lU=0, lpitch=22, ltoe=-20, rF=.16, rU=.04, rpitch=10, pU=-.08)),
        (1, dict(pU=-.26, ppitch=18, wpitch=-8, rU=0, rpitch=0, rtoe=0, lknee=14, rknee=-14)),
        (2, dict(I, ppitch=5, wpitch=-2, pU=-.14, lpitch=0, ltoe=0))], 3))
    idle, idlecr = [], []
    n = 24
    for i in range(n):
        a = TAU * i / n
        d = mk(S, I)
        d["pU"] += .010 * cos(a); d["pL"] = .008 * sin(a); d["wpitch"] += .8 * cos(a - .6)
        d["pyaw"] += .8 * sin(a); d["wyaw"] -= .8 * sin(a)
        d["cpitch"] += .9 * cos(a - .8); d["gU"] += .005 * cos(a - .8)
        idle.append(d)
        d = mk(S, IDLECR)
        d["pU"] += .012 * cos(a); d["pL"] = .008 * sin(a); d["wpitch"] += 1.2 * cos(a - .6)
        d["cpitch"] += .9 * cos(a - .8)
        idlecr.append(d)
    add("LEGS_IDLE", 15, 1, idle)
    add("LEGS_IDLECR", 15, 1, idlecr)
    turn = []
    for i in range(10):                       # small shuffle steps while the view turns
        ph = i / 10
        d = mk(S, I, pyaw=-8, wyaw=8, lF=.06, rF=-.06, ryaw=-16)
        for k, o in (("l", 0), ("r", .5)):
            q = (ph + o) % 1
            up = max(0, sin(TAU * q)) if q < .5 else 0
            d[k + "U"] = .075 * up
            d[k + "pitch"] = 18 * up
            d[k + "yaw"] += 9 * cos(TAU * q)
        d["pU"] = -.085 + .012 * cos(2 * TAU * ph)
        d["pL"] = -.02 * sin(TAU * ph)
        turn.append(d)
    add("LEGS_TURN", 20, 1, turn)
    return C


# =================================================================== solver: parameters -> bone matrices
class Solver:
    def __init__(s, ob, body):
        s.ob, s.b = ob, body
        s.rest = {b.name: b.matrix_local.copy() for b in ob.data.bones}
        s.par = {b.name: q3controls.solver_parent(ob.data.bones, b.name) for b in ob.data.bones}
        L = lambda n: ob.data.bones[n].length
        s.leg = {x: (L(f"thigh.{x}"), L(f"calf.{x}")) for x in "LR"}
        s.arm = {x: (L(f"upperarm.{x}"), L(f"lowerarm.{x}")) for x in "LR"}
        s.panels = [p for p in ("front", "back") if f"cloth_{p}_01" in s.rest]
        # the clips assume a pelvis height with nearly straight legs; the bind pose may be a wide stance
        q = body.S["L"]
        s.lift = q["ankle"].z + sum(s.leg["L"]) - .035 * body.kl + (body.C["pelvis"].z - q["hip"].z) - body.C["pelvis"].z
        s.clear = max(0.0, body.belly - .17 * body.k)          # bulky bodies hold the gun further out
        s.warn = {}

    def note(s, what, d):
        s.warn[what] = max(s.warn.get(what, 0), d)

    def fk(s, M, b, rot):
        """pose bone b = parent pose * rest offset * (rot given in armature axes at rest)"""
        p = s.par[b]
        rb = s.rest[b].to_3x3()
        M[b] = M[p] @ s.rest[p].inverted() @ s.rest[b] @ (rb.transposed() @ rot @ rb).to_4x4()

    @staticmethod
    def ik(a, c, l1, l2, pole):
        """middle joint of a two-bone chain"""
        d = c - a
        ln = max(1e-6, d.length)
        ln2 = max(abs(l1 - l2) * 1.001, min(ln, (l1 + l2) * .9999))
        u = d / ln
        x = (l1 * l1 - l2 * l2 + ln2 * ln2) / (2 * ln2)
        v = pole - u * pole.dot(u)
        return a + u * x + v.normalized() * math.sqrt(max(0, l1 * l1 - x * x))

    @staticmethod
    def reach(a, c, l):
        d = c - a
        return c if d.length <= l else a + d.normalized() * l

    def spine(s, q, dz=0.0):
        kl = s.b.kl
        M = {"root": s.rest["root"].copy()}
        rp = s.rest["pelvis"]
        M["pelvis"] = Matrix.Translation(rp.translation + D3(q["pF"] * kl, q["pL"] * kl, q["pU"] * kl + s.lift + dz)) \
            @ (R(q["pyaw"], q["ppitch"], q["proll"]) @ rp.to_3x3()).to_4x4()
        M["torso"] = M["pelvis"]                # the clips move the torso control; the hips on it stay at rest
        for b, k in (("spine_01", "w"), ("spine_02", "s"), ("chest", "c"), ("neck", "n"), ("head", "h")):
            s.fk(M, b, R(q[k + "yaw"], q[k + "pitch"], q[k + "roll"]))
        rs = s.rest["spine_01"]
        W = M["spine_01"] @ rs.inverted() @ Matrix.Translation(rs.translation)      # tag_torso, in armature axes
        return M, W

    def waist_pos(s, W, f, l, u):
        """hand position relative to tag_torso, scaled to this body"""
        b = s.b
        return W @ D3(f * b.ka + s.clear, l * b.ks, u * b.kt)

    def floor_hands(s, q):
        """the hands of a waist-space pose, as floor-space clip parameters"""
        _M, W = s.spine(q)
        k = s.b.k
        g = s.waist_pos(W, q["gF"], q["gL"], q["gU"]) / k
        h = s.waist_pos(W, q["gF"] + q["supF"], q["gL"] + .03, q["gU"] - .01) / k
        return dict(world=1, gF=-g.y, gL=g.x, gU=g.z, hF=-h.y, hL=h.x, hU=h.z, sup=1)

    def solve(s, q, dz=0.0, up=None):
        """dz lifts the pelvis; up = extra height of single hands/feet: {"arm.L": .02, ...}"""
        up = up or {}
        B, k, kl = s.b, s.b.k, s.b.kl
        M, W = s.spine(q, dz)
        rp = s.rest["pelvis"]
        pel = M["pelvis"].to_3x3() @ rp.to_3x3().transposed()       # pelvis delta rotation
        fwd_ang = {}
        for c, x, sg in (("l", "L", 1), ("r", "R", -1)):
            J = B.S[x]
            rf = s.rest[f"foot.{x}"]
            ank0 = J["ankle"]
            d = J["toe"] - ank0
            neutral = R(-math.degrees(math.atan2(d.x, -d.y)))        # undo the splay of the bind pose
            ry = R(q[c + "yaw"]) @ neutral
            r3 = R(q[c + "yaw"], q[c + "pitch"], q[c + "roll"]) @ neutral
            flat = D3(q[c + "F"] * kl, q[c + "L"] * kl + sg * (abs(J["hip"].x) - .112 * kl), ank0.z)
            heel, ball, toe = (V((p.x, p.y, 0)) - ank0 for p in (J["heel"], J["ball"], J["toe"]))
            piv = J["ball"] - ank0 if q[c + "pitch"] > 0 else heel
            ank = flat + ry @ piv - r3 @ piv
            sole = [heel, ball, ball + R(0, q[c + "toe"], 0) @ (toe - ball)]
            ank.z = q[c + "U"] * kl - min((r3 @ o).z for o in sole) + up.get(f"leg.{x}", 0)
            hip = M["pelvis"] @ (rp.inverted() @ s.rest[f"thigh.{x}"].translation)
            e = up.get(f"thigh.{x}", 0)
            if e:                                                   # lying: straighten the leg so the knee comes up
                away = V((ank.x - hip.x, ank.y - hip.y, 0)).normalized()
                full = math.sqrt(max(0, (sum(s.leg[x]) * .985) ** 2 - (ank.z - hip.z) ** 2))
                have = V((ank.x - hip.x, ank.y - hip.y, 0)).length
                ank = ank + away * max(0, min(e, full - have))
            a2 = s.reach(hip, ank, sum(s.leg[x]) * .997)
            s.note(f"foot.{x}", (a2 - ank).length / k)
            ank = a2
            M[f"foot_ik.{x}"] = Matrix.Translation(ank) @ (r3 @ rf.to_3x3()).to_4x4()
            pole = pel @ (R(q[c + "knee"]) @ D3(1, 0, .35))
            knee = s.ik(hip, ank, *s.leg[x], pole)
            dv = knee - (hip + ank) / 2
            M[f"knee_pole.{x}"] = Matrix.Translation(knee + (dv if dv.length > .01 * k else pole).normalized() * .5 * k) \
                @ s.rest[f"knee_pole.{x}"].to_3x3().to_4x4()
            M[f"toe.{x}"] = R(0, q[c + "toe"], 0)                     # local, resolved in basis()
            t = pel.transposed() @ (knee - hip)
            fwd_ang[x] = math.degrees(math.atan2(-t.y, -t.z))
        s.cloth = None
        if s.panels:                # loincloth / tabard: hangs with gravity, pushed by whichever thigh is in the way
            dn = pel.transposed() @ V((0, 0, -1))
            grav = max(-60, min(60, math.degrees(math.atan2(-dn.y, max(.15, -dn.z)))))
            raw = math.degrees(math.atan2(-dn.y, -dn.z))
            hi, lo = max(fwd_ang.values()), min(fwd_ang.values())
            rec, prone = smooth((-grav - 20) / 35), smooth((raw - 55) / 25)     # on the back / face down
            f = max(max(-6, min(grav, 25 * (1 - prone))), (.80 - .72 * rec) * hi + 1)
            b = min(max(grav, -25 * (1 - rec) + 8 * rec), .85 * lo - 1 + 10 * rec)
            s.cloth = [s.fold(M, "front", f, 1) if "front" in s.panels else 0,
                       s.fold(M, "back", b, -1) if "back" in s.panels else 0]
        # ---- arms
        W3 = W.to_3x3()
        for x in "LR":
            s.fk(M, f"clavicle.{x}", Matrix.Identity(3))

        def place(f, l, u, rot):
            if q["world"] > .5:
                return D3(f, l, u) * k, rot
            return s.waist_pos(W, f, l, u), W3 @ rot
        cols = lambda *v: Matrix(v).transposed()
        # right hand: bind-pose (fingers, palm, thumb) -> gun (forward, left, up)
        gp, gr = place(q["gF"], q["gL"], q["gU"], R(q["gyaw"], q["gpitch"], q["groll"]))
        rR, rL = B.hand["R"], B.hand["L"]
        dR = cols(gr @ D3(1, 0, 0), gr @ D3(0, 1, 0), gr @ D3(0, 0, 1)) @ rR.transposed()
        posR = gp + dR @ (B.S["R"]["wrist"] - B.grip("R"))
        # left hand, free: fingers forward, palm to the right, thumb up
        fp, fr = place(q["hF"], q["hL"], q["hU"], R(q["hy"], q["hp"], q["hr"]))
        lfree = cols(fr @ D3(1, 0, 0), fr @ D3(0, -1, 0), fr @ D3(0, 0, 1)) @ rL.transposed()
        # left hand on the fore-grip: palm up under the barrel, fingers forward and across
        fd = D3(cos(rad(38)), -sin(rad(38)), .10).normalized()
        pd = D3(0, -.55, 1)
        pd = (pd - fd * fd.dot(pd)).normalized()
        lsup = gr @ cols(fd, pd, pd.cross(fd)) @ rL.transposed()
        off = B.S["L"]["wrist"] - B.grip("L")
        gun = 30.0 / B.units                                    # guns have a fixed size in Quake units
        ps = gp + gr @ D3(q["supF"] * gun, 0, q["supU"] * gun) + lsup @ off
        pf = fp + lfree @ off
        dL = lfree.to_quaternion().slerp(lsup.to_quaternion(), q["sup"]).to_matrix()
        posL = pf.lerp(ps, q["sup"])
        for x, pos, d3, sg, o, bk in (("R", posR, dR, -1, q["rel"], q["relb"]), ("L", posL, dL, 1, q["lel"], q["lelb"])):
            cl = f"clavicle.{x}"
            tip = V((0, s.ob.data.bones[cl].length, 0))
            sh, base = M[cl] @ tip, M[cl].translation
            # the clavicle follows far or high reaches a little
            amt = max(0, min(1, ((pos - sh).length - .40 * B.ka) / (.25 * B.ka))) * .30
            qd = Quaternion().slerp((sh - base).rotation_difference(pos - base), amt).to_matrix()
            M[cl] = Matrix.Translation(base) @ (qd @ M[cl].to_3x3()).to_4x4()
            sh = M[cl] @ tip
            pos = pos + V((0, 0, up.get(f"arm.{x}", 0)))
            p2 = s.reach(sh, pos, sum(s.arm[x]) * .992)
            s.note(f"hand.{x}", (p2 - pos).length / k)
            M[f"hand_ik.{x}"] = Matrix.Translation(p2) @ (d3 @ s.rest[f"hand.{x}"].to_3x3()).to_4x4()
            pole = W3 @ D3(-bk, sg * o, -.75)
            el = s.ik(sh, p2, *s.arm[x], pole)
            dv = el - (sh + p2) / 2
            M[f"elbow_pole.{x}"] = Matrix.Translation(el + (dv if dv.length > .01 * k else pole).normalized() * .4 * k) \
                @ s.rest[f"elbow_pole.{x}"].to_3x3().to_4x4()
        return M

    def fold(s, M, side, ang, step):
        """swing a cloth panel outward until it clears the floor"""
        bones = s.ob.data.bones
        top = s.rest[f"cloth_{side}_01"].translation
        mid, tip = (bones[f"cloth_{side}_0{i}"].tail_local - top for i in (1, 2))
        D = M["pelvis"] @ s.rest["pelvis"].inverted()

        def clear(a):
            return min((D @ (top + R(0, -a, 0) @ mid)).z, (D @ (top + R(0, -a * .94, 0) @ tip)).z) / s.b.k
        best = ang
        for i in range(60):
            for a in (ang + 2 * i * step, ang - 2 * i * step):      # prefer outward, else tuck under
                if abs(a) < 100 and clear(a) > .02:
                    return a
                if abs(a) < 100 and clear(a) > clear(best):
                    best = a
        return best

    def basis(s, M, q, cloth):
        out = {}
        for b in ("torso", "spine_01", "spine_02", "chest", "neck", "head", "clavicle.L", "clavicle.R", "foot_ik.L", "foot_ik.R",
                  "knee_pole.L", "knee_pole.R", "hand_ik.L", "hand_ik.R", "elbow_pole.L", "elbow_pole.R"):
            p = s.par[b]
            out[b] = (M[p] @ s.rest[p].inverted() @ s.rest[b]).inverted() @ M[b]

        def loc(b, rot):
            rb = s.rest[b].to_3x3()
            out[b] = (rb.transposed() @ rot @ rb).to_4x4()
        for x in "LR":
            loc(f"toe.{x}", M[f"toe.{x}"])
        for side in s.panels:
            a = cloth[0 if side == "front" else 1]
            loc(f"cloth_{side}_01", R(0, -a, 0)); loc(f"cloth_{side}_02", R(0, a * .12, 0))
        curl = s.b.spec.get("curl", 1.0)                       # 0 for hands modelled as fists
        for x, c, t in (("L", q["lcurl"], q["lthumb"]), ("R", q["rcurl"], q["rthumb"])):
            h = s.b.hand[x]
            axis = h.col[0].cross(h.col[1])                    # fingers towards the palm
            loc(f"fingers.{x}", Matrix.Rotation(rad(c * curl), 3, axis))
            loc(f"thumb.{x}", Matrix.Rotation(rad(t * curl), 3, axis))
        return out


# =================================================================== actions
def new_action(ob, name):
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    ad = ob.animation_data or ob.animation_data_create()
    ad.action = act
    slot = act.slots.new(id_type='OBJECT', name=ob.name)
    ad.action_slot = slot
    strip = act.layers.new("Layer").strips.new(type='KEYFRAME')
    return act, strip.channelbag(slot, ensure=True)


def write(bag, poses):
    """poses: list per frame of {bone: basis matrix}"""
    n = len(poses)
    for b in poses[0]:
        prev, L, Q = None, [], []
        for p in poses:
            q = p[b].to_quaternion()
            if prev and prev.dot(q) < 0:
                q.negate()
            prev = q
            Q.append(q); L.append(p[b].to_translation())
        chans = [("rotation_quaternion", i, [q[i] for q in Q]) for i in range(4)]
        if b == "torso" or "_ik." in b or "_pole." in b:
            chans += [("location", i, [l[i] for l in L]) for i in range(3)]
        for path, i, vals in chans:
            fc = bag.fcurves.new(f'pose.bones["{b}"].{path}', index=i, group_name=b)
            fc.keyframe_points.add(n)
            for f, v in enumerate(vals):
                kp = fc.keyframe_points[f]
                kp.co = (f, v); kp.interpolation = 'LINEAR'
            fc.update()


GROUPS = {"trunk": {"pelvis", "spine_01", "spine_02", "chest", "neck", "head", "clavicle"},
          "arm.L": {"upperarm.L", "lowerarm.L", "forearm_twist.L", "hand.L"}, "arm.R": {"upperarm.R", "lowerarm.R", "forearm_twist.R", "hand.R"},
          "leg.L": {"calf.L"}, "leg.R": {"calf.R"}, "thigh.L": {"thigh.L"}, "thigh.R": {"thigh.R"}}


def lows(parts, body, dg, cache):
    """lowest point above the floor of the trunk and of each limb"""
    inv, out = np.array(body.matrix.inverted()), {g: 1e9 for g in GROUPS}
    for o in parts.values():
        if o.name not in cache:
            nm = {g.index: g.name for g in o.vertex_groups}
            lead = [nm[max(v.groups, key=lambda g: g.weight).group] if v.groups else "" for v in o.data.vertices]
            cache[o.name] = {g: np.array([n in s or n.split(".")[0] in s for n in lead]) for g, s in GROUPS.items()}
        ev = o.evaluated_get(dg)
        co = np.empty(len(ev.data.vertices) * 3, np.float32)
        ev.data.vertices.foreach_get("co", co)
        m = inv @ np.array(ev.matrix_world)
        z = co.reshape(-1, 3) @ m[2, :3] + m[2, 3]
        for g, k in cache[o.name].items():
            if k.any():
                out[g] = min(out[g], float(z[k].min()))
    return out


def build_anims(body, ob, parts, edit=None, only=None):
    """edit(clips) may change or replace the clip list [(name, fps, loop frames, [pose dict per frame])] before it is baked.
    only: rebuild just these clip names."""
    pose = body.spec.get("pose", {})                       # per-character changes to the shared stances
    saved = {n: dict(globals()[n]) for n in ("BASE", "STAND", "STAND2", "IDLE", "IDLECR")}
    try:
        for n, ch in pose.items():
            if n not in saved:
                raise ValueError(f"spec['pose'] has unknown stance {n}; use {sorted(saved)}")
            globals()[n].update(ch)
        rig = Solver(ob, body)
        todo = clips(rig.floor_hands(mk(STAND, IDLE)))
    finally:
        for n, d in saved.items():
            globals()[n].clear(); globals()[n].update(d)
    if edit:
        todo = edit(todo) or todo
    sc = bpy.context.scene
    ob.animation_data_create()
    for t in list(ob.animation_data.nla_tracks):
        ob.animation_data.nla_tracks.remove(t)
    for a in list(bpy.data.actions):
        if a.get("q3_char") == body.name and (only is None or a["q3_name"] in only):
            bpy.data.actions.remove(a)
    cache, prev_dz, prev_up, reach = {}, 0.0, {}, {}
    for i, (name, fps, loop, frames) in enumerate(todo):
        if only and name not in only:
            continue
        dz, ups = [0.0] * len(frames), [{} for _ in frames]
        death = name.startswith("BOTH_DEATH")
        if name.startswith("BOTH_DEAD") and not death:
            dz, ups = [prev_dz], [prev_up]
        for it in range(10 if death else 1):
            rig.warn = {}
            Ms, cl = [], []
            for q, z, u in zip(frames, dz, ups):
                Ms.append(rig.solve(q, z, u)); cl.append(rig.cloth)
            if loop and rig.panels:     # cloth lags a little behind the legs, but never cuts through them
                cl = [(max(c[0], .5 * c[0] + .5 * cl[j - 1][0]), min(c[1], .5 * c[1] + .5 * cl[j - 1][1])) for j, c in enumerate(cl)]
            if it:
                bpy.data.actions.remove(act)
            act, bag = new_action(ob, f"{i + 1:02d}_{name}")
            write(bag, [rig.basis(M, q, c) for M, q, c in zip(Ms, frames, cl)])
            if not death or it == 9:
                break
            for f, q in enumerate(frames):          # rest the body on the floor
                sc.frame_set(f)
                dg = bpy.context.evaluated_depsgraph_get()
                # the trunk rests on the floor; a hand or foot is raised by itself when its limb is thicker than the
                # reference's. Lifting the body for a low forearm would leave the trunk floating.
                low = lows(parts, body, dg, cache)
                gap = low.pop("trunk")
                th = {x: low.pop(f"thigh.{x}") for x in "LR"}
                if q["ppitch"] > 50:                    # face down
                    for x, z in th.items():
                        if z < -.004 * body.k:
                            ups[f][f"thigh.{x}"] = min(.5 * body.k, ups[f].get(f"thigh.{x}", 0) - z * 2 + .01 * body.k)
                else:
                    gap = min(gap, *th.values())
                gap -= .004 * body.k
                dz[f] += -gap if gap < 0 else -gap * q["settle"]
                for g, z in low.items():
                    if z < -.012 * body.k:
                        ups[f][g] = min(.16 * body.k, ups[f].get(g, 0) - z * 1.3)
        if death:
            prev_dz, prev_up = dz[-1], ups[-1]
        q3controls.rest_keys(bag)
        act["q3_name"], act["q3_fps"], act["q3_loop"], act["q3_char"] = name, fps, loop, body.name
        act.use_frame_range = True
        act.frame_start, act.frame_end = 0, max(0, len(frames) - 1)
        act.use_cyclic = bool(loop)
        w = {k: round(v, 2) for k, v in rig.warn.items() if v > .05}
        if w:
            reach[name] = w
    if reach:
        print("targets out of reach (reference units; small values or deaths are fine):", reach)
    layout_nla(ob, body)


def layout_nla(ob, body):
    """all clips end to end on one NLA track, at their animation.cfg frame numbers, with timeline markers"""
    sc = bpy.context.scene
    ad = ob.animation_data
    ad.action = None
    acts = sorted((a for a in bpy.data.actions if a.get("q3_char") == body.name), key=lambda a: a.name)
    names = {a["q3_name"] for a in acts}
    for m in list(sc.timeline_markers):
        if m.name in names:
            sc.timeline_markers.remove(m)
    tr = ad.nla_tracks.new(); tr.name = "Q3_ALL"
    f = 0
    for a in acts:
        n = int(a.frame_end) + 1
        st = tr.strips.new(a["q3_name"], f, a)
        st.action_frame_start, st.action_frame_end = 0, max(n - 1, .01)
        st.frame_start, st.frame_end = f, f + max(n - 1, .01)
        st.extrapolation, st.blend_type = 'HOLD_FORWARD' if f else 'HOLD', 'REPLACE'
        sc.timeline_markers.new(a["q3_name"], frame=f)
        f += n
    sc.render.fps = 20
    sc.frame_start, sc.frame_end = 0, f - 1
    sc.frame_set(0)
    print(f"{len(acts)} clips, {f} frames")
