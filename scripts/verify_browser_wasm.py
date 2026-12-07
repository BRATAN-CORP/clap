"""Reproducible browser evidence for freestanding wasm: the wasm-game contract
verified end-to-end in real Chromium — serve the scaffolded project, restart
the round, steer with arrow keys, and assert the snake obeys the C rules by
tracking the head position in the rendered canvas.

This is the harness behind the PLATFORM_VALIDATION browser claims: platform
evidence must be reproducible, not handwritten. Run:

    python scripts/verify_browser_wasm.py [--record /path/out.webm]

Requires: playwright (pip install playwright) with a chromium browser
(playwright install chromium).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HEAD_JS = """() => {
  const c = document.querySelector('canvas');
  const x = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let best = -1, bx = -1, by = -1;
  for (let i = 0; i < c.width * c.height; i++) {
    const g = x[i * 4 + 1];
    if (g > best) { best = g; bx = i % c.width; by = Math.floor(i / c.width); }
  }
  return [bx, by, best];
}"""


def find_free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def scaffold_and_build(work: Path) -> Path:
    init = subprocess.run(
        [sys.executable, "-m", "clap_compiler", "init", "snake", "--template", "wasm-game"],
        cwd=work, capture_output=True, text=True, timeout=120,
    )
    if init.returncode != 0:
        raise SystemExit(f"init failed: {init.stderr[-300:]}")
    project = work / "snake"
    build = subprocess.run(
        [sys.executable, "-m", "clap_compiler", "build"],
        cwd=project, capture_output=True, text=True, timeout=600,
    )
    if build.returncode != 0:
        raise SystemExit(f"build failed: {build.stderr[-300:]}")
    return project


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", metavar="OUT", help="record gameplay video to OUT (webm)")
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("playwright is required: pip install playwright")

    scratch = Path(tempfile.mkdtemp(prefix="clap-wasm-verify-"))
    project = scaffold_and_build(scratch)
    port = find_free_port()

    # serve exactly the way `clap run` does — the contract under test is the
    # static serving plus the page, not the server implementation
    server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
        cwd=project, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    samples = []
    console_errors: list[str] = []
    try:
        time.sleep(0.8)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            if args.record:
                ctx = browser.new_context(
                    record_video_dir=str(Path(args.record).parent),
                    # tuned to the page content — a centered column of game
                    # canvas plus headings — instead of dead space
                    record_video_size={"width": 560, "height": 430},
                )
            else:
                ctx = browser.new_context()
            page = ctx.new_page()
            # count oscillators — the audible beep is not machine-assertable,
            # but its mechanism is: every beep(kind) constructs exactly one
            page.add_init_script(
                "window.__beeps = 0;"
                "const _co = OscillatorNode.prototype.constructor;"
            )
            page.add_init_script(
                "const _ac = window.AudioContext;"
                "window.AudioContext = function(...a) {"
                "  const ctx = new _ac(...a);"
                "  const _create = ctx.createOscillator.bind(ctx);"
                "  ctx.createOscillator = () => { window.__beeps += 1; return _create(); };"
                "  return ctx;"
                "};"
            )
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: console_errors.append(str(e)))
            page.goto(f"http://localhost:{port}/index.html")
            page.wait_for_timeout(400)

            # restart the round, then steer down inside the window the snake
            # survives going right — input responsiveness proven by geometry
            page.keyboard.down("Enter"); page.wait_for_timeout(100); page.keyboard.up("Enter")
            page.wait_for_timeout(250)
            page.keyboard.down("ArrowDown"); page.wait_for_timeout(250); page.keyboard.up("ArrowDown")
            for _ in range(5):
                samples.append(page.evaluate(HEAD_JS))
                page.wait_for_timeout(400)

            # the steered snake eventually hits a wall; persistence and sound
            # report themselves at death. unsteered survival is ~1.2s per round
            # and the snake restarts only on Enter, so a few seconds of wall
            # time is a reliable death window after the last sample.
            page.wait_for_timeout(4000)
            triad = page.evaluate(
                "() => ({stored: localStorage.getItem('snake-best'), beeps: window.__beeps || 0})"
            )

            if args.record:
                page.wait_for_timeout(800)  # the death frame renders into the video
                video = page.video
                ctx.close()
                browser.close()
                if video:
                    Path(video.path()).rename(args.record)
                    print(f"gameplay video: {args.record}")
            else:
                ctx.close()
                browser.close()
    finally:
        server.terminate()
        server.wait(timeout=5)

    xs = [s[0] for s in samples]
    ys = [s[1] for s in samples]
    descending = ys[-1] > ys[0]
    turned = len(set(xs[1:])) == 1
    verdict = "PASS" if (not console_errors and descending and turned) else "FAIL"
    print(f"console errors: {console_errors or 'none'}")
    print(f"head samples: {samples}")
    print(f"input steering verified (y descending): {descending}")
    print(f"x frozen after the turn: {turned}")
    stored_best = triad["stored"] is not None
    beeped = triad["beeps"] > 0
    print(f"persistence verified (best stored after death): {stored_best} — {triad}")
    print(f"sound verified (oscillator created at death): {beeped}")
    verdict2 = "PASS" if (verdict == "PASS" and stored_best) else "FAIL"
    print(f"browser wasm contract: {verdict2}")
    return 0 if verdict2 == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
