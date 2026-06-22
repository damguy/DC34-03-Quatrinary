"""Decode the DC34 "quatrinary" color-grid puzzle.

The grid uses four colors, shorthanded:
    White = W, Blue = U, Black = B, Red = R

Each color maps to one of the quaternary digits 0,1,2,3, giving 4! = 24
possible assignments. For each assignment the grid is read left-to-right,
top-to-bottom into quaternary digits, expanded to binary (2 bits per digit),
packed into bytes (8 bits per byte) and decoded as text.

The grid values can be supplied three ways:
    * directly from one of the grid images (PNG), decoded with the standard
      library only (no Pillow/numpy),
    * from a CSV/text file of color letters, or
    * as an inline whitespace/comma-delimited string.

By default only encodings whose decoded text contains a common English word
are printed (highlighted in green). Use --debug to print all 24 encodings,
with common-word matches still highlighted.
"""

import argparse
import itertools
import os
import re
import struct
import sys
import zlib

COMMON_WORDS = {
    "the",
    "and",
    "for",
    "are",
    "you",
    "was",
    "his",
    "her",
    "had",
    "not",
    "but",
    "what",
    "this",
    "that",
    "with",
    "have",
    "from",
    "they",
    "which",
    "anagram",
}
MIN_WORD_LENGTH = 3
GREEN = "\033[92m"
RESET = "\033[0m"

COLOR_LETTERS = ("W", "U", "B", "R")
QUAT_VALUES = (0, 1, 2, 3)
GRID_ROWS = 12
GRID_COLS = 13


def get_color_encodings(letters=COLOR_LETTERS, values=QUAT_VALUES):
    """Build every possible color-letter -> digit mapping (24 by default).

    Returns one dict per encoding with keys:
        index - sequential id (1..24)
        map   - {letter: digit} lookup, e.g. encoding["map"]["W"]
        label - human-readable string, e.g. "W=0,U=1,B=2,R=3"
    """
    if len(letters) != len(values):
        raise ValueError(
            f"letters ({len(letters)}) and values ({len(values)}) must match in length"
        )

    encodings = []
    for index, perm in enumerate(itertools.permutations(values), start=1):
        mapping = dict(zip(letters, perm))
        label = ",".join(f"{letter}={mapping[letter]}" for letter in letters)
        encodings.append({"index": index, "map": mapping, "label": label})
    return encodings


def parse_text_grid(text):
    """Turn CSV/whitespace-delimited grid text into a clean color-letter string.

    Commas and whitespace act as separators and are dropped. Any remaining
    character must be a valid color letter, otherwise a ValueError is raised.
    """
    color_string = ""
    for char in text.upper():
        if char.isspace() or char == ",":
            continue
        if char not in COLOR_LETTERS:
            raise ValueError(f"unmapped color letter {char!r} encountered in grid text")
        color_string += char
    return color_string


def _load_png(path):
    """Decode an 8-bit PNG into (width, height, channels, raw_pixels).

    Supports grayscale / grayscale+alpha / truecolor / truecolor+alpha using
    only the standard library. Palette PNGs are not supported.
    """
    with open(path, "rb") as handle:
        data = handle.read()

    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path!r} is not a PNG file")

    width = height = bit_depth = color_type = None
    idat = bytearray()
    pos = 8
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        chunk_type = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", chunk[:10])
        elif chunk_type == b"IDAT":
            idat += chunk
        elif chunk_type == b"IEND":
            break
        pos += 12 + length

    if bit_depth != 8:
        raise ValueError(f"only 8-bit PNGs are supported (got bit depth {bit_depth})")
    channels_by_type = {0: 1, 2: 3, 4: 2, 6: 4}
    if color_type not in channels_by_type:
        raise ValueError(f"unsupported PNG color type {color_type} (palette PNGs unsupported)")
    channels = channels_by_type[color_type]

    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    out = bytearray()
    previous = bytearray(stride)
    pos = 0
    for _ in range(height):
        filter_type = raw[pos]
        pos += 1
        line = bytearray(raw[pos : pos + stride])
        pos += stride
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            up_left = previous[i - channels] if i >= channels else 0
            if filter_type == 1:
                line[i] = (line[i] + left) & 0xFF
            elif filter_type == 2:
                line[i] = (line[i] + up) & 0xFF
            elif filter_type == 3:
                line[i] = (line[i] + ((left + up) >> 1)) & 0xFF
            elif filter_type == 4:
                predictor = left + up - up_left
                pa = abs(predictor - left)
                pb = abs(predictor - up)
                pc = abs(predictor - up_left)
                if pa <= pb and pa <= pc:
                    paeth = left
                elif pb <= pc:
                    paeth = up
                else:
                    paeth = up_left
                line[i] = (line[i] + paeth) & 0xFF
        out += line
        previous = line
    return width, height, channels, bytes(out)


def _classify_color(r, g, b):
    """Map an (r, g, b) sample to a color letter, or '?' if ambiguous."""
    if r > 150 and g < 100 and b < 100:
        return "R"
    if b > 150 and r < 100:
        return "U"
    if r > 150 and g > 150 and b > 150:
        return "W"
    if r < 80 and g < 80 and b < 80:
        return "B"
    return "?"


def read_grid_from_image(path, rows=GRID_ROWS, cols=GRID_COLS):
    """Read the color grid directly from a PNG, returning a color-letter string."""
    width, height, channels, pixels = _load_png(path)

    def pixel(x, y):
        offset = (y * width + x) * channels
        return pixels[offset], pixels[offset + 1], pixels[offset + 2]

    # Red and blue cells only ever appear inside the grid (never in the row/
    # column labels), so their bounding box gives us the grid extent.
    min_x, max_x, min_y, max_y = width, 0, height, 0
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            r, g, b = pixel(x, y)
            if (r > 150 and g < 100 and b < 100) or (b > 150 and r < 100):
                min_x, max_x = min(min_x, x), max(max_x, x)
                min_y, max_y = min(min_y, y), max(max_y, y)
    if min_x > max_x or min_y > max_y:
        raise ValueError(f"could not locate a colored grid in {path!r}")

    cell_w = (max_x - min_x) / cols
    cell_h = (max_y - min_y) / rows

    color_string = ""
    for row in range(rows):
        for col in range(cols):
            cx = int(min_x + cell_w * (col + 0.5))
            cy = int(min_y + cell_h * (row + 0.5))
            r_sum = g_sum = b_sum = count = 0
            for dy in (-5, 0, 5):
                for dx in (-5, 0, 5):
                    r, g, b = pixel(cx + dx, cy + dy)
                    r_sum, g_sum, b_sum, count = r_sum + r, g_sum + g, b_sum + b, count + 1
            letter = _classify_color(r_sum // count, g_sum // count, b_sum // count)
            if letter == "?":
                raise ValueError(f"ambiguous cell color at grid row {row + 1}, col {col + 1}")
            color_string += letter
    return color_string


def load_color_string(source, source_type="auto"):
    """Resolve a source into a clean color-letter string.

    source_type:
        "image"  - source is a path to a PNG grid image
        "file"   - source is a path to a CSV/text file (".png" auto-detected)
        "string" - source is an inline grid string
        "auto"   - infer: an existing file path is read (".png" -> image),
                   otherwise source is treated as an inline string
    """
    if source_type == "image":
        return read_grid_from_image(source)
    if source_type == "string":
        return parse_text_grid(source)
    if source_type in ("file", "auto"):
        is_path = isinstance(source, str) and os.path.isfile(source)
        if source_type == "file" and not is_path:
            raise FileNotFoundError(f"no such file: {source!r}")
        if is_path:
            if source.lower().endswith(".png"):
                return read_grid_from_image(source)
            with open(source, "r") as handle:
                return parse_text_grid(handle.read())
        return parse_text_grid(source)
    raise ValueError(f"unknown source_type {source_type!r}")


def decode_color_string(color_string, mapping):
    """Apply one encoding map and return the decoded text."""
    bit_pairs = {0: "00", 1: "01", 2: "10", 3: "11"}
    bits = "".join(bit_pairs[mapping[letter]] for letter in color_string)
    usable = len(bits) - (len(bits) % 8)
    data = bytes(int(bits[i : i + 8], 2) for i in range(0, usable, 8))
    return data.decode("latin-1")


def contains_common_word(text, common_words=COMMON_WORDS, min_word_length=MIN_WORD_LENGTH):
    """True if the text contains a common English word of sufficient length."""
    words = re.findall(r"[a-z]+", text.lower())
    candidates = {word for word in common_words if len(word) >= min_word_length}
    return any(word in candidates for word in words)


def _printable(text):
    """Render control characters as '.' so terminal output stays readable."""
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in text)


def format_result(index, label, text, is_match):
    output = f"[{index}] {label} => {_printable(text)}"
    if is_match:
        output = f"{GREEN}{output}{RESET}"
    return output


def decode_grid(source, source_type="auto", debug=False):
    """Decode the grid from source across all 24 encodings.

    source is required and may be a file path or an inline grid string (see
    load_color_string for source_type semantics). By default only encodings
    whose decoded text contains a common word are returned; when debug is True
    every encoding is returned, with matches still highlighted in green.
    """
    color_string = load_color_string(source, source_type)
    lines = []
    for encoding in get_color_encodings():
        text = decode_color_string(color_string, encoding["map"])
        is_match = contains_common_word(text)
        if debug or is_match:
            lines.append(format_result(encoding["index"], encoding["label"], text, is_match))
    return lines


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Decode the DC34 quatrinary color-grid puzzle across all 24 "
            "color-to-digit encodings. Requires an input source: a PNG grid "
            "image (--image), a CSV/text file of color letters (--file), or an "
            "inline color-letter string (--string). By default only encodings "
            "whose decoded text contains a common English word are printed (in "
            "green). Use --debug to print all 24 encodings, with matches still "
            "highlighted."
        )
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "-i",
        "--image",
        metavar="PATH",
        help="path to a PNG grid image (decoded with the standard library)",
    )
    source.add_argument(
        "-f",
        "--file",
        metavar="PATH",
        help="path to a CSV/text file of color letters (.png is auto-detected)",
    )
    source.add_argument(
        "-s",
        "--string",
        metavar="TEXT",
        help="inline grid as a whitespace/comma-delimited color-letter string",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="print all 24 encodings instead of only common-word matches",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.image is not None:
        source, source_type = args.image, "image"
    elif args.file is not None:
        source, source_type = args.file, "file"
    elif args.string is not None:
        source, source_type = args.string, "string"
    else:
        parser.print_help()
        return 0

    try:
        lines = decode_grid(source, source_type=source_type, debug=args.debug)
    except (ValueError, FileNotFoundError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
