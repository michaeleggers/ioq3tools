"""MD3 (version 15) writer. No Blender UI in here; matrices are mathutils, vertex data is numpy."""
import math
import struct

import numpy as np

MAX_VERTS = 999         # per surface: the engine rejects >= 1000
MAX_TRIS = 1999         # per surface: the engine rejects tris * 3 >= 6000
MAX_SURFACES = 32
MAX_FRAMES = 1024
MAX_QPATH = 64


class Q3Error(Exception):
    """Anything that would give a model the game cannot use."""


def _s64(text):
    raw = text.encode("ascii", "replace")
    if len(raw) >= MAX_QPATH:
        raise Q3Error(f"Name too long for Quake 3 (63 characters max): {text}")
    return raw.ljust(MAX_QPATH, b"\0")


def encode_normals(n):
    """unit normals -> the engine's 8 bit latitude / 8 bit longitude pairs"""
    k = 256 / math.tau
    lng = np.round(np.arccos(np.clip(n[:, 2], -1, 1)) * k).astype(np.int32) & 255
    lat = np.round(np.arctan2(n[:, 1], n[:, 0]) * k).astype(np.int32) & 255
    return (lat << 8) | lng


def write(path, qpath, surfaces, frames, tags):
    """
    surfaces: [{name, index (vertex indices into a frame), st, tris}]
    frames:   [(co (n,3), normals (n,3))]
    tags:     [{tag name: 4x4 Matrix}], one dict per frame
    """
    if len(frames) > MAX_FRAMES:
        raise Q3Error(f"{qpath}: {len(frames)} frames, the limit is {MAX_FRAMES}")
    if len(surfaces) > MAX_SURFACES:
        raise Q3Error(f"{qpath}: {len(surfaces)} surfaces, the limit is {MAX_SURFACES}. Reduce polygons or materials.")
    nf = len(frames)
    fr, tg = [], []
    for co, _no in frames:
        if np.abs(co).max() * 64 >= 32767:
            raise Q3Error(f"{qpath}: model is larger than 511 Quake units. Check Scale.")
        fr.append(struct.pack("<10f16s", *co.min(0), *co.max(0), 0, 0, 0,
                              float(np.linalg.norm(co, axis=1).max()), b""))
    for per_frame in tags:
        for name, m in per_frame.items():
            tg.append(struct.pack("<64s12f", _s64(name), *m.translation, *m.col[0][:3], *m.col[1][:3], *m.col[2][:3]))
    body = []
    normals = [encode_normals(no) for _co, no in frames]
    for s in surfaces:
        idx = s["index"]
        shader = struct.pack("<64si", _s64(""), 0)          # textures come from the .skin files
        tri = np.asarray(s["tris"], "<i4").tobytes()
        st = np.asarray(s["st"], "<f4").tobytes()
        xyz = []
        for (co, _no), enc in zip(frames, normals):
            a = np.empty((len(idx), 4), np.int32)
            a[:, :3] = np.round(co[idx] * 64)
            a[:, 3] = enc[idx]
            xyz.append(a.astype("<u2").tobytes())
        xyz = b"".join(xyz)
        o_tri = 108
        o_sh = o_tri + len(tri)
        o_st = o_sh + len(shader)
        o_xyz = o_st + len(st)
        end = o_xyz + len(xyz)
        body.append(struct.pack("<4s64s10i", b"IDP3", _s64(s["name"]), 0, nf, 1, len(idx), len(s["tris"]),
                                o_tri, o_sh, o_st, o_xyz, end) + tri + shader + st + xyz)
    fr, tg, body = b"".join(fr), b"".join(tg), b"".join(body)
    o_fr = 108
    o_tg = o_fr + len(fr)
    o_sf = o_tg + len(tg)
    with open(path, "wb") as f:
        f.write(struct.pack("<4si64s9i", b"IDP3", 15, _s64(qpath), 0, nf, len(tags[0]), len(surfaces), 0,
                            o_fr, o_tg, o_sf, o_sf + len(body)) + fr + tg + body)
