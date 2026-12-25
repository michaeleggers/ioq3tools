#!/usr/bin/env python3
"""Builds sarge.js, the character shown on the page, from the Quake III Arena demo pak0.pk3.

  python3 make_data.py pak0.pk3
"""
import base64
import json
import sys
import zipfile

P, W = "models/players/sarge/", "models/weapons2/machinegun/"
z = zipfile.ZipFile(sys.argv[1])
files = [n for n in z.namelist() if n.startswith(P) and n.endswith((".md3", ".skin", ".jpg", ".tga", ".cfg"))
         and not n.endswith(("_1.md3", "_2.md3", "glow.jpg")) and "/icon_" not in n]
files += [W + "machinegun.md3", W + "machinegun_barrel.md3", W + "machinegun.jpg", "textures/sfx/firegorre.tga"]
with open("sarge.js", "w") as o:
    o.write("// Files from the Quake III Arena demo pak0.pk3 (id Software), unchanged, base64. Built by make_data.py\nwindow.PAK = {\n")
    for f in files:
        o.write(f'{json.dumps(f)}: "{base64.b64encode(z.read(f)).decode()}",\n')
    o.write("};\n")
print(*files, sep="\n")
