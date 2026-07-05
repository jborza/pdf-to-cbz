# pdf-to-cbz

Convert a scanned PDF book into a CBZ of pre-rendered page images sized for
an e-reader. Pre-rendering avoids the slow on-device PDF parsing/rasterization
that makes page turns sluggish on e-ink readers, and a background-whitening
pass fixes yellowed/aged paper scans without desaturating colored text or
illustrations.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install pymupdf pillow numpy
```

## Usage

```bash
.venv/bin/python pdf2cbz.py INPUT.pdf OUTPUT.cbz \
    --width 825 --height 1200 \
    --format jpg --quality 90 \
    --pages 290-294 \
    --whiten 1.0
```

Drop `--pages` to convert the whole book. Use a small `--pages` range first
to dial in resolution/format/whitening settings before committing to a full
run.

### Options

| Flag | Default | Description |
| --- | --- | --- |
| `--width` | `825` | Target width in px (PocketBook InkPad Lite: 825x1200) |
| `--height` | `1200` | Target height in px |
| `--format` | `jpg` | Output image format: `png` or `jpg` |
| `--quality` | `90` | JPEG quality 1-100 (ignored for `png`) |
| `--pages` | *(all)* | Page range, 1-based: `290-294`, `5,8,12-14`, `10-`, `-20`, or empty for the whole book |
| `--whiten` | `1.0` | Background whitening strength, `0.0` (off) to `1.0` (full correction) |
| `--black-point` | `0.5` | Percentile used to estimate the dark/ink point per channel |
| `--pad` | off | Pad every page to exactly `WIDTHxHEIGHT` with a white border. Off by default: pages are scaled to fit within the target box preserving aspect ratio, without padding |

Pages are rendered directly at the target resolution (no separate
rasterize-then-resize step), fitted to preserve aspect ratio.

## How whitening works

Scanned pages often have a yellowed/aged paper background instead of pure
white. `--whiten` estimates the paper color per RGB channel from the 95th
percentile of brightness (robust against a few very bright specular
highlights) and the ink black-point from the low end of the histogram, then
applies a per-channel levels stretch so paper maps to white and black text
maps to black. Colored ink is scaled by the same per-channel factor as the
paper rather than being desaturated to gray.

Verified on a real scanned page: background color moved from RGB(176, 170,
161) to RGB(254, 254, 254) at `--whiten 1.0`, with text staying crisp.

## Example

```bash
.venv/bin/python pdf2cbz.py \
    "books/Richard Thomas DeLamarter - Blue IBM's Use and Abuse of Power.pdf" \
    out/test_290-294.cbz --pages 290-294
```
