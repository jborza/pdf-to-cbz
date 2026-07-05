#!/usr/bin/env python3
"""Convert a scanned PDF book into a CBZ of pre-rendered images sized for an e-reader.

Rendering the pages to bitmaps ahead of time avoids the slow on-device PDF
parsing/rasterization that makes page turns sluggish on e-ink readers. This
also applies a background-whitening pass to fix yellowed/aged paper scans
without desaturating colored text/illustrations.
"""
import argparse
import io
import sys
import zipfile
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
from PIL import Image


def parse_page_range(spec: str, page_count: int) -> list[int]:
    """Parse '5', '5-10', '5-', '-10', '5,8,12-14' (1-based, inclusive) into 0-based indices."""
    if not spec:
        return list(range(page_count))
    result: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start = int(start_s) if start_s.strip() else 1
            end = int(end_s) if end_s.strip() else page_count
        else:
            start = end = int(part)
        start = max(1, start)
        end = min(page_count, end)
        result.extend(range(start - 1, end))
    # de-dupe while preserving order
    seen = set()
    ordered = []
    for i in result:
        if i not in seen:
            seen.add(i)
            ordered.append(i)
    return ordered


def whiten_background(img: Image.Image, strength: float, black_point: float) -> Image.Image:
    """Neutralize a yellowed/aged paper background while preserving ink colors.

    Estimates the paper (background) color per RGB channel from the bright
    end of each channel's histogram, then applies a per-channel levels
    stretch so that color maps to white. This is the standard "auto white
    balance from highlights" trick used by document scanners (e.g.
    ScanTailor's white balance) and keeps colored text/illustrations
    intact because ink is scaled by the same per-channel factor as the
    paper, just pulled further from white than the background is.
    """
    if strength <= 0:
        return img

    arr = np.asarray(img.convert("RGB"), dtype=np.float32)

    # Estimate the background (paper) color from the bright end of the
    # histogram per channel -- the 95th percentile is robust against a
    # small fraction of very bright specular highlights while still
    # representing "the paper", not the ink.
    bg = np.percentile(arr.reshape(-1, 3), 95, axis=0)
    bg = np.clip(bg, 1, 255)

    # Estimate a black point per channel from the dark end, so faded ink
    # still reaches a proper black instead of staying gray.
    black = np.percentile(arr.reshape(-1, 3), black_point, axis=0)
    black = np.clip(black, 0, bg - 1)

    # strength blends between the original image (0.0) and the fully
    # corrected image (1.0), so users can dial in partial correction.
    target_bg = np.full(3, 255.0)
    eff_black = black * strength + 0 * (1 - strength)
    eff_bg = bg * strength + target_bg * (1 - strength)

    scale = 255.0 / np.clip(eff_bg - eff_black, 1, None)
    out = (arr - eff_black) * scale
    out = np.clip(out, 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGB")


def render_page(page: fitz.Page, target_w: int, target_h: int, pad: bool) -> Image.Image:
    """Render a PDF page to a Pillow image that fits within target_w x target_h."""
    rect = page.rect
    scale = min(target_w / rect.width, target_h / rect.height)
    matrix = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, colorspace=fitz.csRGB, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

    if pad and (img.width != target_w or img.height != target_h):
        canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
        offset = ((target_w - img.width) // 2, (target_h - img.height) // 2)
        canvas.paste(img, offset)
        img = canvas

    return img


def convert(
    input_path: Path,
    output_path: Path,
    width: int,
    height: int,
    fmt: str,
    quality: int,
    pages_spec: str,
    whiten_strength: float,
    black_point: float,
    pad: bool,
) -> None:
    doc = fitz.open(input_path)
    page_indices = parse_page_range(pages_spec, doc.page_count)
    if not page_indices:
        print("No pages selected.", file=sys.stderr)
        sys.exit(1)

    ext = "jpg" if fmt == "jpg" else "png"
    digits = max(5, len(str(doc.page_count)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_STORED) as zf:
        for count, idx in enumerate(page_indices, start=1):
            page = doc.load_page(idx)
            img = render_page(page, width, height, pad)
            img = whiten_background(img, whiten_strength, black_point)

            buf = io.BytesIO()
            if fmt == "jpg":
                img.save(buf, format="JPEG", quality=quality, optimize=True)
            else:
                img.save(buf, format="PNG", optimize=True)

            name = f"page_{idx + 1:0{digits}d}.{ext}"
            zf.writestr(name, buf.getvalue())
            print(f"[{count}/{len(page_indices)}] page {idx + 1} -> {name}")

    print(f"Wrote {len(page_indices)} pages to {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Input PDF path")
    parser.add_argument("output", type=Path, help="Output CBZ path")
    parser.add_argument("--width", type=int, default=825, help="Target width in px (default: 825)")
    parser.add_argument("--height", type=int, default=1200, help="Target height in px (default: 1200)")
    parser.add_argument("--format", choices=["png", "jpg"], default="jpg", help="Output image format")
    parser.add_argument("--quality", type=int, default=90, help="JPEG quality 1-100 (ignored for png)")
    parser.add_argument(
        "--pages",
        default="",
        help="Page range, 1-based, e.g. '290-294', '5,8,12-14', or empty for the whole book",
    )
    parser.add_argument(
        "--whiten",
        type=float,
        default=1.0,
        help="Background whitening strength 0.0 (off) - 1.0 (full correction). Default: 1.0",
    )
    parser.add_argument(
        "--black-point",
        type=float,
        default=0.5,
        help="Percentile used to estimate the dark/ink point per channel (default: 0.5)",
    )
    parser.add_argument(
        "--pad",
        action="store_true",
        help="Pad rendered pages to exactly WIDTHxHEIGHT with a white border instead of leaving them at their fitted size",
    )
    args = parser.parse_args()

    convert(
        input_path=args.input,
        output_path=args.output,
        width=args.width,
        height=args.height,
        fmt=args.format,
        quality=args.quality,
        pages_spec=args.pages,
        whiten_strength=args.whiten,
        black_point=args.black_point,
        pad=args.pad,
    )


if __name__ == "__main__":
    main()
