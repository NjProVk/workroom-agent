"""The interface's translations: check them, hand the missing strings out, take them back in.

    python scripts/locales.py check                 every language against en.json
    python scripts/locales.py missing OUT_FOLDER    one file per language: the keys it lacks, in English
    python scripts/locales.py merge IN_FOLDER       put translated files from OUT_FOLDER back in
    add --engine to any of them for the engine console's texts (agent_sim/locales) instead of the app's

en.json is the source: every other file has the same keys, the same {placeholders} in each string
and, for plural entries, the forms its language needs. Keys are kept in en.json's order, so a
diff of a merged file shows only what changed. "languageName" is each file's own name for itself.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend" / "locales"
ENGINE = Path(__file__).resolve().parents[1] / "agent_sim" / "locales"
# Every language the app has; the engine's console speaks the same ones, so the engine's
# folder is checked against this list rather than against the files it happens to have.
ALL = sorted(path.stem for path in FOLDER.glob("*.json"))
PLACEHOLDER = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
# The forms Intl.PluralRules gives for whole numbers in each language; the app falls back to
# "other", so a missing form shows a slightly wrong word, never a missing one.
PLURAL_FORMS = {
    "ar": {"zero", "one", "two", "few", "many", "other"},
    "ru": {"one", "few", "many", "other"}, "uk": {"one", "few", "many", "other"},
    "pl": {"one", "few", "many", "other"}, "cs": {"one", "few", "other"},
    "zh": {"other"}, "ja": {"other"}, "ko": {"other"}, "vi": {"other"},
}
OWN = {"languageName"}
# Maps of English text written in code -> the reader's language: the engine's errors, and the
# built-in notification channels' labels and help. And the other words a thing is looked for by, by its name in the code.
MAPS = {"errors", "channelTexts", "searchAlso", "consoleCommands", "consoleAlso"}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def languages(folder=FOLDER):
    return {path.stem: load(path) for path in sorted(folder.glob("*.json"))
            if re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", path.stem)}


def plural_entries(source):
    return {key for key, value in source.items() if isinstance(value, dict) and key not in MAPS}


def problems(language, data, source):
    """What is wrong with one language's file, as lines of text; empty when it is complete."""
    found = []
    missing = [key for key in source if key not in data and key not in OWN]
    extra = [key for key in data if key not in source and key not in OWN]
    if missing:
        found.append(f"missing ({len(missing)}): " + ", ".join(missing[:20]) + (" …" if len(missing) > 20 else ""))
    if extra:
        found.append(f"not in en.json ({len(extra)}): " + ", ".join(extra[:20]))
    if language != "en" and not data.get("languageName"):
        found.append("no languageName")
    plurals = plural_entries(source)
    for key, value in source.items():
        if key not in data or key in OWN:
            continue
        other = data[key]
        if isinstance(value, dict) != isinstance(other, dict):
            found.append(f"{key}: should be {'an object' if isinstance(value, dict) else 'a string'}")
            continue
        if key in plurals:
            need = PLURAL_FORMS.get(language.split("-")[0], {"one", "other"})
            lacking = need - set(other)
            if lacking:
                found.append(f"{key}: plural forms missing: {', '.join(sorted(lacking))}")
            want = sorted(PLACEHOLDER.findall(value.get("other", "")))
            for form, text in other.items():
                if sorted(PLACEHOLDER.findall(str(text))) != want:
                    found.append(f"{key}.{form}: placeholders {want} but has {sorted(PLACEHOLDER.findall(str(text)))}")
        elif isinstance(value, dict):  # one of MAPS: English text -> the reader's language
            for inner, text in value.items():
                if inner not in other:
                    found.append(f"{key}.{inner}: missing")
                elif sorted(PLACEHOLDER.findall(text)) != sorted(PLACEHOLDER.findall(str(other[inner]))):
                    found.append(f"{key}.{inner}: placeholders differ")
        elif isinstance(value, str):
            if not isinstance(other, str):
                found.append(f"{key}: should be a string")
            elif sorted(PLACEHOLDER.findall(value)) != sorted(PLACEHOLDER.findall(other)):
                found.append(f"{key}: placeholders {sorted(PLACEHOLDER.findall(value))} but has {sorted(PLACEHOLDER.findall(other))}")
            elif value.strip() and not other.strip():
                found.append(f"{key}: empty")
    return found


def check(folder=FOLDER, every=None):
    """Problems per language; a language from `every` with no file at all is reported too."""
    files = languages(folder)
    source = files["en"]
    report = {language: problems(language, data, source) for language, data in files.items()}
    for language in every or ():
        report.setdefault(language, ["no file"])
    return report


def missing(out, folder=FOLDER, every=None):
    """For each language, the keys it lacks with their English text, to be translated.

    every: the languages to cover; by default the ones the folder has files for.
    """
    files = languages(folder)
    source = files["en"]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    written = {}
    for language in every or sorted(files):
        if language == "en":
            continue
        data = files.get(language, {})
        rows = {key: value for key, value in source.items() if key not in data and key not in OWN}
        if rows:
            save(out / f"{language}.json", rows)
            written[language] = len(rows)
    return written


def merge(incoming, folder=FOLDER, every=None):
    """Translated files (key -> text) back into the language files, in en.json's order.

    every: the languages that may be written; by default the ones the folder has files for.
    """
    files = languages(folder)
    source = files["en"]
    merged = {}
    for path in sorted(Path(incoming).glob("*.json")):
        if path.stem not in (every or files) or path.stem == "en":
            continue
        data = {**files.get(path.stem, {}), **{key: value for key, value in load(path).items() if key in source}}
        ordered = {key: data[key] for key in ["languageName", *source] if key in data}
        save(folder / f"{path.stem}.json", ordered)
        merged[path.stem] = len(load(path))
    return merged


def main(argv):
    folder = ENGINE if "--engine" in argv else FOLDER
    every = ALL if folder == ENGINE else None
    argv = [arg for arg in argv if arg != "--engine"]
    if not argv or argv[0] not in {"check", "missing", "merge"} or (argv[0] != "check" and len(argv) < 2):
        print(__doc__)
        return 2
    if argv[0] == "check":
        report = check(folder, every)
        bad = 0
        for language, lines in report.items():
            print(f"{language}: {'ok' if not lines else str(len(lines)) + ' problem(s)'}")
            for line in lines:
                print("   " + line)
            bad += bool(lines)
        return 1 if bad else 0
    if argv[0] == "missing":
        written = missing(argv[1], folder, every)
        print("\n".join(f"{language}: {count} strings to translate" for language, count in written.items())
              or "Every language has every string.")
        return 0
    merged = merge(argv[1], folder, every)
    print("\n".join(f"{language}: {count} strings merged" for language, count in merged.items()) or "Nothing to merge.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
