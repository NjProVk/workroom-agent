"""CVSS 4.0 and 3.1: a vector read, checked and scored, after the specifications of FIRST (first.org/cvss).

Version 4.0 has no formula: every vector belongs to one of 270 groups ("macro vectors") whose worst member
experts gave a score, and a milder member of the group lies as far below it as it is milder. The three tables
for that (SCORES, WORST, DEPTH) are those of FIRST's own calculator, github.com/FIRSTdotorg/cvss-v4-calculator
(Copyright FIRST, Red Hat, and contributors; BSD-2-Clause, see NOTICE).
"""
from __future__ import annotations

from itertools import product
import math
import re

BASE_4 = {"AV": "NALP", "AC": "LH", "AT": "NP", "PR": "NLH", "UI": "NPA", "VC": "HLN", "VI": "HLN", "VA": "HLN", "SC": "HLN", "SI": "HLN", "SA": "HLN"}
MORE_4 = {"E": "XAPU", "CR": "XHML", "IR": "XHML", "AR": "XHML", "MAV": "XNALP", "MAC": "XLH", "MAT": "XNP", "MPR": "XNLH", "MUI": "XNPA", "MVC": "XHLN", "MVI": "XHLN",
          "MVA": "XHLN", "MSC": "XHLN", "MSI": "XSHLN", "MSA": "XSHLN", "S": "XNP", "AU": "XNY", "R": "XAUI", "V": "XDC", "RE": "XLMH", "U": ("X", "Clear", "Green", "Amber", "Red")}
BASE_3 = {"AV": "NALP", "AC": "LH", "PR": "NLH", "UI": "NR", "S": "UC", "C": "HLN", "I": "HLN", "A": "HLN"}
MORE_3 = {"E": "XHFPU", "RL": "XUWTO", "RC": "XCRU", "CR": "XHML", "IR": "XHML", "AR": "XHML", "MAV": "XNALP", "MAC": "XLH", "MPR": "XNLH", "MUI": "XNR", "MS": "XUC",
          "MC": "XHLN", "MI": "XHLN", "MA": "XHLN"}
VERSIONS = {"4.0": (BASE_4, MORE_4), "3.1": (BASE_3, MORE_3), "3.0": (BASE_3, MORE_3)}
VECTOR = re.compile(r"CVSS:(4\.0|3\.1|3\.0)((?:/[A-Z]{1,3}:[A-Z][a-z]*)+)", re.I)

# How mild a value is, in steps from the worst one, and how far a step is. The arithmetic is done in the order
# of FIRST's calculator, on the same tenths: where a score lies right between two, its rounding goes the same way.
STEPS = (0.0, 0.1, 0.2, 0.3)
MILD = {"AV": "NALP", "PR": "NLH", "UI": "NPA", "AC": "LH", "AT": "NP", "VC": "HLN", "VI": "HLN", "VA": "HLN", "SC": "SHLN", "SI": "SHLN", "SA": "SHLN", "CR": "HML", "IR": "HML", "AR": "HML"}
PARTS = (("AV", "PR", "UI"), ("AC", "AT"), ("VC", "VI", "VA", "CR", "IR", "AR"), ("SC", "SI", "SA"))
# The worst vectors of each group: by the first, the second, the third with the sixth, and the fourth digit.
WORST = (
    (("N", "N", "N"),), (("A", "N", "N"), ("N", "L", "N"), ("N", "N", "P")), (("P", "N", "N"), ("A", "L", "P")),
), (
    (("L", "N"),), (("H", "N"), ("L", "P")),
), {
    (0, 0): ("HHHHHH",), (0, 1): ("HHLMMH", "HHHMMM"), (1, 0): ("LHHHHH", "HLHHHH"), (1, 1): ("LHLHMH", "LHHHMM", "HLHMHM", "HLLMHH", "LLHHHM"), (2, 1): ("LLLHHH",),
}, (
    (("H", "S", "S"),), (("H", "H", "H"),), (("L", "L", "L"),),
)
# How many steps lie between the worst and the mildest vector of a group (and one more).
DEPTH = (1, 4, 5), (1, 2), {(0, 0): 7, (0, 1): 6, (1, 0): 8, (1, 1): 8, (2, 1): 10}, (6, 5, 4)
SCORES = {
    "000000": 10, "000001": 9.9, "000010": 9.8, "000011": 9.5, "000020": 9.5, "000021": 9.2, "000100": 10, "000101": 9.6, "000110": 9.3, "000111": 8.7, "000120": 9.1, "000121": 8.1,
    "000200": 9.3, "000201": 9, "000210": 8.9, "000211": 8, "000220": 8.1, "000221": 6.8, "001000": 9.8, "001001": 9.5, "001010": 9.5, "001011": 9.2, "001020": 9, "001021": 8.4,
    "001100": 9.3, "001101": 9.2, "001110": 8.9, "001111": 8.1, "001120": 8.1, "001121": 6.5, "001200": 8.8, "001201": 8, "001210": 7.8, "001211": 7, "001220": 6.9, "001221": 4.8,
    "002001": 9.2, "002011": 8.2, "002021": 7.2, "002101": 7.9, "002111": 6.9, "002121": 5, "002201": 6.9, "002211": 5.5, "002221": 2.7,
    "010000": 9.9, "010001": 9.7, "010010": 9.5, "010011": 9.2, "010020": 9.2, "010021": 8.5, "010100": 9.5, "010101": 9.1, "010110": 9, "010111": 8.3, "010120": 8.4, "010121": 7.1,
    "010200": 9.2, "010201": 8.1, "010210": 8.2, "010211": 7.1, "010220": 7.2, "010221": 5.3, "011000": 9.5, "011001": 9.3, "011010": 9.2, "011011": 8.5, "011020": 8.5, "011021": 7.3,
    "011100": 9.2, "011101": 8.2, "011110": 8, "011111": 7.2, "011120": 7, "011121": 5.9, "011200": 8.4, "011201": 7, "011210": 7.1, "011211": 5.2, "011220": 5, "011221": 3,
    "012001": 8.6, "012011": 7.5, "012021": 5.2, "012101": 7.1, "012111": 5.2, "012121": 2.9, "012201": 6.3, "012211": 2.9, "012221": 1.7,
    "100000": 9.8, "100001": 9.5, "100010": 9.4, "100011": 8.7, "100020": 9.1, "100021": 8.1, "100100": 9.4, "100101": 8.9, "100110": 8.6, "100111": 7.4, "100120": 7.7, "100121": 6.4,
    "100200": 8.7, "100201": 7.5, "100210": 7.4, "100211": 6.3, "100220": 6.3, "100221": 4.9, "101000": 9.4, "101001": 8.9, "101010": 8.8, "101011": 7.7, "101020": 7.6, "101021": 6.7,
    "101100": 8.6, "101101": 7.6, "101110": 7.4, "101111": 5.8, "101120": 5.9, "101121": 5, "101200": 7.2, "101201": 5.7, "101210": 5.7, "101211": 5.2, "101220": 5.2, "101221": 2.5,
    "102001": 8.3, "102011": 7, "102021": 5.4, "102101": 6.5, "102111": 5.8, "102121": 2.6, "102201": 5.3, "102211": 2.1, "102221": 1.3,
    "110000": 9.5, "110001": 9, "110010": 8.8, "110011": 7.6, "110020": 7.6, "110021": 7, "110100": 9, "110101": 7.7, "110110": 7.5, "110111": 6.2, "110120": 6.1, "110121": 5.3,
    "110200": 7.7, "110201": 6.6, "110210": 6.8, "110211": 5.9, "110220": 5.2, "110221": 3, "111000": 8.9, "111001": 7.8, "111010": 7.6, "111011": 6.7, "111020": 6.2, "111021": 5.8,
    "111100": 7.4, "111101": 5.9, "111110": 5.7, "111111": 5.7, "111120": 4.7, "111121": 2.3, "111200": 6.1, "111201": 5.2, "111210": 5.7, "111211": 2.9, "111220": 2.4, "111221": 1.6,
    "112001": 7.1, "112011": 5.9, "112021": 3, "112101": 5.8, "112111": 2.6, "112121": 1.5, "112201": 2.3, "112211": 1.3, "112221": 0.6,
    "200000": 9.3, "200001": 8.7, "200010": 8.6, "200011": 7.2, "200020": 7.5, "200021": 5.8, "200100": 8.6, "200101": 7.4, "200110": 7.4, "200111": 6.1, "200120": 5.6, "200121": 3.4,
    "200200": 7, "200201": 5.4, "200210": 5.2, "200211": 4, "200220": 4, "200221": 2.2, "201000": 8.5, "201001": 7.5, "201010": 7.4, "201011": 5.5, "201020": 6.2, "201021": 5.1,
    "201100": 7.2, "201101": 5.7, "201110": 5.5, "201111": 4.1, "201120": 4.6, "201121": 1.9, "201200": 5.3, "201201": 3.6, "201210": 3.4, "201211": 1.9, "201220": 1.9, "201221": 0.8,
    "202001": 6.4, "202011": 5.1, "202021": 2, "202101": 4.7, "202111": 2.1, "202121": 1.1, "202201": 2.4, "202211": 0.9, "202221": 0.4,
    "210000": 8.8, "210001": 7.5, "210010": 7.3, "210011": 5.3, "210020": 6, "210021": 5, "210100": 7.3, "210101": 5.5, "210110": 5.9, "210111": 4, "210120": 4.1, "210121": 2,
    "210200": 5.4, "210201": 4.3, "210210": 4.5, "210211": 2.2, "210220": 2, "210221": 1.1, "211000": 7.5, "211001": 5.5, "211010": 5.8, "211011": 4.5, "211020": 4, "211021": 2.1,
    "211100": 6.1, "211101": 5.1, "211110": 4.8, "211111": 1.8, "211120": 2, "211121": 0.9, "211200": 4.6, "211201": 1.8, "211210": 1.7, "211211": 0.7, "211220": 0.8, "211221": 0.2,
    "212001": 5.3, "212011": 2.4, "212021": 1.4, "212101": 2.4, "212111": 1.2, "212121": 0.5, "212201": 1, "212211": 0.3, "212221": 0.1}


def read(text) -> tuple[str, dict] | None:
    """(the version, the metrics by their letters) of the vector in the text; None where there is no whole one."""
    found = VECTOR.search(str(text or ""))
    if found is None:
        return None
    base, more = VERSIONS[found.group(1)]
    known, metrics = {**base, **more}, {}
    for part in found.group(2)[1:].split("/"):
        key, _, value = part.partition(":")
        key = key.upper()
        value = value.capitalize() if key == "U" and found.group(1) == "4.0" and len(value) > 1 else value.upper()
        if key not in known or value not in tuple(known[key]) or key in metrics:
            return None
        metrics[key] = value
    if any(key not in metrics for key in base) or str(text)[found.end():found.end() + 1] in {"/", ":"}:
        return None
    # In the order of the specification, and without what says nothing ("not defined").
    return found.group(1), {key: metrics[key] for key in known if metrics.get(key, "X") != "X"}


def write(version: str, metrics: dict) -> str:
    base, more = VERSIONS[version]
    return f"CVSS:{version}/" + "/".join(f"{key}:{metrics[key]}" for key in {**base, **more} if metrics.get(key, "X") != "X")


def score(text) -> dict | None:
    """{"version", "vector", "metrics", "score", "level"} of the vector in the text, None where there is none."""
    told = read(text)
    if told is None:
        return None
    version, metrics = told
    number = four(metrics) if version == "4.0" else three(metrics, version)
    return {"version": version, "vector": write(version, metrics), "metrics": metrics, "score": number, "level": level(number)}


def level(number: float) -> str:
    return "none" if number == 0 else "low" if number < 4 else "medium" if number < 7 else "high" if number < 9 else "critical"


def choices() -> dict:
    """The base metrics of each version with their values, for the page to offer."""
    return {version: [[key, list(values)] for key, values in VERSIONS[version][0].items()] for version in ("4.0", "3.1")}


# Version 4.0 --------------------------------------------------------------------------------------------
def four(metrics: dict) -> float:
    # What the user's own environment changes stands in place of the base; what is not known counts at its worst.
    told = {key: metrics.get("M" + key) or metrics[key] for key in BASE_4}
    told.update({key: metrics.get(key) or "H" for key in ("CR", "IR", "AR")}, E=metrics.get("E") or "A")
    if all(told[key] == "N" for key in ("VC", "VI", "VA", "SC", "SI", "SA")):
        return 0.0
    group = group_of(told)
    top = SCORES["".join(map(str, group))]
    one, two, three_, four_, five, six = group

    def below(*digits):
        return SCORES.get("".join(map(str, digits)))
    third = (max(below(one, two, 0, four_, five, 1), below(one, two, 1, four_, five, 0)) if (three_, six) == (0, 0) else below(one, two, three_, four_, five, 1) if (three_, six) == (1, 0)
             else below(one, two, three_ + 1, four_, five, six))
    lower = (below(one + 1, two, three_, four_, five, six), below(one, two + 1, three_, four_, five, six), third, below(one, two, three_, four_ + 1, five, six))
    depths = (DEPTH[0][one], DEPTH[1][two], DEPTH[2][three_, six], DEPTH[3][four_])
    falls = [(top - score_) * (step / (depth * 0.1)) for score_, step, depth in zip(lower, apart(told, group), depths) if score_ is not None]
    # The fifth digit counts among the ways down, though nothing in its group is milder than its worst.
    ways = len(falls) + (below(one, two, three_, four_, five + 1, six) is not None)
    tenths = max(0.0, min(10.0, top - (sum(falls) / ways if ways else 0))) * 10
    whole = math.floor(tenths)
    return (whole + (tenths - whole >= 0.5)) / 10


def group_of(told: dict) -> tuple[int, ...]:
    easy = [told["AV"] == "N", told["PR"] == "N", told["UI"] == "N"]
    high = {key: told[key] == "H" for key in ("VC", "VI", "VA")}
    return (0 if all(easy) else 1 if any(easy) and told["AV"] != "P" else 2,
            0 if told["AC"] == "L" and told["AT"] == "N" else 1,
            0 if high["VC"] and high["VI"] else 1 if any(high.values()) else 2,
            0 if "S" in (told["SI"], told["SA"]) else 1 if "H" in (told["SC"], told["SI"], told["SA"]) else 2,
            "APU".index(told["E"]),
            0 if any(high[key] and told[asks] == "H" for key, asks in (("VC", "CR"), ("VI", "IR"), ("VA", "AR"))) else 1)


def apart(told: dict, group) -> list[float]:
    """How far milder the vector is than a worst one of its group, part by part; of several worst ones the
    first that is nowhere milder than the vector."""
    one, two, three_, four_, _five, six = group
    for worst in product(WORST[0][one], WORST[1][two], WORST[2][three_, six], WORST[3][four_]):
        steps = [[STEPS[MILD[key].index(told[key])] - STEPS[MILD[key].index(value)] for key, value in zip(keys, values)] for keys, values in zip(PARTS, worst)]
        if all(step >= 0 for part in steps for step in part):
            return [sum(part) for part in steps]
    raise AssertionError("a vector of no group")


# Versions 3.1 and 3.0 -----------------------------------------------------------------------------------
WEIGHTS = {"AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}, "AC": {"L": 0.77, "H": 0.44}, "UI": {"N": 0.85, "R": 0.62}, "C": {"H": 0.56, "L": 0.22, "N": 0},
           "E": {"H": 1, "F": 0.97, "P": 0.94, "U": 0.91}, "RL": {"U": 1, "W": 0.97, "T": 0.96, "O": 0.95}, "RC": {"C": 1, "R": 0.96, "U": 0.92}, "R": {"H": 1.5, "M": 1, "L": 0.5}}
RIGHTS = {"U": {"N": 0.85, "L": 0.62, "H": 0.27}, "C": {"N": 0.85, "L": 0.68, "H": 0.5}}


def up(value: float, version="3.1") -> float:
    """The next tenth up; version 3.1 leaves out what is only the noise of the arithmetic."""
    if version == "3.0":
        return math.ceil(value * 10) / 10
    whole = round(value * 100000)
    return whole / 100000 if whole % 10000 == 0 else (whole // 10000 + 1) / 10


def three(metrics: dict, version: str) -> float:
    around = any(key.startswith("M") or key in {"CR", "IR", "AR"} for key in metrics)
    told = {key: metrics.get("M" + key) or metrics[key] for key in BASE_3}
    wide = told["S"] == "C"
    lost = 1.0
    for key in "CIA":
        lost *= 1 - WEIGHTS["C"][told[key]] * (WEIGHTS["R"].get(metrics.get(key + "R"), 1) if around else 1)
    lost = min(1 - lost, 0.915) if around else 1 - lost
    if not wide:
        impact = 6.42 * lost
    elif around and version == "3.1":
        impact = 7.52 * (lost - 0.029) - 3.25 * (lost * 0.9731 - 0.02) ** 13
    else:
        impact = 7.52 * (lost - 0.029) - 3.25 * (lost - 0.02) ** 15
    if impact <= 0:
        return 0.0
    easy = 8.22 * WEIGHTS["AV"][told["AV"]] * WEIGHTS["AC"][told["AC"]] * RIGHTS[told["S"]][told["PR"]] * WEIGHTS["UI"][told["UI"]]
    base = up(min((1.08 if wide else 1) * (impact + easy), 10), version)
    known = [WEIGHTS[key].get(metrics.get(key), 1) for key in ("E", "RL", "RC")]
    return up(base * known[0] * known[1] * known[2], version)
