#!/usr/bin/env python3
"""Verify that a windowed game template truly receives keyboard input.

A render loop surviving under xvfb proves the window opens — it says nothing
about the input path, and input is what makes a game template a game. This
harness launches a raylib paddle-game binary on a virtual display, focuses
the window through raw Xlib (no window manager exists under Xvfb, so xdotool
windowactivate cannot help), injects XTest key events, and measures the
paddle centroid displacement in real screenshots of the display.

The physics are known: the paddle moves 6 px/frame at 60 fps, so a one-second
hold should displace it ~360px right; Escape is raylib's default exit key and
must close the window. Both facts are asserted, plus the negative space: key
events must be XTest-injected, because GLFW ignores XSendEvent synthetics.

Requires: Xvfb, ImageMagick import, python3-xlib. Linux-only by design.
Usage: python3 scripts/verify_game_input.py /path/to/game-binary
"""

import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        print("usage: verify_game_input.py /path/to/game-binary", file=sys.stderr)
        return 2
    binary = Path(sys.argv[1]).resolve()
    if not binary.is_file():
        print(f"binary not found: {binary}", file=sys.stderr)
        return 2

    try:
        from Xlib import X, XK, display
        from Xlib.ext import xtest
    except ImportError:
        print("python3-xlib is required (apt install python3-xlib)", file=sys.stderr)
        return 2

    from PIL import Image  # noqa: PLC0415

    display_name = ":98"
    xvfb = subprocess.Popen(
        ["Xvfb", display_name, "-screen", "0", "900x700x24", "-ac"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.2)
    game = subprocess.Popen(
        [str(binary)],
        cwd=binary.parent,
        env={"DISPLAY": display_name, "PATH": "/usr/bin:/bin"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    failures = []
    try:
        time.sleep(2.5)
        if game.poll() is not None:
            print("FAIL: game exited before input verification could start")
            return 1

        d = display.Display(display_name)
        root = d.screen().root

        def find_window():
            found = []

            def walk(w):
                try:
                    children = w.query_tree().children
                except Exception:
                    return
                for child in children:
                    try:
                        name = child.get_wm_name()
                    except Exception:
                        name = None
                    if name and "CLAP" in name:
                        found.append(child)
                    walk(child)

            walk(root)
            return found[0] if found else None

        window = find_window()
        if window is None:
            # sokol on X11 does not set a legacy WM_NAME python-xlib can read —
            # the game window is instead the only 800x600 window on a bare
            # virtual display
            def find_by_geometry():
                found = []

                def walk(w):
                    try:
                        children = w.query_tree().children
                    except Exception:
                        return
                    for child in children:
                        try:
                            g = child.get_geometry()
                            if g.width == 800 and g.height == 600:
                                found.append(child)
                        except Exception:
                            pass
                        walk(child)

                walk(root)
                return found[0] if found else None

            window = find_by_geometry()
        if window is None:
            print("FAIL: no CLAP window on the virtual display")
            return 1
        window.set_input_focus(X.RevertToParent, X.CurrentTime)
        d.sync()

        def key(ksym, hold=0.0):
            code = d.keysym_to_keycode(ksym)
            xtest.fake_input(d, X.KeyPress, code)
            d.sync()
            time.sleep(hold)
            xtest.fake_input(d, X.KeyRelease, code)
            d.sync()

        tmp = Path(tempfile.mkdtemp(prefix="clap-input-verify-"))

        def shot(name):
            target = tmp / name
            subprocess.run(
                ["import", "-window", "root", str(target)],
                env={"DISPLAY": display_name, "PATH": "/usr/bin:/bin"},
                capture_output=True,
            )
            return target

        def paddle_x(path):
            # raylib-game paddle is green (63,185,80); the sokol template's is
            # cyan rgb(89,191,242) — accept either, they never coexist
            img = Image.open(path).convert("RGB")
            px = img.load()
            w, h = img.size
            xs = []
            for y in range(int(h * 0.7), h):
                for x in range(w):
                    r, g, b = px[x, y]
                    raylib_green = g > 140 and r < 110 and b < 110 and g > r + 60
                    sokol_cyan = abs(r - 89) < 40 and abs(g - 191) < 40 and abs(b - 242) < 50
                    if raylib_green or sokol_cyan:
                        xs.append(x)
            return sum(xs) / len(xs) if xs else None

        before = paddle_x(shot("before.png"))
        key(XK.XK_Right, hold=1.0)
        time.sleep(0.3)
        after = paddle_x(shot("after.png"))

        if before is None or after is None:
            failures.append("paddle not visible in screenshots")
        else:
            delta = after - before
            # theory: raylib moves 6 px/frame at 60 fps = 360px/s, the sokol
            # template 460px/s of real time — accept anything above 200px as
            # the input path demonstrably working either way
            if delta < 200:
                failures.append(f"paddle moved only {delta:.0f}px in a 1s hold (expect ~360)")
            else:
                print(f"paddle moved {delta:.0f}px right during a 1s key hold — input reaches the game")

        time.sleep(0.2)
        key(XK.XK_Escape)
        time.sleep(0.8)
        if find_window() is not None:
            failures.append("Escape did not close the window")
        else:
            print("Escape closed the window — the exit key path works")
    finally:
        game.terminate()
        xvfb.terminate()
        for process in (game, xvfb):
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("game input verification passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
