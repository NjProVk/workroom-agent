"""Make the files with the letters that a bare Linux has not (sim_gui/frontend/letters.js) out of the fonts as their authors publish them.

    python scripts/letters.py FOLDER    FOLDER has the originals under the names they are published with; needs fontTools and brotli

Nothing is fetched here: SOURCES says where each original is from, and one that is another file than the one named there is refused.
A script becomes a font of one weight, with its letters, the rules by which they join, and nothing else.
"""
from __future__ import annotations

import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote

FRONTEND = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend"
GOOGLE = "https://github.com/google/fonts/raw/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl/"
EMOJI = "https://github.com/googlefonts/noto-emoji/raw/3f09871afd5de7289104b2feb6192f5c196af32a/2D/fonts/"
DEJAVU = "https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/"
SOURCES = {  # script → its original and that file's SHA-256
    "arabic": (GOOGLE + "notosansarabic/NotoSansArabic%5Bwdth,wght%5D.ttf", ""),
    "armenian": (GOOGLE + "notosansarmenian/NotoSansArmenian%5Bwdth,wght%5D.ttf", ""),
    "bengali": (GOOGLE + "notosansbengali/NotoSansBengali%5Bwdth,wght%5D.ttf", ""),
    "devanagari": (GOOGLE + "notosansdevanagari/NotoSansDevanagari%5Bwdth,wght%5D.ttf", ""),
    "emoji": (EMOJI + "Noto-COLRv1.ttf", ""),
    "georgian": (GOOGLE + "notosansgeorgian/NotoSansGeorgian%5Bwdth,wght%5D.ttf", ""),
    "han": (GOOGLE + "notosanssc/NotoSansSC%5Bwght%5D.ttf", ""),
    "hangul": (GOOGLE + "notosanskr/NotoSansKR%5Bwght%5D.ttf", ""),
    "signs": (DEJAVU + "dejavu-sans-ttf-2.37.zip", ""),
    "thai": (GOOGLE + "notosansthai/NotoSansThai%5Bwdth,wght%5D.ttf", ""),
}
VERTICAL = {"valt", "vert", "vkrn", "vpal", "vrt2"}


def ranges() -> dict[str, set[int]]:
    """What the page asks of each file: the ranges in letters.js."""
    found, text = {}, (FRONTEND / "letters.js").read_text(encoding="utf-8")
    for name, said in re.findall(r'^    (\w+): \["[^"]+", ((?:"[^"]*"(?: \+\s*)?)+)\]', text, re.M):
        parts = "".join(re.findall(r'"([^"]*)"', said)).replace("U+", "").split(", ")
        found[name] = {code for first, _, last in (part.partition("-") for part in parts) for code in range(int(first, 16), int(last or first, 16) + 1)}
    return found


def standard(codec: str, rows: range, cells=range(0xA1, 0xFF)) -> set[int]:
    """The characters in these rows of a national table."""
    found = set()
    for row in rows:
        for cell in cells:
            try:
                found.add(ord(bytes([row, cell]).decode(codec)))
            except UnicodeDecodeError:
                pass  # an empty place in the table
    return found


def modern_han() -> set[int]:
    """Of the tens of thousands of Chinese characters, those that a text of today is written with: the whole of the Chinese table, and the first half,
    with the most used ones, of the Taiwanese and of the Japanese."""
    return standard("gb2312", range(0xB0, 0xF8)) | standard("euc_jp", range(0xB0, 0xD0)) | standard("big5", range(0xA4, 0xC7), [*range(0x40, 0x7F), *range(0xA1, 0xFF)])


def make(name: str, original: bytes, target: Path) -> int:
    """How many letters are in the file made."""
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    font = TTFont(io.BytesIO(original), fontNumber=0)
    if "fvar" in font:
        font = instantiateVariableFont(font, {axis.axisTag: {"wght": 400, "wdth": 100}.get(axis.axisTag, axis.defaultValue) for axis in font["fvar"].axes})
    wanted = ranges()[name]
    if name == "han":
        wanted = {code for code in wanted if not 0x4E00 <= code <= 0x9FFF} | modern_han()
    options = subset.Options(hinting=False, notdef_outline=False, name_IDs=[0, 1, 2, 3, 4, 5, 6, 13, 14])
    options.layout_features = [one for one in options.layout_features if one not in VERTICAL]
    options.drop_tables += ["SVG ", "STAT", "meta", "vhea", "vmtx", "VORG"]
    chosen = subset.Subsetter(options)
    chosen.populate(unicodes=wanted)
    chosen.subset(font)
    font.flavor = "woff2"
    font.save(target)
    return len(font.getBestCmap())


def main(folder: Path) -> int:
    originals = {}
    for name, (source, sha) in SOURCES.items():
        path = folder / unquote(source.rsplit("/", 1)[-1])
        if not path.is_file():
            print(f"{name}: no {path.name} in {folder}. It is published at {source}")
            return 1
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            print(f"{name}: {path.name} is another file than the one published at {source}")
            return 1
        if path.suffix == ".zip":
            with zipfile.ZipFile(path) as box:
                data = box.read(next(one for one in box.namelist() if one.endswith("/DejaVuSans.ttf")))
        originals[name] = data
    for name, data in originals.items():
        target = FRONTEND / "fonts" / f"letters-{name}.woff2"
        print(f"{target.name}: {make(name, data, target)} letters, {target.stat().st_size / 1000:.0f} KB")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
