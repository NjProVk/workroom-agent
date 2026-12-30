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
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import unquote

FRONTEND = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend"
GOOGLE = "https://github.com/google/fonts/raw/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl/"
EMOJI = "https://github.com/googlefonts/noto-emoji/raw/3f09871afd5de7289104b2feb6192f5c196af32a/2D/fonts/"
DEJAVU = "https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/"
SOURCES = {  # script → its original and that file's SHA-256
    "arabic": (GOOGLE + "notosansarabic/NotoSansArabic%5Bwdth,wght%5D.ttf", "63111b5b2e074dd48cc67692e0a2726d86ee94c1c37fe8598257b7b4e87e869e"),
    "armenian": (GOOGLE + "notosansarmenian/NotoSansArmenian%5Bwdth,wght%5D.ttf", "0870908d8318435a5daf1cd280ae15063f990cd9ad60f3e94c734ce9e1ffef71"),
    "bengali": (GOOGLE + "notosansbengali/NotoSansBengali%5Bwdth,wght%5D.ttf", "dcd42978094e584a849c84a51450eeac40c8826057d566ea6d4b9627a403a05a"),
    "devanagari": (GOOGLE + "notosansdevanagari/NotoSansDevanagari%5Bwdth,wght%5D.ttf", "14ec4af41f27482216d1c2229f417ff9b1425e1babb014e57d1d40d03229853e"),
    "emoji": (EMOJI + "Noto-COLRv1.ttf", "b8e25ea68db82f9e4d0aee921f4420be2be39887bd5c893a2ad98710531f9d0c"),
    "georgian": (GOOGLE + "notosansgeorgian/NotoSansGeorgian%5Bwdth,wght%5D.ttf", "dc591156f36842d38996c4a7a17fee9bb58e45da3e2cac7a31b7d33de700adb9"),
    "han": (GOOGLE + "notosanssc/NotoSansSC%5Bwght%5D.ttf", "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da"),
    "hangul": (GOOGLE + "notosanskr/NotoSansKR%5Bwght%5D.ttf", "194018e6b2b293a7964f037b25c0249ce1418bc9ab3c971060a03aa57861e252"),
    "signs": (DEJAVU + "dejavu-sans-ttf-2.37.zip", "5c6e497a2f36552cb5ffb112c413a6af39c0f3c47653662b90b4fa6499822fd7"),
    "thai": (GOOGLE + "notosansthai/NotoSansThai%5Bwdth,wght%5D.ttf", "5a1c559bb539583c8a1fd99d1c5b9491e5e14478c9cd2bd0970d5c3096cc9ef8"),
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
        font = instantiateVariableFont(font, {axis.axisTag: {"wght": 400, "wdth": 100}.get(axis.axisTag, axis.defaultValue) for axis in font["fvar"].axes}, updateFontNames=True)
    wanted = ranges()[name]
    if name == "han":
        wanted = {code for code in wanted if not 0x4E00 <= code <= 0x9FFF} | modern_han()
    options = subset.Options(hinting=False, notdef_outline=False, name_IDs=[0, 1, 2, 3, 4, 5, 6, 13, 14])
    options.layout_features = [one for one in options.layout_features if one not in VERTICAL]
    options.drop_tables += ["MATH", "SVG ", "STAT", "meta", "vhea", "vmtx", "VORG"]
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
    targets = [FRONTEND / "fonts" / f"letters-{name}.woff2" for name in originals]
    with ProcessPoolExecutor() as side_by_side:
        for target, letters in zip(targets, side_by_side.map(make, originals, originals.values(), targets)):
            print(f"{target.name}: {letters} letters, {target.stat().st_size / 1000:.0f} KB")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
