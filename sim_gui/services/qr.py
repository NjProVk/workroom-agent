"""A QR code for a short text (the address of the phone page, a command for a phone), made here so the
app needs no package for it: bytes, error correction level M, versions 1 to 15 (up to 412 bytes).

matrix(text) is a list of rows of booleans (True: a dark module), without the quiet zone around
it; the page draws it.
"""
from __future__ import annotations

# version -> (bytes of data the code holds at level M, error correction bytes per block, blocks' data sizes)
VERSIONS = {
    1: (10, [16]), 2: (16, [28]), 3: (26, [44]), 4: (18, [32, 32]), 5: (24, [43, 43]), 6: (16, [27, 27, 27, 27]),
    7: (18, [31, 31, 31, 31]), 8: (22, [38, 38, 39, 39]), 9: (22, [36, 36, 36, 37, 37]), 10: (26, [43, 43, 43, 43, 44]),
    11: (30, [50] + 4 * [51]), 12: (22, 6 * [36] + 2 * [37]), 13: (22, 8 * [37] + [38]), 14: (24, 4 * [40] + 5 * [41]), 15: (24, 5 * [41] + 5 * [42]),
}
ALIGNMENT = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46],
             10: [6, 28, 50], 11: [6, 30, 54], 12: [6, 32, 58], 13: [6, 34, 62], 14: [6, 26, 46, 66], 15: [6, 26, 48, 70]}

EXP, LOG = [0] * 512, [0] * 256
_value = 1
for _index in range(255):
    EXP[_index], LOG[_value] = _value, _index
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _index in range(255, 512):
    EXP[_index] = EXP[_index - 255]


def multiply(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def correction(data: list[int], count: int) -> list[int]:
    """The Reed-Solomon bytes that follow a block of data: the rest of dividing it by the generator."""
    coefficients = divisor(count)
    rest = [0] * count
    for byte in data:
        factor = byte ^ rest.pop(0)
        rest.append(0)
        for index, coefficient in enumerate(coefficients):
            rest[index] ^= multiply(coefficient, factor)
    return rest


_DIVISORS: dict[int, list[int]] = {}


def divisor(count: int) -> list[int]:
    """The generator polynomial's coefficients, highest power first, without the leading one."""
    if count not in _DIVISORS:
        result = [0] * (count - 1) + [1]
        root = 1
        for _ in range(count):
            for index in range(count):
                result[index] = multiply(result[index], root)
                if index + 1 < count:
                    result[index] ^= result[index + 1]
            root = multiply(root, 2)
        _DIVISORS[count] = result
    return _DIVISORS[count]


def codewords(raw: bytes) -> tuple[int, list[int]]:
    """The version that holds the bytes, and every byte of the code in the order it is drawn."""
    for version, (extra, blocks) in VERSIONS.items():
        capacity, wide = sum(blocks), 16 if version >= 10 else 8
        if 4 + wide + 8 * len(raw) <= capacity * 8:
            break
    else:
        raise ValueError("The text is too long for a QR code here")
    bits = [0, 1, 0, 0] + [(len(raw) >> shift) & 1 for shift in range(wide - 1, -1, -1)]
    for byte in raw:
        bits += [(byte >> shift) & 1 for shift in range(7, -1, -1)]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    data = [int("".join(map(str, bits[index:index + 8])), 2) for index in range(0, len(bits), 8)]
    pad = 0xEC
    while len(data) < capacity:
        data.append(pad)
        pad ^= 0xEC ^ 0x11
    parts, at = [], 0
    for size in blocks:
        parts.append(data[at:at + size])
        at += size
    checks = [correction(part, extra) for part in parts]
    result = []
    for index in range(max(blocks)):
        result += [part[index] for part in parts if index < len(part)]
    for index in range(extra):
        result += [check[index] for check in checks]
    return version, result


def penalty(rows: list[list[bool]]) -> int:
    size, score = len(rows), 0
    columns = [[rows[y][x] for y in range(size)] for x in range(size)]
    for lines in (rows, columns):
        for line in lines:
            run, colour = 0, None
            for module in line:
                if module == colour:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run, colour = 1, module
            text = "".join("1" if module else "0" for module in line)
            score += 40 * (text.count("10111010000") + text.count("00001011101"))
    for y in range(size - 1):
        for x in range(size - 1):
            if rows[y][x] == rows[y][x + 1] == rows[y + 1][x] == rows[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, rows))
    score += 10 * (abs(dark * 20 - size * size * 10) // (size * size))
    return score


MASKS = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
         lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
         lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)


def matrix(text: str, mask: int | None = None) -> list[list[bool]]:
    version, data = codewords(text.encode("utf-8"))
    size = 17 + 4 * version
    rows = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(x, y, dark):
        rows[y][x], fixed[y][x] = bool(dark), True

    for index in range(size):  # the timing lines
        put(6, index, index % 2 == 0)
        put(index, 6, index % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # the three corner marks, each with its light border
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    centres = ALIGNMENT[version]
    for cy in centres:
        for cx in centres:
            if (cx, cy) in ((6, 6), (6, centres[-1]), (centres[-1], 6)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

    def format_bits(mask_index):
        value = mask_index  # level M is 00
        rest = value
        for _ in range(10):
            rest = (rest << 1) ^ ((rest >> 9) * 0x537)
        bits = (value << 10 | rest) ^ 0x5412
        bit = lambda index: (bits >> index) & 1  # noqa: E731
        for index in range(6):
            put(8, index, bit(index))
        put(8, 7, bit(6))
        put(8, 8, bit(7))
        put(7, 8, bit(8))
        for index in range(9, 15):
            put(14 - index, 8, bit(index))
        for index in range(8):
            put(size - 1 - index, 8, bit(index))
        for index in range(8, 15):
            put(8, size - 15 + index, bit(index))
        put(8, size - 8, True)

    format_bits(0)  # holds the places; the real bits come with the mask
    if version >= 7:
        rest = version
        for _ in range(12):
            rest = (rest << 1) ^ ((rest >> 11) * 0x1F25)
        bits = version << 12 | rest
        for index in range(18):
            a, b, dark = size - 11 + index % 3, index // 3, (bits >> index) & 1
            put(a, b, dark)
            put(b, a, dark)
    at, total = 0, len(data) * 8
    right = size - 1
    while right >= 1:  # two columns at a time, snaking up and down from the right edge
        if right == 6:
            right = 5
        for step in range(size):
            for side in range(2):
                x = right - side
                y = size - 1 - step if (right + 1) & 2 == 0 else step
                if not fixed[y][x] and at < total:
                    rows[y][x] = bool((data[at >> 3] >> (7 - (at & 7))) & 1)
                    at += 1
        right -= 2

    def masked(mask_index):
        rule = MASKS[mask_index]
        for y in range(size):
            for x in range(size):
                if not fixed[y][x] and rule(x, y):
                    rows[y][x] = not rows[y][x]

    best, lowest = mask, None
    if best is None:
        for candidate in range(8):
            masked(candidate)
            format_bits(candidate)
            score = penalty(rows)
            if lowest is None or score < lowest:
                best, lowest = candidate, score
            masked(candidate)  # the same mask again takes it off
    masked(best)
    format_bits(best)
    return [list(row) for row in rows]
