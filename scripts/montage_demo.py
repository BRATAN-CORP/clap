"""Montage the recorded terminal GIFs into a single mp4 promo video.

Title cards are rendered with PIL; GIF frames are decoded and re-encoded
with ffmpeg. The output is a single continuous video suitable for the
project site and social posts.
"""

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 960, 620
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

# (gif, title, subtitle, speed) — speed multiplies playback rate; the cold-start
# download pause is compressed hardest because the wait is the point.
SEGMENTS = [
    ("demo-coldstart.gif", "zero setup, literally", "No compiler on the machine — one command fixes that", 0.35),
    ("demo-quickstart.gif", "install  ·  init  ·  run", "Zero setup on a clean machine", 0.65),
    ("clap-windows-demo.mp4", "windows too, really", "Real PowerShell on Windows Server — no Visual Studio, no MinGW", 0.6),
    ("demo-watch.gif", "watch mode", "Save the file — CLAP rebuilds and restarts", 0.65),
    ("demo-doctest.gif", "real test assertions", "doctest bootstraps itself, pinned and verified", 0.65),
    ("demo-coverage.gif", "coverage reports", "Compiler-instrumented coverage your CI understands", 0.65),
    ("demo-ubsan.gif", "undefined behaviour sanitizer", "One flag — UB crashes with the exact line", 0.65),
    ("demo-sync.gif", "dependencies, declared once", "clap add pins it — zero flags to use it", 0.7),
    ("demo-compiled-deps.gif", "compiled libraries, zero configuration", "sqlite, cjson — the .c compiles into your build", 1.4),
    ("demo-wasm.gif", "beyond native: wasm32-wasi", "C to webassembly — no emscripten, no SDK", 1.0),
    ("demo-cmake.gif", "existing cmake projects welcome", "Your CMakeLists.txt builds with zero host tooling", 1.0),
    ("demo-crossrun.gif", "cross-compile becomes cross-run", "qemu-user executes foreign architectures in place", 1.0),
    ("demo-vendor.gif", "vendored dependencies", "Pinned, hash-verified release archives — no package manager", 0.65),
    ("demo-sqlite.gif", "real-world proof", "SQLite amalgamation compiles with zero project setup", 0.45),
    ("demo-cross.gif", "cross-compilation", "Windows, Linux, and macOS binaries from one host", 0.65),
]


def title_card(text_lines, out_path):
    img = Image.new("RGB", (W, H), (13, 17, 23))
    draw = ImageDraw.Draw(img)
    big = ImageFont.truetype(FONT_BOLD, 54)
    small = ImageFont.truetype(FONT_BOLD, 26)
    y = H // 2 - 70
    for i, line in enumerate(text_lines):
        font = big if i == 0 else small
        color = (229, 192, 123) if i == 0 else (154, 164, 176)
        width = draw.textlength(line, font=font)
        draw.text(((W - width) / 2, y), line, font=font, fill=color)
        y += 72 if i == 0 else 44
    img.save(out_path)


def main(assets, out_path):
    assets = Path(assets)
    work = Path("/tmp/clap-montage")
    work.mkdir(exist_ok=True)
    parts = []
    # opening card
    opening = work / "card-open.png"
    title_card(["CLAP", "zero-setup C/C++ compiler frontend"], opening)
    parts.append(("image", opening, 2.6))
    for gif, title, subtitle, speed in SEGMENTS:
        card = work / f"card-{title[:6].strip()}.png"
        title_card([title, subtitle], card)
        parts.append(("image", card, 1.8))
        parts.append(("gif", assets / gif, None))
    concat = work / "concat.txt"
    lines = []
    for kind, path, dur in parts:
        if kind == "image":
            # still images become 30fps video segments via loop
            seg = work / (path.stem + ".mp4")
            subprocess.run(
                ["ffmpeg", "-y", "-loop", "1", "-t", str(dur), "-i", str(path),
                 "-vf", "scale=960:620", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-r", "30", "-t", str(dur), str(seg)],
                check=True, capture_output=True,
            )
            lines.append(f"file '{seg}'")
        else:
            seg = work / (path.stem + ".mp4")
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(path),
                 "-vf", f"setpts={speed}*PTS,scale=960:620:force_original_aspect_ratio=decrease,pad=960:620:(ow-iw)/2:(oh-ih)/2:color=0x0d1117",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", str(seg)],
                check=True, capture_output=True,
            )
            lines.append(f"file '{seg}'")
    concat.write_text("\n".join(lines))
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)],
        check=True, capture_output=True,
    )
    print(f"montage -> {out_path} ({Path(out_path).stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/assets",
         sys.argv[2] if len(sys.argv) > 2 else "docs/assets/clap-demo.mp4")
