# DEF CON 34 — Puzzled Hacker CTF 03 — "Quatrinary" Challenge

A write-up and solution toolkit for a DEF CON CTF puzzle. The challenge handed
us a 12×13 grid of colored squares (`grid.png`) using four colors:

> White, Blue, Black, Red

The name "quatrinary" is the hint: the four colors map to the four **quaternary**
digits `0,1,2,3`. Read the grid in order and expand those base-4 digits to
binary, pack them into bytes, and decode as text. The catch is that the
color → digit assignment is unknown, so all `4! = 24` possible mappings have to
be tried.

## TL;DR

The decoding layers, in order:

```
color grid  →  quaternary digits  →  binary (2 bits/digit)  →  bytes (8 bits/byte)  →  text
```

Only one of the 24 color → digit mappings produces readable English. 

## How It Was Solved

### The grid — `grid.png`

A 12-row by 13-column grid of White / Blue / Black / Red squares (156 cells). At
156 cells → 156 quaternary digits → 312 bits → 39 bytes of plaintext.

The colors are shorthanded throughout as:

| Color | Letter |
| --- | --- |
| White | `W` |
| Blue | `U` |
| Black | `B` |
| Red | `R` |

### The solver — `quatrinary_grid_to_ascii.py`

A single, dependency-free script (Python 3 standard library only) does the whole
job:

1. **Read the grid** from any of three sources (see below).
2. **Generate all 24** color → digit mappings (every permutation of `0,1,2,3`).
3. For each mapping, **decode** the grid: color → quaternary digit → 2 bits →
   pack into bytes → text.
4. **Flag matches**: any decode containing a common English word is highlighted
   in green. By default only matches are printed; `--debug` prints all 24.

```bash
python3 quatrinary_grid_to_ascii.py --image grid.png
# [4] W=0,U=2,B=3,R=1 => What is SETEC ASTRONOMY an anagram for?
```

## Usage

An input source is required. Running with no arguments prints the help message:

```bash
python3 quatrinary_grid_to_ascii.py
```

It accepts three mutually-exclusive input sources:

```bash
python3 quatrinary_grid_to_ascii.py --image grid.png        # decode a PNG grid directly
python3 quatrinary_grid_to_ascii.py --file dc34_p3.csv      # decode a CSV/text grid (.png auto-detected)
python3 quatrinary_grid_to_ascii.py --string "R,R,R,B,..."  # decode an inline grid string
```

Add `--debug` to print all 24 mappings (common-word matches still highlighted
in green) instead of only the matches:

```bash
python3 quatrinary_grid_to_ascii.py --image grid.png --debug
```

The core logic is also exposed as a function:

```python
from importlib import import_module

quat = import_module("quatrinary_grid_to_ascii")
for line in quat.decode_grid("grid.png", source_type="image", debug=False):
    print(line)
```

## Reading the Grid from the Image

`grid.png` is decoded with the standard library only — no Pillow / numpy. The
script parses the PNG chunks, inflates the pixel data with `zlib`, reverses the
PNG row filters, then samples the center of each of the 12×13 cells and
classifies it into one of the four colors. This takes roughly a second (the
pure-Python de-filtering loop dominates), which is a fine trade for avoiding any
third-party dependency.

> Note: `grid_adversarial_noise.png` is a deliberately noised version of the
> grid intended to defeat naive pixel sampling. The solver will report a clean
> "ambiguous cell color" error on it — use the clean `grid.png` instead.

## Files

| File | Role |
| --- | --- |
| `grid.png` | The original challenge: a 12×13 grid of colored squares. |
| `grid_adversarial_noise.png` | A noised variant of the grid that defeats naive pixel sampling. |
| `dc34_p3.csv` | Hand transcription of the grid as comma-delimited color letters. |
| `quatrinary_grid_to_ascii.py` | The solver: reads the grid (image/CSV/string), tries all 24 mappings, highlights common-word matches. |

No third-party dependencies are required — everything uses the Python 3
standard library (`zlib`, `struct`, `itertools`, `argparse`, `re`).
