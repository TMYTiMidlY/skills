#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["Pillow>=10"]
# ///
"""Validate PNG captures from Orca and assemble App Store preview sheets offline."""
import argparse
import glob
import os
from pathlib import Path

from PIL import Image, ImageDraw

W, H = 1290, 2796


def prepare(source, target):
    with Image.open(source) as image:
        if image.format != 'PNG' or image.size != (W, H):
            raise SystemExit(f'{source}: capture a {W}x{H} PNG in Orca; got {image.format} {image.size}')
        if 'A' in image.getbands() and image.getchannel('A').getextrema()[0] != 255:
            raise SystemExit(f'{source}: use an opaque slide background in Orca')
        with open(target, 'xb') as stream:
            image.convert('RGB').save(stream, format='PNG')


def preview_3up(pngs, out):
    """First three slides side by side at search-result thumbnail scale."""
    tw, gap = 330, 24
    th = tw * H // W
    sheet = Image.new('RGB', (3 * tw + 4 * gap, th + 2 * gap), 'white')
    for i, png in enumerate(pngs[:3]):
        with Image.open(png) as im:
            sheet.paste(im.resize((tw, th), Image.LANCZOS), (gap + i * (tw + gap), gap))
    sheet.save(out)


def compare_grid(dirs, out):
    """Stitch multiple rendered option directories into one labeled comparison sheet."""
    rows = []
    for d in dirs:
        pngs = sorted(p for p in glob.glob(os.path.join(d, '*.png'))
                      if os.path.basename(p) not in ('search_3up_preview.png', os.path.basename(out)))[:5]
        if pngs:
            rows.append((os.path.basename(os.path.normpath(d)), pngs))
    if not rows:
        raise SystemExit('error: no rendered PNGs found in --compare directories')
    cols = max(len(p) for _, p in rows)
    tw, gap, hdr = 260, 20, 38
    th = tw * H // W
    sheet = Image.new('RGB', (cols * tw + (cols + 1) * gap, len(rows) * (th + hdr + gap) + gap), '#f6f5f1')
    draw = ImageDraw.Draw(sheet)
    for r, (label, pngs) in enumerate(rows):
        y0 = gap + r * (th + hdr + gap)
        draw.text((gap, y0 + 10), f'Option {r + 1} - {label}', fill='#121211')
        for c, png in enumerate(pngs):
            with Image.open(png) as im:
                sheet.paste(im.resize((tw, th), Image.LANCZOS), (gap + c * (tw + gap), y0 + hdr))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    sheet.save(out)
    return os.path.abspath(out)


def main():
    ap = argparse.ArgumentParser(description='Prepare 1290x2796 App Store PNGs captured with Orca.')
    ap.add_argument('slides', nargs='*', help='Orca PNG capture(s), in gallery order')
    ap.add_argument('--compare', nargs='+', metavar='DIR', help='stitch rendered option dirs into one comparison PNG')
    ap.add_argument('-o', '--out', default='.', help='output directory (or PNG path with --compare)')
    args = ap.parse_args()

    if args.compare:
        out = args.out if args.out.lower().endswith('.png') else os.path.join(args.out, 'compare_options.png')
        print(compare_grid(args.compare, out))
        return
    if not args.slides:
        ap.error('slides are required unless --compare is given')

    os.makedirs(args.out, exist_ok=True)
    pngs = []
    for source in args.slides:
        png = str(Path(args.out).resolve() / (Path(source).stem + ".png"))
        prepare(source, png)
        pngs.append(png)
        print(png)
    if len(pngs) >= 3:
        preview = os.path.join(os.path.abspath(args.out), 'search_3up_preview.png')
        preview_3up(pngs, preview)
        print(preview)


if __name__ == '__main__':
    main()
