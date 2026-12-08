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
                    has_touch=True,
                    record_video_dir=str(Path(args.record).parent),
                    # tuned to the page content — a centered column of game
                    # canvas plus headings — instead of dead space
                    record_video_size={"width": 560, "height": 430},
                )
            else:
                ctx = browser.new_context(has_touch=True)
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
            # a fake standard-mapping gamepad the test drives by mutating
            # window.__pad — verifies the page glue without physical hardware
            page.add_init_script(
                "window.__pad = {buttons: {}, axes: [0, 0]};"
                "navigator.getGamepads = () => {"
                "  const bs = [];"
                "  for (let i = 0; i < 17; i++) bs.push({pressed: !!window.__pad.buttons[i], value: window.__pad.buttons[i] ? 1 : 0});"
                "  return [{connected: true, id: 'verify-fake-pad', index: 0, mapping: 'standard',"
                "           axes: [window.__pad.axes[0], window.__pad.axes[1], 0, 0], buttons: bs}];"
                "};"
            )
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: console_errors.append(str(e)))
            page.goto(f"http://localhost:{port}/index.html")
            page.wait_for_timeout(400)

            # attract mode: an unattended machine plays itself — arcade canon.
            # with zero input the head must MOVE across a full second, driven
            # by the autopilot in C; the first direction key ends the demo
            idle_a = page.evaluate(HEAD_JS)
            page.wait_for_timeout(1000)
            idle_b = page.evaluate(HEAD_JS)

            # grab the machine: the first direction key ends attract mode.
            # the snake then descends — wherever the autopilot had it — and
            # a descending snake hits the bottom wall within two seconds, so
            # the death window below is deterministic. a key during the
            # attract death frame is equally fine: that is the death-grab,
            # restarting as a human round in the same end state.
            page.keyboard.down("ArrowDown"); page.wait_for_timeout(100); page.keyboard.up("ArrowDown")
            page.wait_for_timeout(2500)

            # restart the dead round, then steer down — input responsiveness
            # proven by geometry from the known spawn position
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

            # round two — gamepad steering: restart, then hold dpad-down on
            # the fake pad and prove the snake turns exactly as it did for
            # the keyboard. the game cannot tell the difference, which is
            # the point of the contract.
            page.keyboard.down("Enter"); page.wait_for_timeout(100); page.keyboard.up("Enter")
            page.wait_for_timeout(250)
            page.evaluate("window.__pad.buttons[13] = 1")
            pad_samples = []
            for _ in range(5):
                pad_samples.append(page.evaluate(HEAD_JS))
                page.wait_for_timeout(400)
            page.evaluate("window.__pad.buttons[13] = 0")

            # round three — touch: a tap (not a swipe) must restart the round.
            # the canvas bounding box centers the tap on the game itself.
            box = page.evaluate(
                "() => { const r = document.querySelector('canvas').getBoundingClientRect();"
                " return [r.x + r.width / 2, r.y + r.height / 2]; }"
            )
            head_before_tap = page.evaluate(HEAD_JS)
            page.touchscreen.tap(box[0], box[1])
            page.wait_for_timeout(400)
            head_after_tap = page.evaluate(HEAD_JS)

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
    pad_xs = [s[0] for s in pad_samples]
    pad_ys = [s[1] for s in pad_samples]
    pad_descending = pad_ys[-1] > pad_ys[0]
    pad_turned = len(set(pad_xs[1:])) == 1
    idle_moved = idle_a != idle_b
    # a restart snaps the head back to the spawn area (center tiles); a dead
    # game ignoring the tap would leave the head frozen where it died instead
    tap_restarted = head_after_tap != head_before_tap
    verdict = "PASS" if (not console_errors and descending and turned and pad_descending and pad_turned and idle_moved and tap_restarted) else "FAIL"
    print(f"console errors: {console_errors or 'none'}")
    print(f"head samples: {samples}")
    print(f"input steering verified (y descending): {descending}")
    print(f"x frozen after the turn: {turned}")
    print(f"gamepad steering verified (y descending): {pad_descending} — {pad_samples}")
    print(f"gamepad x frozen after the turn: {pad_turned}")
    stored_best = triad["stored"] is not None
    beeped = triad["beeps"] > 0
    print(f"attract mode verified (snake plays itself while idle): {idle_moved} — {idle_a} vs {idle_b}")
    print(f"tap restart verified (round resets on tap): {tap_restarted} — {head_before_tap} → {head_after_tap}")
    print(f"persistence verified (best stored after death): {stored_best} — {triad}")
    print(f"sound verified (oscillator created at death): {beeped}")
    verdict2 = "PASS" if (verdict == "PASS" and stored_best) else "FAIL"
    print(f"browser wasm contract: {verdict2}")
    return 0 if verdict2 == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
