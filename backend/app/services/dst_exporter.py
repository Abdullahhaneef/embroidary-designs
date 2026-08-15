"""DST export via pyembroidery.

The DST format itself does not encode thread colours; viewers fall back to a
default rainbow palette which looks nothing like the design. To fix that:

  1. We write an ``EDR`` companion (Embird colour) file — Wilcom, Embird and
     several online viewers pick this up automatically when it sits next to
     the DST with the same base name.
  2. We write an ``INF`` companion (Melco colour info) file — the second
     widely-supported DST colour sidecar; some viewers only read this one.
  3. We also emit a ``PES`` file (Brother) which stores thread colours
     natively; any viewer that supports PES will show the correct palette
     without needing sidecars.

The pipeline hands back the DST path (that's what the API + frontend already
consume) but ensures the sidecars live next to it on disk so anyone unzipping
a job folder or opening it in a desktop tool sees correct colours.
"""

from __future__ import annotations

from pathlib import Path

from pyembroidery import (
    EmbPattern,
    JUMP,
    write_dst,
    write_pes,
    EdrWriter,
    InfWriter,
)

from app.models.design import DesignDocument

# Embroidery unit in pyembroidery is 0.1 mm
MM_TO_UNIT = 10.0


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    s = hex_str.lstrip("#")
    if len(s) != 6:
        return (0, 0, 0)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _emission_order(design: DesignDocument) -> list[int]:
    """Return the palette indices in the order they're referenced by
    ``color_change`` commands in the stitch stream.

    pyembroidery's PES/PEC writers pair each stitch block with the next thread
    in ``pattern.threadlist`` (by position, not by any per-stitch index we
    supply). If we add threads in palette order but emit color changes in a
    different order (e.g. biggest-region-first), the wrong thread ends up
    painting each block — that's what caused the "gold ribbons" bug.
    """
    seen: list[int] = []
    for pt in design.stitches:
        if pt.command == "color_change" and pt.color_index is not None:
            if pt.color_index not in seen:
                seen.append(pt.color_index)
    # Any palette entries that never get stitched still need a slot at the
    # end so the pattern's palette length matches design.color_stops.
    for i in range(len(design.color_stops)):
        if i not in seen:
            seen.append(i)
    return seen


def design_to_pattern(design: DesignDocument) -> EmbPattern:
    pattern = EmbPattern()

    # Build threadlist in the ORDER the stitches emit color_change commands
    # so pyembroidery pairs each stitch block with the intended thread.
    order = _emission_order(design)
    for slot, palette_idx in enumerate(order):
        stop = design.color_stops[palette_idx]
        r, g, b = _hex_to_rgb(stop)
        # ``catalog_number`` must be a non-empty string for the DST extended
        # header (``TC:hex,description,catalog``) to serialise; several DST
        # viewers refuse the line if any field is blank.
        pattern.add_thread({
            "rgb": (r, g, b),
            "hex": stop,
            "name": f"Thread{slot + 1}",
            "description": f"Thread{slot + 1}",
            "catalog": f"T{slot + 1:03d}",
        })

    for pt in design.stitches:
        x = int(round(pt.x * MM_TO_UNIT))
        y = int(round(pt.y * MM_TO_UNIT))
        if pt.command == "end":
            pattern.end()
            break
        if pt.command == "color_change":
            pattern.color_change()
            continue
        if pt.command == "jump":
            pattern.add_stitch_absolute(JUMP, x, y)
            continue
        pattern.stitch_abs(x, y)
    else:
        pattern.end()

    pattern.extras["name"] = design.job_id[:8]
    return pattern


def export_dst(design: DesignDocument, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pattern = design_to_pattern(design)

    # ``version="extended"`` triggers Wilcom-style ``TC:...`` thread lines in
    # the DST header. Most modern DST viewers (Wilcom, Embird, several online
    # viewers) read these and render the correct palette instead of falling
    # back to a rainbow assignment.
    write_dst(pattern, str(path), {"version": "extended"})

    stem = path.with_suffix("")
    # EDR sidecar (Embird / Wilcom colour info)
    edr_path = stem.with_suffix(".edr")
    with edr_path.open("wb") as fh:
        EdrWriter.write(pattern, fh)
    # INF sidecar (Melco colour info)
    inf_path = stem.with_suffix(".inf")
    with inf_path.open("wb") as fh:
        InfWriter.write(pattern, fh)
    # Native-colour PES twin so any Brother-compatible viewer shows the
    # correct palette without sidecars.
    pes_path = stem.with_suffix(".pes")
    write_pes(pattern, str(pes_path))

    return path
