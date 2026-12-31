"""Make the files with the letters that a bare Linux has not (sim_gui/frontend/letters.js) out of the fonts as their authors publish them.

    python scripts/letters.py FOLDER    FOLDER has the originals under the names they are published with; needs fontTools and brotli

Nothing is fetched here: SOURCES says where each original is from, and one that is another file than the one named there is refused.
A script becomes a font of one weight, with its letters, the rules by which they join, and nothing else. What came into each file is
written into the table of letters.js: the page asks a file for that and for nothing more, or a letter that is in no font would be lost
instead of shown as a box.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
from pathlib import Path
import re
import sys
from urllib.parse import unquote
import zipfile

FRONTEND = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend"
TABLE = FRONTEND / "letters.js"
GOOGLE = "https://github.com/google/fonts/raw/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl/"
EMOJI = ("https://github.com/googlefonts/noto-emoji/raw/3f09871afd5de7289104b2feb6192f5c196af32a/2D/fonts/Noto-COLRv1.ttf",
         "b8e25ea68db82f9e4d0aee921f4420be2be39887bd5c893a2ad98710531f9d0c")
SOURCES = {  # file → its original and that one's SHA-256
    "arabic": (GOOGLE + "notosansarabic/NotoSansArabic%5Bwdth,wght%5D.ttf", "63111b5b2e074dd48cc67692e0a2726d86ee94c1c37fe8598257b7b4e87e869e"),
    "armenian": (GOOGLE + "notosansarmenian/NotoSansArmenian%5Bwdth,wght%5D.ttf", "0870908d8318435a5daf1cd280ae15063f990cd9ad60f3e94c734ce9e1ffef71"),
    "bengali": (GOOGLE + "notosansbengali/NotoSansBengali%5Bwdth,wght%5D.ttf", "dcd42978094e584a849c84a51450eeac40c8826057d566ea6d4b9627a403a05a"),
    "devanagari": (GOOGLE + "notosansdevanagari/NotoSansDevanagari%5Bwdth,wght%5D.ttf", "14ec4af41f27482216d1c2229f417ff9b1425e1babb014e57d1d40d03229853e"),
    "emoji": EMOJI,
    "georgian": (GOOGLE + "notosansgeorgian/NotoSansGeorgian%5Bwdth,wght%5D.ttf", "dc591156f36842d38996c4a7a17fee9bb58e45da3e2cac7a31b7d33de700adb9"),
    "han": (GOOGLE + "notosanssc/NotoSansSC%5Bwght%5D.ttf", "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da"),
    "hangul": (GOOGLE + "notosanskr/NotoSansKR%5Bwght%5D.ttf", "194018e6b2b293a7964f037b25c0249ce1418bc9ab3c971060a03aa57861e252"),
    "keycaps": EMOJI,
    "signs": ("https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/dejavu-sans-ttf-2.37.zip",
              "5c6e497a2f36552cb5ffb112c413a6af39c0f3c47653662b90b4fa6499822fd7"),
    "thai": (GOOGLE + "notosansthai/NotoSansThai%5Bwdth,wght%5D.ttf", "5a1c559bb539583c8a1fd99d1c5b9491e5e14478c9cd2bd0970d5c3096cc9ef8"),
}


def span(*parts: str) -> set[int]:
    return {code for part in parts for first, _, last in [part.partition("-")] for code in range(int(first, 16), int(last or first, 16) + 1)}


def signs(text: str) -> set[int]:
    return {ord(sign) for sign in text}


JOINERS = "200C-200D"  # they say whether two letters join: a script needs them in its own font
# Signs in the usual places that are letters unless the text asks for a picture (⚠), but stand inside of joined ones (🤷‍♀️, ❤️‍🔥), or take the colour of a hand.
IN_PICTURES = signs("☝☠♀♂⚕⚖⚧⛓⛹✈✌✍❄❤➡")
PICTURES = span("231A-231B", "23E9-23EC", "23F0", "23F3", "25FD-25FE", "2614-2615", "2648-2653", "267F", "2693", "26A1", "26AA-26AB", "26BD-26BE", "26C4-26C5", "26CE",
                "26D4", "26EA", "26F2-26F3", "26F5", "26FA", "26FD", "2705", "270A-270B", "2728", "274C", "274E", "2753-2755", "2757", "2795-2797", "27B0", "27BF",
                "2B1B-2B1C", "2B50", "2B55", "1F000-1FAFF") | IN_PICTURES
# What the fonts have that come with Chrome on Linux (Liberation). Taken from ours, the columns of a code block would no longer stand under each other.
AT_HAND = signs("⁴⁵⁶⁷⁸⁹ⁿ₀₁₂₃₄₅₆₇₈₉ₐₑₒₓₔ←↑→↓↔↕↨⇔∂∆∏∑−∕∙√∞∟∩∫≈≠≡≢≤≥⌂⌐⌠⌡▀▄█▌▐░▒▓■□▪▫▬▲►▼◄◊○◌●◐◑◒◓◔◕◖◗◘◙◦☺☻☼☿♀♁♂♃♄♅♆♇♠♣♥♦♩♪♫♬♯") | span("2500-256C")
WANTED = {  # file → what it takes of its original, as far as that one has it
    "arabic": span("0600-06FF", "0750-077F", "0870-08FF", "200C-200E", "FB50-FDFF", "FE70-FEFC"),
    "armenian": span("0531-058F", "FB13-FB17"),
    "bengali": span("0964-0965", "0980-09FF", JOINERS, "25CC"),
    "devanagari": span("0900-097F", "1CD0-1CF9", JOINERS, "20B9", "25CC", "A8E0-A8FF"),
    "emoji": PICTURES | span("200D", "E0020-E007F"),
    "georgian": span("10A0-10FF", "1C90-1CBF", "2D00-2D2F"),
    "han": span("3000-312F", "31F0-31FF", "4E00-9FFF", "FF00-FFEF"),
    "hangul": span("1100-11FF", "3130-318F", "AC00-D7A3"),
    "keycaps": signs("#*0123456789") | span("20E3", "FE0F"),
    "signs": span("2070-209F", "2190-2BFF") - PICTURES - AT_HAND,
    "thai": span("0E01-0E5B", JOINERS, "25CC"),
}
UPRIGHT = {"valt", "vert", "vkrn", "vpal", "vrt2"}  # for lines that go from top to bottom
ROW = re.compile(r'^(    (\w+): \["[^"]+", )((?:"[^"]*"(?: \+\s*)?)+)\]', re.M)


def table() -> dict[str, set[int]]:
    """What the page asks of each file."""
    return {name: span(*"".join(re.findall(r'"([^"]*)"', said)).replace("U+", "").split(", ")) for _, name, said in ROW.findall(TABLE.read_text(encoding="utf-8"))}


def written(codes: set[int]) -> str:
    """The same as the page writes it: "U+0531-0556, U+0559"."""
    runs: list[list[int]] = []
    for code in sorted(codes):
        if runs and runs[-1][1] == code - 1:
            runs[-1][1] = code
        else:
            runs.append([code, code])
    return ", ".join(f"U+{first:04X}" + (f"-{last:04X}" if last > first else "") for first, last in runs)


def say(files: dict[str, set[int]]) -> None:
    """Into the table of the page, in lines of a bearable length."""
    def row(found):
        lines = [""]
        for part in re.split(r"(?<=, )", written(files[found[2]])):
            if len(lines[-1]) + len(part) > 150:
                lines.append("")
            lines[-1] += part
        return found[1] + '" +\n      "'.join(["", *lines]).removeprefix('" +\n      ') + '"]'
    text = TABLE.read_bytes().decode("utf-8")
    ends = "\r\n" if "\r\n" in text else "\n"
    TABLE.write_bytes(ROW.sub(row, text.replace("\r\n", "\n")).replace("\n", ends).encode("utf-8"))


def make(name: str, original: bytes, target: Path) -> set[int]:
    """The letters that are in the file made."""
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    font = TTFont(io.BytesIO(original), fontNumber=0)
    if "fvar" in font:
        font = instantiateVariableFont(font, {axis.axisTag: {"wght": 400, "wdth": 100}.get(axis.axisTag, axis.defaultValue) for axis in font["fvar"].axes}, updateFontNames=True)
    options = subset.Options(hinting=False, notdef_outline=True, name_IDs=[0, 1, 2, 3, 4, 5, 6, 13, 14])
    options.layout_features = [one for one in options.layout_features if one not in UPRIGHT]
    options.drop_tables += ["MATH", "SVG ", "STAT", "meta", "vhea", "vmtx", "VORG"]
    chosen = subset.Subsetter(options)
    chosen.populate(unicodes=WANTED[name])
    chosen.subset(font)
    font.flavor = "woff2"
    font.save(target)
    return set(font.getBestCmap())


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
        made = dict(zip(originals, side_by_side.map(make, originals, originals.values(), targets)))
    for target, letters in zip(targets, made.values()):
        print(f"{target.name}: {len(letters)} letters, {target.stat().st_size / 1000:.0f} KB")
    say(made)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
