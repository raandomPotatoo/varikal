"""Writes the letter tables, looks and sound presets of the PC program as Kotlin, so both programs share them.

Run from the repository's main folder:  python android/tools/tables.py
"""
from pathlib import Path

from varikal.media import effects, grade
from varikal.text import romanize as R
from varikal.ui import presets

out = ["// Written by tools/tables.py from the PC program. Change it there, not here.", "package app.varikal.core", ""]
q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'


def table(name, d):
    rows, row = [], "   "
    for k, v in d.items():
        cell = f" {q(k)} to {q(v)},"
        if len(row) + len(cell) > 138:
            rows.append(row)
            row = "   "
        row += cell
    out.append(f"internal val {name}: Map<String, String> = mapOf(\n" + "\n".join([*rows, row]) + "\n)\n")


for what in ("CONS", "CONJ", "IND", "DEP", "WORDS"):
    for lang in ("ml", "ta", "hi"):
        table(f"{what}_{lang.upper()}", getattr(R, what)[lang])
table("CHILLU", R.ML_CHILLU)
table("NUKTA", R.HI_NUKTA)
table("VOICED", R.TA_VOICED)


def value(v):
    if isinstance(v, dict):
        return "mapOf(" + ", ".join(f"{q(k)} to {value(x)}" for k, x in v.items()) + ")"
    if isinstance(v, (list, tuple)):
        return "listOf(" + ", ".join(map(value, v)) + ")"
    return q(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else str(float(v))


for name, doc, sets in (("LOOKS", "Ready-made looks. Each lists only what differs from the plain style.", presets.PRESETS),
                        ("GRADES", "Ready-made colours.", grade.PRESETS), ("SOUNDS", "Ready-made sound settings.", effects.PRESETS)):
    out.append(f"/** {doc} */\nval {name}: Map<String, Map<String, Any>> = linkedMapOf(")
    out += [f"    {q(k)} to {value(v) if v else 'emptyMap()'}," for k, v in sets.items()]
    out.append(")\n")
out.append(f"/** A look never changes these, unless it says so. */\nval LOOK_KEEPS = setOf({', '.join(map(q, presets.KEEP))})")
Path("android/app/src/main/java/app/varikal/core/Tables.kt").write_text("\n".join(out) + "\n", "utf-8")


# --- icons: the same drawings, as plain paths ---------------------------------------------------
import re
import xml.etree.ElementTree as ET

from varikal.ui import theme


def path(e):
    g = lambda k, d=0.0: float(e.get(k, d))
    if e.tag == "path":
        return e.get("d")
    if e.tag == "circle":
        x, y, r = g("cx"), g("cy"), g("r")
        return f"M{x - r:g} {y:g}a{r:g} {r:g} 0 1 0 {2 * r:g} 0a{r:g} {r:g} 0 1 0 {-2 * r:g} 0z"
    x, y, w, h, r = g("x"), g("y"), g("width"), g("height"), g("rx")
    return (f"M{x + r:g} {y:g}h{w - 2 * r:g}a{r:g} {r:g} 0 0 1 {r:g} {r:g}v{h - 2 * r:g}a{r:g} {r:g} 0 0 1 {-r:g} {r:g}h{2 * r - w:g}"
            f"a{r:g} {r:g} 0 0 1 {-r:g} {-r:g}v{2 * r - h:g}a{r:g} {r:g} 0 0 1 {r:g} {-r:g}z")


# Drawings only the phone needs.
extra = {"back": '<path d="M15 5l-7 7 7 7"/>', "more": '<path d="M12 5.500h.01M12 12h.01M12 18.500h.01" stroke-width="2.600"/>',
         "share": '<circle cx="6" cy="12" r="2.500"/><circle cx="17.500" cy="5.500" r="2.500"/><circle cx="17.500" cy="18.500" r="2.500"/><path d="M8.300 10.800l7-4M8.300 13.200l7 4"/>',
         "computer": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', "check": '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
         "copy": '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h2"/>',
         "motion": '<path d="M4 17c4 0 4-10 8-10s4 10 8 10"/><path d="M4 7h3M17 7h3"/>', "wave": '<path d="M3 12h2l2-6 3 13 3-15 3 12 2-4h3"/>',
         "speed": '<path d="M4 17a8.500 8.500 0 1 1 16 0"/><path d="M12 15l4-6"/>', "flip": '<path d="M12 3v18" stroke-dasharray="3 2.500"/><path d="M9 7L3 17h6zM15 7l6 10h-6z"/>',
         "turn": '<path d="M19 12a7 7 0 1 1-2.500-5.400"/><path d="M17 3v4h-4"/>'}
rows = []
for name, body in {**theme._ICONS, **extra}.items():
    if name in ("learn", "min", "max", "restore", "mark_in", "mark_out"):
        continue
    root = ET.fromstring("<g>" + body.replace("{c}", "ink") + "</g>")
    parts = [f'Mark({q(path(e))}{", fill = true" if e.get("fill") else ""}{", width = " + str(float(e.get("stroke-width"))) + "f" if e.get("stroke-width") else ""}'
             f'{", dash = true" if e.get("stroke-dasharray") else ""})' for e in root]
    rows.append(f"    {q(name)} to listOf({', '.join(parts)}),")
Path("android/app/src/main/java/app/varikal/ui/IconPaths.kt").write_text(
    "// Written by tools/tables.py from the PC program's icons. Change them there, not here.\npackage app.varikal.ui\n\n"
    "/** One stroke of an icon on a 24 by 24 field. */\nclass Mark(val d: String, val fill: Boolean = false, val width: Float = 1.7f, val dash: Boolean = false)\n\n"
    "val ICONS: Map<String, List<Mark>> = mapOf(\n" + "\n".join(rows) + "\n)\n", "utf-8")
