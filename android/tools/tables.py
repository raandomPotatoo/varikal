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
