"""Converts the frontend's web fonts into TTF files the PDF library can embed.

The printed sheet should look like the app, so it uses the same two families:
Anek Bangla for text and IBM Plex Mono for figures. The frontend has them as
compressed web fonts (woff2); reportlab needs plain TrueType (ttf), and it can't
use a *variable* font (one file holding every weight and width), so we cut fixed
styles out of it.

Run once from the backend folder (needs `npm install` in frontend first):

    .venv\\Scripts\\python scripts/build_sheet_fonts.py

The results are committed in app/fonts/, so nobody needs to run this to use the app.
Both families are under the SIL Open Font License, which allows bundling them;
the license files are copied next to the fonts.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "frontend" / "node_modules"
ANEK = MODULES / "@fontsource-variable" / "anek-bangla"
PLEX = MODULES / "@fontsource" / "ibm-plex-mono"
OUT = ROOT / "backend" / "app" / "fonts"

# name -> (weight, width%) cut from the variable Anek Bangla font
ANEK_STYLES = {
    "AnekBangla-Regular": (400, 100),
    "AnekBangla-SemiBold": (600, 100),
    "AnekBangla-BoldCondensed": (700, 85),
}


def give_own_name(font: TTFont, name: str) -> None:
    """Each cut must carry its own internal name. reportlab (and PDF files) tell
    fonts apart by that name, so three cuts all called "Anek Bangla Regular"
    would silently collapse into one."""
    family, _, style = name.partition("-")
    names = font["name"]
    for name_id, value in ((1, f"{family} {style}"), (2, "Regular"), (4, f"{family} {style}"), (6, name)):
        names.setName(value, name_id, 3, 1, 0x409)  # Windows, Unicode, English
        names.setName(value, name_id, 1, 0, 0)  # Mac, Roman, English


def save_as_ttf(font: TTFont, name: str) -> None:
    give_own_name(font, name)
    font.flavor = None  # drop the woff2 compression
    path = OUT / f"{name}.ttf"
    font.save(path)
    print(f"  {path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print("Writing fonts:")

    source = ANEK / "files" / "anek-bangla-latin-standard-normal.woff2"
    for name, (weight, width) in ANEK_STYLES.items():
        variable = TTFont(source)
        fixed = instantiateVariableFont(variable, {"wght": weight, "wdth": width})
        save_as_ttf(fixed, name)

    for weight, style in ((400, "Regular"), (500, "Medium")):
        save_as_ttf(TTFont(PLEX / "files" / f"ibm-plex-mono-latin-{weight}-normal.woff2"), f"IBMPlexMono-{style}")

    shutil.copyfile(ANEK / "LICENSE", OUT / "OFL-AnekBangla.txt")
    shutil.copyfile(PLEX / "LICENSE", OUT / "OFL-IBMPlexMono.txt")
    print("  + license files")


if __name__ == "__main__":
    main()
