"""Record real CLAP terminal sessions as animated GIFs.

The recorder drives a real bash shell in a pty, captures the terminal state
with pyte (accurate ANSI colors), and renders frames with PIL. Demos are
scenario functions that receive a Driver; everything shown is the real
product running, not mocked output.

Usage: python scripts/record_demo.py [scenario ...] --output docs/public/assets
"""

import os
import shutil
import sys
import time
from pathlib import Path

import pexpect
import pyte
import subprocess
from PIL import Image, ImageDraw, ImageFont

COLS = 96
ROWS = 26
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
FONT_SIZE = 15
CELL_W = 9
CELL_H = 19
PAD = 10
TITLE_H = 28
FPS = 12

ANSI_COLORS = {
    "black": (60, 64, 72), "red": (224, 108, 117), "green": (152, 195, 121),
    "yellow": (229, 192, 123), "blue": (97, 175, 239), "magenta": (198, 120, 221),
    "cyan": (86, 182, 194), "white": (171, 178, 191),
    "default": (171, 178, 191),
}
BRIGHT = {
    "black": (92, 99, 112), "red": (224, 108, 117), "green": (152, 195, 121),
    "yellow": (229, 192, 123), "blue": (97, 175, 239), "magenta": (198, 120, 221),
    "cyan": (86, 182, 194), "white": (255, 255, 255),
}
BG_COLOR = (24, 26, 32)
TITLE_BG = (36, 39, 48)


class Driver:
    def __init__(self, shell, screen, stream):
        self.shell = shell
        self.screen = screen
        self.stream = stream
        self.frames = []  # (timestamp, screen_copy)
        self.started = time.monotonic()
        self._last_snapshot = 0.0

    def pump(self, duration=0.0):
        """Read pty output for up to `duration` seconds, snapshotting at FPS."""
        end = time.monotonic() + duration
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            try:
                data = self.shell.read_nonblocking(size=4096, timeout=min(0.05, max(remaining, 0.01)))
                self.stream.feed(data)
            except pexpect.TIMEOUT:
                pass
            except pexpect.EOF:
                break
            now = time.monotonic()
            if now - self._last_snapshot >= 1.0 / FPS:
                self._snapshot(now)

    def _snapshot(self, now=None):
        now = time.monotonic() if now is None else now
        buffer_copy = {}
        for row, line in self.screen.buffer.items():
            buffer_copy[row] = dict(line)
        self.frames.append((now - self.started, (dict(buffer_copy), self.screen.cursor.x, self.screen.cursor.y)))
        self._last_snapshot = now

    def type_cmd(self, cmd, char_delay=0.045, settle=0.5):
        for ch in cmd:
            self.shell.send(ch)
            self.pump(char_delay)
        self.shell.send("\r")
        self.pump(settle)

    def wait(self, seconds):
        self.pump(seconds)

    def wait_text(self, needle, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.pump(0.3)
            if needle in "\n".join("".join(r) for r in self.screen.display):
                self.pump(0.4)
                return True
        screen_text = "\n".join("".join(r) for r in self.screen.display)
        raise TimeoutError(f"timed out waiting for {needle!r}; screen was:\n{screen_text[-1200:]}")

    def write_file(self, path, content):
        Path(path).write_text(content)

    def finish(self, tail=1.2):
        self.pump(tail)
        self._snapshot()


def new_session(cols=COLS, rows=ROWS, cwd=None):
    screen = pyte.Screen(cols, rows)
    stream = pyte.Stream(screen)
    env = dict(os.environ)
    env["TERM"] = "xterm-256color"
    env["PS1"] = ""
    # interactive bash re-sourced from scratch can lose ambient tool paths;
    # pin the ones demos rely on explicitly.
    extra = [p for p in ("/tmp/venv-clap/bin", "/home/ubuntu/.local/node24/bin") if Path(p).is_dir()]
    env["PATH"] = ":".join(extra) + ":" + env.get("PATH", "")
    shell = pexpect.spawn(
        "/bin/bash", ["--norc", "-i"],
        dimensions=(rows, cols), cwd=cwd, env=env, encoding="utf-8", codec_errors="replace",
    )
    shell.sendline("export PS1='$ '")
    time.sleep(0.3)
    shell.sendline("clear")
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        try:
            data = shell.read_nonblocking(size=4096, timeout=0.2)
            stream.feed(data)
        except (pexpect.TIMEOUT, pexpect.EOF):
            pass
    return shell, screen, stream


def render_gif(frames, out_path, cursor=True):
    font = ImageFont.truetype(FONT_PATH, FONT_SIZE)
    try:
        font_bold = ImageFont.truetype(FONT_BOLD_PATH, FONT_SIZE)
    except OSError:
        font_bold = font
    img_w = COLS * CELL_W + PAD * 2
    img_h = ROWS * CELL_H + PAD * 2 + TITLE_H
    images = []
    durations = []
    for i, (ts, display) in enumerate(frames):
        img = Image.new("RGB", (img_w, img_h), BG_COLOR)
        draw = ImageDraw.Draw(img)
        # window chrome
        draw.rectangle([0, 0, img_w, TITLE_H], fill=TITLE_BG)
        for j, color in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            cx = 18 + j * 20
            draw.ellipse([cx - 6, TITLE_H // 2 - 6, cx + 6, TITLE_H // 2 + 6], fill=color)
        draw.text((img_w // 2 - 30, TITLE_H // 2 - 8), "clap", font=font, fill=(120, 126, 140))
        y = TITLE_H + PAD
        buffer, cur_x, cur_y = display
        for row in range(ROWS):
            line = buffer.get(row, {})
            x = PAD
            for col in range(COLS):
                char = line.get(col)
                if char is not None:
                    bg = char.bg if char.bg != "default" else None
                    if bg and bg in ANSI_COLORS:
                        draw.rectangle([x, y, x + CELL_W, y + CELL_H], fill=ANSI_COLORS[bg])
                    if char.data != " ":
                        fg = char.fg if char.fg != "default" else "white"
                        bold = char.bold
                        palette = BRIGHT if bold else ANSI_COLORS
                        color = palette.get(fg, ANSI_COLORS["white"])
                        use_font = font_bold if bold and font_bold else font
                        draw.text((x, y), char.data, font=use_font, fill=color)
                x += CELL_W
            y += CELL_H
        if cursor:
            cx = PAD + cur_x * CELL_W
            cy = TITLE_H + PAD + cur_y * CELL_H
            draw.rectangle([cx, cy + CELL_H - 3, cx + CELL_W, cy + CELL_H - 1], fill=(120, 126, 140))
        images.append(img)
        if i + 1 < len(frames):
            # montage: compress long silent spans (compilation idle) so demos
            # stay snappy while every visible frame remains a real recording
            durations.append(min(max(int((frames[i + 1][0] - ts) * 1000), 30), 2500))
        else:
            durations.append(1400)
    # dedupe consecutive identical frames
    deduped = [images[0]]
    dd = [durations[0]]
    for i in range(1, len(images)):
        if images[i].tobytes() == deduped[-1].tobytes():
            dd[-1] += durations[i]
        else:
            deduped.append(images[i])
            dd.append(durations[i])
    deduped[0].save(
        out_path, save_all=True, append_images=deduped[1:],
        duration=dd, loop=0, optimize=True,
    )
    mp4_path = Path(out_path).with_suffix(".mp4")
    # GIF quantization collapses saturated ANSI colors out of long recordings
    # (the adaptive palette is dominated by grayscale terminal text); the mp4
    # is rendered straight from the RGB frames and keeps every color exact.
    fps = 12
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{img_w}x{img_h}", "-r", str(fps),
         "-i", "pipe:0",
         "-movflags", "faststart", "-pix_fmt", "yuv420p",
         "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", str(mp4_path)],
        stdin=subprocess.PIPE,
    )
    for img, dur in zip(deduped, dd):
        repeats = max(1, round(dur / (1000 / fps)))
        blob = img.tobytes()
        for _ in range(repeats):
            proc.stdin.write(blob)
    proc.stdin.close()
    proc.wait()
    return len(deduped)


def scenario_quickstart(d, work):
    d.type_cmd("pip install clap-compiler", settle=0.8)
    d.wait(1.2)
    d.type_cmd("clear", settle=0.4)
    d.shell.sendline("clap init hello && cd hello")
    d.wait_text("clap.toml", 20)
    d.wait(0.6)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text("Hello from CLAP", 120)
    d.finish(1.5)


def scenario_doctest(d, work):
    test = work / "test_math.cpp"
    test.write_text(
        "#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN\n"
        "#include <doctest/doctest.h>\n\n"
        'TEST_CASE("addition") {\n'
        "    CHECK(2 + 2 == 4);\n"
        "    CHECK(1 + 1 == 2);\n"
        "}\n"
    )
    d.type_cmd("cat test_math.cpp", settle=0.8)
    d.wait(1.6)
    d.type_cmd("clap run test_math.cpp", settle=1.0)
    d.wait_text("Status: SUCCESS", 180)
    d.finish(1.8)






def scenario_firstfail(d, work):
    broken = work / "main.c"
    broken.write_text(
        "#include <stdio.h>\n"
        "int main(void) {\n"
        '    printf("hello world")\n'
        "    return 0;\n"
        "}\n"
    )
    d.type_cmd("cat main.c", settle=0.8)
    d.wait(1.6)
    d.type_cmd("clap build main.c", settle=1.0)
    d.wait_text("error: expected ';' after expression", 120)
    d.wait(2.2)
    d.type_cmd("cat >> clap.toml <<'EOF'\nsources = [\"src/map.c\"]\nEOF", settle=1.0)
    d.type_cmd("tail -2 clap.toml", settle=0.8)
    d.wait(0.8)
    d.shell.sendline("clear")
    d.wait(0.4)
    d.type_cmd("clap run main.c", settle=1.0)
    d.wait_text("hello world", 60)
    d.finish(1.5)


def scenario_vendor(d, work):
    test = work / "main.cpp"
    test.write_text(
        "#include <nlohmann/json.hpp>\n"
        "#include <iostream>\n"
        "int main() {\n"
        '    nlohmann::json j = {{"answer", 42}};\n'
        '    std::cout << "json answer: " << j["answer"] << "\\n";\n'
        "}\n"
    )
    d.type_cmd("cat main.cpp", settle=0.8)
    d.wait(1.2)
    d.type_cmd("clap vendor https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz --sha256 d6c65aca6b1ed68e7a182f4757257b107ae403032760ed6ef121c9d55e81757d", settle=1.4)
    d.wait_text("vendored 53 files", 90)
    d.wait(0.8)
    d.type_cmd("clap run main.cpp -I vendor/json/single_include", settle=1.0)
    d.wait_text("json answer: 42", 240)
    d.finish(1.6)



def scenario_dist(d, work):
    d.type_cmd("clap init hello && cd hello", settle=1.0)
    d.wait_text("clap.toml", 20)
    d.wait(0.6)
    d.shell.sendline("clear")
    d.wait(0.4)
    d.type_cmd("clap dist", settle=1.0)
    d.wait_text("checksums:", 300)
    d.wait(1.0)
    d.type_cmd("ls dist/ && cat dist/checksums.txt", settle=1.0)
    d.wait(2.4)
    d.finish(1.8)

def scenario_update(d, work):
    d.type_cmd("clap init demo && cd demo", settle=1.0)
    d.wait_text("clap.toml", 20)
    d.shell.sendline("clear")
    d.wait(0.4)
    d.type_cmd("clap add cjson", settle=1.0)
    d.wait_text("vendored", 240)
    d.wait(0.8)
    # age the pin deliberately, like a project written a year ago
    d.type_cmd("sed -i 's/v1.7.18/v1.7.15/' clap.toml && grep url clap.toml", settle=1.0)
    d.wait(1.2)
    d.shell.sendline("clear")
    d.wait(0.4)
    d.type_cmd("clap update", settle=1.0)
    d.wait_text("--apply", 30)
    d.wait(1.6)
    d.type_cmd("clap update --apply", settle=1.0)
    d.wait_text("in sync", 240)
    d.wait(1.0)
    d.type_cmd("grep url clap.toml", settle=1.0)
    d.wait(2.2)
    d.finish(1.8)


def scenario_sqlite(d, work):
    import zipfile
    import urllib.request

    archive = work / "sqlite-amalgamation.zip"
    urllib.request.urlretrieve(
        "https://www.sqlite.org/2025/sqlite-amalgamation-3500400.zip", archive
    )
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(work)
    d.type_cmd("ls sqlite-amalgamation-3500400/", settle=0.8)
    d.wait(1.2)
    d.type_cmd("clap build sqlite-amalgamation-3500400/sqlite3.c sqlite-amalgamation-3500400/shell.c -o sqlite3 --profile release", settle=1.2)
    d.wait_text("Built", 600)
    d.wait(1.0)
    d.type_cmd("echo 'CREATE TABLE t(x); INSERT INTO t VALUES (42); SELECT * FROM t;' | ./sqlite3 test.db", settle=1.0)
    d.wait_text("42", 30)
    d.wait(1.2)
    d.type_cmd("./sqlite3 --version", settle=0.8)
    d.wait(2.2)
    d.finish(1.6)


def scenario_lua_adopt(d, work):
    import tarfile
    import urllib.request

    archive = work / "lua-5.4.7.tar.gz"
    urllib.request.urlretrieve("https://www.lua.org/ftp/lua-5.4.7.tar.gz", archive)
    with tarfile.open(archive) as tf:
        tf.extractall(work)
    d.type_cmd("cd lua-5.4.7 && ls src/*.c | wc -l", settle=1.0)
    d.wait(1.4)
    d.type_cmd("clap init --adopt .", settle=1.0)
    d.wait_text("Review the list", 30)
    d.wait(1.8)
    d.shell.sendline("clear")
    d.wait(0.4)
    d.type_cmd("clap build", settle=1.2)
    d.wait_text("Built", 600)
    d.wait(1.0)
    d.type_cmd("""./lua-5.4.7 -e "print('hello from lua', 2^10, string.format('%.3f', math.pi))" """, settle=1.0)
    d.wait_text("hello from lua", 30)
    d.wait(1.4)
    d.type_cmd("./lua-5.4.7 -v", settle=0.8)
    d.wait(2.2)
    d.finish(1.8)


def scenario_sqlite_adopt(d, work):
    import urllib.request
    import zipfile

    archive = work / "sqlite.zip"
    urllib.request.urlretrieve("https://www.sqlite.org/2025/sqlite-amalgamation-3510100.zip", archive)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(work)
    archive.unlink()
    d.type_cmd("cd sqlite-amalgamation-3510100 && wc -l sqlite3.c | awk '{print $1}'", settle=1.2)
    d.wait(1.4)
    d.type_cmd("clap init --adopt .", settle=1.0)
    d.wait_text("Review the list", 30)
    d.wait(1.8)
    d.type_cmd("clap build", settle=1.2)
    d.wait_text("Built", 600)
    d.wait(1.2)
    d.type_cmd("echo \"SELECT sqlite_version(); CREATE TABLE t(x); INSERT INTO t VALUES (42); SELECT x*2 FROM t;\" | ./sqlite-amalgamation-3510100", settle=1.0)
    d.wait_text("84", 30)
    d.wait(2.0)
    d.finish(1.8)


def scenario_zstd_adopt(d, work):
    """Assembly-bearing tree: zstd adopts, builds, compresses."""
    import tarfile
    import urllib.request

    archive = work / "zstd.tar.gz"
    urllib.request.urlretrieve(
        "https://github.com/facebook/zstd/archive/refs/tags/v1.5.7.tar.gz", archive
    )
    with tarfile.open(archive) as tf:
        tf.extractall(work)
    archive.unlink()
    d.type_cmd("cd zstd-1.5.7 && clap init --adopt .", settle=1.0)
    d.wait_text("Review the list", 30)
    d.wait(1.6)
    d.type_cmd("echo 'exclude_sources = [\"zlibWrapper/*.c\"]' >> clap.toml", settle=0.8)
    d.wait(1.2)
    d.type_cmd("clap build", settle=1.2)
    d.wait_text("Built", 600)
    d.wait(1.2)
    d.type_cmd("cat lib/common/*.c lib/compress/*.c > big.bin && ./zstd-1.5.7 big.bin 2>&1 | tr '\\r' '\\n' | tail -1", settle=1.0)
    d.wait_text("KiB", 30)
    d.wait(1.0)
    d.type_cmd("./zstd-1.5.7 -q -d -f big.bin.zst -o out.bin 2>/dev/null; cmp big.bin out.bin && echo identical", settle=1.0)
    d.wait_text("identical", 20)
    d.wait(1.4)
    d.type_cmd("./zstd-1.5.7 --version | head -1", settle=0.8)
    d.wait_text("Zstandard", 15)
    d.wait(2.0)
    d.finish(1.8)


def scenario_lz4_adopt(d, work):
    """Multi-directory adoption: lz4 lib/ + programs/, includes derived."""
    import tarfile
    import urllib.request

    archive = work / "lz4.tar.gz"
    urllib.request.urlretrieve(
        "https://github.com/lz4/lz4/archive/refs/tags/v1.10.0.tar.gz", archive
    )
    with tarfile.open(archive) as tf:
        tf.extractall(work)
    archive.unlink()
    d.type_cmd("cd lz4-1.10.0 && ls", settle=1.0)
    d.wait(1.6)
    d.type_cmd("clap init --adopt .", settle=1.0)
    d.wait_text("Review the list", 30)
    d.wait(1.6)
    d.type_cmd("grep includes clap.toml", settle=0.8)
    d.wait(1.6)
    d.type_cmd("clap build", settle=1.2)
    d.wait_text("Built", 600)
    d.wait(1.2)
    d.type_cmd("cat lib/*.c > bigfile.bin && ./lz4-1.10.0 -f bigfile.bin bigfile.lz4 2>&1 | tr '\\r' '\\n' | tail -1", settle=1.0)
    d.wait_text("35.", 30)
    d.wait(1.0)
    d.type_cmd("./lz4-1.10.0 -f -d bigfile.lz4 out.bin >/dev/null 2>&1; cmp bigfile.bin out.bin && echo identical", settle=1.0)
    d.wait_text("identical", 20)
    d.wait(2.0)
    d.finish(1.8)


def scenario_tdd(d, work):
    d.type_cmd("clap init calc --template greatest && cd calc", settle=1.2)
    d.type_cmd("clap sync", settle=0.8)
    d.wait(1.5)
    d.type_cmd("clap test", settle=0.8)
    d.wait_text("1 passed", 240)
    d.type_cmd("sed -i 's/21 \\* 2/21 * 3/' tests/test_arithmetic.c && cat tests/test_arithmetic.c | grep ASSERT", settle=1.0)
    d.type_cmd("clap test", settle=0.8)
    d.wait_text("failed", 240)
    d.wait(1.2)
    d.type_cmd("sed -i 's/21 \\* 3/21 * 2/' tests/test_arithmetic.c", settle=0.6)
    d.type_cmd("clap test", settle=0.8)
    d.wait_text("1 passed", 240)
    d.finish(1.8)


def scenario_init_ci(d, work):
    d.type_cmd("clap init --template doctest --ci myapp", settle=1.0)
    d.wait(1.6)
    d.type_cmd("cat myapp/.github/workflows/ci.yml", settle=0.8)
    d.wait(3.0)
    d.type_cmd("cd myapp && clap sync && clap test", settle=1.0)
    d.wait_text("passed", 240)
    d.wait(1.6)
    d.finish(1.4)


def scenario_matrix(d, work):
    (work / "main.c").write_text('#include <stdio.h>\nint main(void){puts("hello");return 0;}\n')
    d.type_cmd("cat main.c", settle=0.8)
    d.wait(1.2)
    d.type_cmd("clap build main.c --profile windows-x86_64 --profile macos-arm64 --profile linux-arm64", settle=1.2)
    d.wait_text("linux-arm64", 240)
    d.wait_text("Built", 240)
    d.wait(1.0)
    d.type_cmd("file main-windows-x86_64.exe main-macos-arm64 main-linux-arm64", settle=0.8)
    d.wait(2.6)
    d.finish(1.6)

def scenario_coverage(d, work):
    test = work / "test_math.c"
    test.write_text(
        "#include <stdio.h>\n"
        "static int add(int a, int b) { return a + b; }\n"
        "static int sub(int a, int b) { return a - b; }\n"
        "static int mul(int a, int b) { return a * b; }\n"
        "int main(void) {\n"
        '    if (add(2,2) != 4) return 1;\n'
        '    if (sub(5,3) != 2) return 1;\n'
        '    puts("Status: SUCCESS");\n'
        "    return 0;\n"
        "}\n"
    )
    d.type_cmd("cat test_math.c", settle=0.8)
    d.wait(1.4)
    d.type_cmd("clap test test_math.c --system --coverage --coverage-report coverage", settle=1.2)
    d.wait_text("Coverage report written", 180)
    d.wait(0.8)
    d.type_cmd("cat coverage/summary.txt", settle=0.8)
    d.wait(2.4)
    d.finish(1.6)

def scenario_ubsan(d, work):
    bug = work / "ub.c"
    bug.write_text(
        "#include <stdio.h>\n"
        "int main(void) {\n"
        "    int values[3] = {10, 20, 30};\n"
        "    int index = 3;\n"
        '    printf("value: %d\\n", values[index]);\n'
        "    return 0;\n"
        "}\n"
    )
    d.type_cmd("cat ub.c", settle=0.8)
    d.wait(1.4)
    d.type_cmd("clap run ub.c --profile release", settle=1.0)
    d.wait_text("value:", 120)
    d.wait(1.2)
    d.type_cmd("clap run ub.c --profile release --sanitize undefined", settle=1.0)
    d.wait_text("index", 120)
    d.wait(1.6)
    d.finish(1.6)

def scenario_static(d, work):
    """Static Linux binaries: one command, zero runtime dependencies."""
    (work / "main.c").write_text('#include <stdio.h>\nint main(void){puts("static hello");return 0;}\n')
    d.type_cmd("clap build main.c --profile linux-x86_64-musl -o app-static", settle=0.8)
    d.wait_text("Built", 120)
    d.wait(0.6)
    d.type_cmd("file app-static | cut -c1-70", settle=0.8)
    d.wait(2.0)
    d.type_cmd("ldd app-static 2>&1 | head -1", settle=0.8)
    d.wait(2.0)
    d.type_cmd("./app-static", settle=0.8)
    d.wait_text("static hello", 30)
    d.finish(1.8)


def scenario_sync(d, work):
    """Declarative dependencies: clap.toml pin, clap sync, zero-flag build."""
    (work / "clap.toml").write_text(
        '[project]\nname = "syncdemo"\nsources = ["test_math.cpp"]\n\n'
        "[dependencies.doctest]\n"
        'url = "https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h"\n'
        'sha256 = "44faa038e9c3f9728efbda143748d01124ea0a27f4bf78f35a15d8fab2e039fb"\n'
    )
    (work / "test_math.cpp").write_text(
        "#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN\n"
        "#include <doctest.h>\n"
        "TEST_CASE(\"addition\") { CHECK(2 + 2 == 4); }\n"
    )
    d.type_cmd("cat clap.toml", settle=0.8)
    d.wait(2.2)
    d.type_cmd("clap sync", settle=1.0)
    d.wait_text("in sync", 90)
    d.wait(0.8)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text("Status: SUCCESS", 120)
    d.finish(1.6)


def scenario_add(d, work):
    """0.55.0 story: adopt an existing file, curated clap add, zero-flag build."""
    (work / "main.c").write_text(
        "#include <stdio.h>\n"
        "#include <cJSON.h>\n"
        "int main(void) {\n"
        "    cJSON *root = cJSON_CreateObject();\n"
        "    cJSON_AddNumberToObject(root, \"answer\", 42);\n"
        "    char *out = cJSON_PrintUnformatted(root);\n"
        "    printf(\"%s\\n\", out);\n"
        "    cJSON_free(out);\n"
        "    cJSON_Delete(root);\n"
        "    return 0;\n"
        "}\n"
    )
    d.type_cmd("cat main.c | head -5", settle=0.8)
    d.wait(2.0)
    d.type_cmd("clap init --adopt .", settle=0.8)
    d.wait_text("adopting", 30)
    d.wait(0.8)
    d.type_cmd("clap add cjson", settle=1.0)
    d.wait_text("in sync", 90)
    d.wait(0.8)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text('{"answer":42}', 120)
    d.finish(1.6)


def scenario_lifecycle(d, work):
    """Full dependency lifecycle: discover, add, build, remove."""
    (work / "main.c").write_text(
        "#include <stdio.h>\n"
        "#include <cJSON.h>\n"
        "int main(void) {\n"
        "    cJSON *root = cJSON_CreateObject();\n"
        "    cJSON_AddNumberToObject(root, \"answer\", 42);\n"
        "    char *out = cJSON_PrintUnformatted(root);\n"
        "    printf(\"%s\\n\", out);\n"
        "    cJSON_free(out);\n"
        "    cJSON_Delete(root);\n"
        "    return 0;\n"
        "}\n"
    )
    d.type_cmd("clap init --adopt .", settle=0.8)
    d.wait_text("adopting", 30)
    d.wait(0.6)
    d.type_cmd("clap add", settle=0.8)
    # the registry outgrew the viewport — pins scroll off the top; wait on the footer line
    d.wait_text("pins just as easily", 15)
    d.wait(1.2)
    d.type_cmd("clap add cjson", settle=1.0)
    d.wait_text("in sync", 90)
    d.wait(0.6)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text('{"answer":42}', 120)
    d.wait(0.8)
    d.type_cmd("clap remove cjson", settle=0.8)
    d.wait_text("removed", 15)
    d.wait(0.6)
    d.type_cmd("cat clap.toml", settle=0.8)
    d.wait(1.6)
    d.finish(1.2)


def scenario_compiled_deps(d, work):
    """Compiled dependencies: cJSON compiles into the project with zero flags."""
    (work / "clap.toml").write_text(
        '[project]\nname = "cjsondemo"\nsources = ["main.cpp"]\n\n'
        "[dependencies.cjson]\n"
        'url = "https://github.com/DaveGamble/cJSON/archive/refs/tags/v1.7.18.tar.gz"\n'
        'sha256 = "3aa806844a03442c00769b83e99970be70fbef03735ff898f4811dd03b9f5ee5"\n'
        'sources = ["cJSON.c"]\n'
    )
    (work / "main.cpp").write_text(
        "#include <cstdio>\n#include <cJSON.h>\n"
        "int main() {\n"
        "    cJSON* obj = cJSON_CreateObject();\n"
        "    cJSON_AddNumberToObject(obj, \"answer\", 42);\n"
        '    char* out = cJSON_PrintUnformatted(obj);\n'
        '    std::printf("%s\\n", out);\n'
        "    cJSON_free(out);\n    cJSON_Delete(obj);\n    return 0;\n}\n"
    )
    d.type_cmd("cat clap.toml", settle=0.8)
    d.wait(2.4)
    d.type_cmd("clap sync", settle=1.0)
    d.wait_text("in sync", 120)
    d.wait(0.8)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text('{"answer":42}', 180)
    d.finish(1.6)


def scenario_cross(d, work):
    (work / "main.c").write_text('#include <stdio.h>\nint main(void){puts("cross");return 0;}\n')
    d.type_cmd("clap build main.c --profile windows-x86_64", settle=0.8)
    d.wait_text("windows-x86_64", 120)
    d.wait(0.8)
    d.type_cmd("clap build main.c --profile macos-arm64", settle=0.8)
    d.wait_text("macos-arm64", 120)
    d.wait(0.8)
    d.type_cmd("file main-windows-x86_64.exe main-macos-arm64 | cut -c1-72", settle=0.8)
    d.wait(2.2)
    d.finish(1.5)


def scenario_shorthand(d, work):
    """GitHub shorthand: clap add owner/repo pins any repository, commit-exact."""
    d.type_cmd("clap init", settle=0.8)
    d.wait(1.6)
    d.type_cmd("clap add rxi/map", settle=1.0)
    d.wait_text("pinning that exact snapshot", 60)
    d.wait_text("not covered by the pin", 60)
    d.wait(1.2)
    (work / "main.c").write_text(
        '#include <map.h>\n'
        '#include <stdio.h>\n'
        'int main(void) {\n'
        '    map_int_t m;\n'
        '    map_init(&m);\n'
        '    map_set(&m, "answer", 42);\n'
        '    int *v = map_get(&m, "answer");\n'
        '    printf("answer=%d\\n", v ? *v : -1);\n'
        '    map_deinit(&m);\n'
        '    return 0;\n'
        '}\n'
    )
    d.type_cmd("cat > main.c <<'EOF'\n#include <map.h>\n#include <stdio.h>\nint main(void) {\n    map_int_t m;\n    map_init(&m);\n    map_set(&m, \"answer\", 42);\n    int *v = map_get(&m, \"answer\");\n    printf(\"answer=%d\\n\", v ? *v : -1);\n    map_deinit(&m);\n    return 0;\n}\nEOF", settle=1.0)
    d.wait(1.4)
    d.type_cmd("echo 'sources = [\"src/map.c\"]' >> clap.toml; tail -2 clap.toml", settle=1.0)
    d.wait(1.4)
    d.type_cmd("clap run .", settle=1.0)
    d.wait_text("answer=42", 180)
    d.finish(1.8)


def scenario_mongoose(d, work):
    """Networking: clap add mongoose, then a real HTTP server answers curl."""
    d.type_cmd("clap init", settle=0.8)
    d.wait(1.6)
    d.type_cmd("clap add mongoose", settle=1.0)
    d.wait_text("use it in your code", 60)
    d.wait(1.2)
    server_lines = (
        "#include <mongoose.h>\n"
        "#include <stdio.h>\n"
        "static void fn(struct mg_connection *c, int ev, void *ev_data, void *fn_data) {\n"
        "    if (ev == MG_EV_HTTP_MSG) {\n"
        "        mg_http_reply(c, 200, \"\", \"served by clap\\n\");\n"
        "    }\n"
        "}\n"
        "int main(void) {\n"
        "    struct mg_mgr mgr;\n"
        "    mg_mgr_init(&mgr);\n"
        "    mg_http_listen(&mgr, \"http://127.0.0.1:8080\", fn, NULL);\n"
        "    printf(\"listening on :8080\\n\");\n"
        "    for (;;) mg_mgr_poll(&mgr, 1000);\n"
        "    return 0;\n"
        "}\n"
    )
    (work / "main.c").write_text(server_lines)
    d.type_cmd("cat > main.c <<'EOF'\n" + server_lines + "EOF", settle=1.0)
    d.wait(1.4)
    d.type_cmd("clap build .", settle=1.0)
    d.wait_text("Built", 180)
    d.wait(1.2)
    d.type_cmd("./mongoose & sleep 2; curl -s http://127.0.0.1:8080/; kill %1", settle=1.0)
    d.wait_text("served by clap", 60)
    d.finish(1.8)


def scenario_zip(d, work):
    """Compression utility: clap add zip, then a tiny archiver round-trips a file."""
    d.type_cmd("clap init", settle=0.8)
    d.wait(1.6)
    d.type_cmd("clap add zip", settle=1.0)
    d.wait_text("use it in your code", 60)
    d.wait(1.2)
    prog = (
        "#include <zip.h>\n"
        "#include <stdio.h>\n"
        "#include <string.h>\n"
        "int main(void) {\n"
        "    struct zip_t *z = zip_open(\"notes.zip\", ZIP_DEFAULT_COMPRESSION_LEVEL, 'w');\n"
        "    zip_entry_open(z, \"note.txt\");\n"
        "    zip_entry_write(z, \"packed by clap\", 14);\n"
        "    zip_entry_close(z);\n"
        "    zip_close(z);\n"
        "    z = zip_open(\"notes.zip\", 0, 'r');\n"
        "    zip_entry_open(z, \"note.txt\");\n"
        "    char buf[32] = {0};\n"
        "    zip_entry_noallocread(z, buf, 14);\n"
        "    zip_entry_close(z);\n"
        "    zip_close(z);\n"
        "    printf(\"read back: %s\\n\", buf);\n"
        "    return strcmp(buf, \"packed by clap\") == 0 ? 0 : 1;\n"
        "}\n"
    )
    (work / "main.c").write_text(prog)
    d.type_cmd("cat > main.c <<'EOF'\n" + prog + "EOF", settle=1.0)
    d.wait(1.4)
    d.type_cmd("clap build .", settle=1.0)
    d.wait_text("Built", 180)
    d.wait(1.2)
    d.type_cmd("./zip && ls -la notes.zip", settle=1.0)
    d.wait_text("read back: packed by clap", 60)
    d.finish(1.8)


def scenario_crossrun(d, work):
    """Cross-execution: an ARM64 linux binary runs on an x86_64 host."""
    (work / "main.c").write_text(
        '#include <stdio.h>\n'
        'int main(void) {\n'
        '#if defined(__aarch64__)\n'
        '    puts("hello from an aarch64 binary");\n'
        '#else\n'
        '    puts("hello from x86_64");\n'
        '#endif\n'
        '    return 0;\n}\n'
    )
    d.type_cmd("uname -m", settle=0.8)
    d.wait(1.4)
    d.type_cmd("clap run main.c --profile linux-arm64-musl", settle=1.0)
    d.wait_text("hello from an aarch64 binary", 120)
    d.wait(0.8)
    d.type_cmd("file main-linux-arm64-musl | cut -c1-64", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)


def scenario_winecross(d, work):
    """Cross-execution: a Windows PE binary runs on Linux through wine."""
    (work / "main.c").write_text(
        '#include <stdio.h>\n'
        'int main(void) {\n'
        '#if defined(_WIN32)\n'
        '    puts("hello from a Windows binary");\n'
        '#else\n'
        '    puts("hello from Linux");\n'
        '#endif\n'
        '    return 0;\n}\n'
    )
    d.type_cmd("uname -s", settle=0.8)
    d.wait(1.2)
    d.type_cmd("clap run main.c --profile windows-x86_64", settle=1.0)
    d.wait_text("hello from a Windows binary", 180)
    d.wait(0.8)
    d.type_cmd("file main-windows-x86_64.exe | cut -c1-72", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)



def scenario_game(d, work):
    """The game template: a windowed sokol app scaffolded, vendored, and
    cross-compiled to a real Windows executable with zero setup."""
    d.type_cmd("clap init game --template game && cd game", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap sync", settle=1.0)
    d.wait_text("in sync", 120)
    d.wait(0.8)
    d.type_cmd("clap build --profile windows-x86_64", settle=1.0)
    d.wait_text("Built", 600)
    d.wait(1.0)
    d.type_cmd("file game-windows-x86_64.exe | cut -c1-72", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)

def scenario_raylib(d, work):
    """The raylib-game template: the full game library compiles from source,
    cross-compiled to a real Windows executable with zero setup."""
    d.type_cmd("clap init game --template raylib-game && cd game", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap sync", settle=1.0)
    d.wait_text("in sync", 240)
    d.wait(0.8)
    d.type_cmd("clap build --profile windows-x86_64", settle=1.0)
    d.wait_text("Built", 600)
    d.wait(1.0)
    d.type_cmd("file game-windows-x86_64.exe | cut -c1-72", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)


def scenario_imguiapp(d, work):
    """The imgui-app template: the canonical desktop UI stack — glfw windowing,
    imgui core, both official backends — compiled from vendored source in one
    scaffolded command, cross-compiled to a real Windows executable."""
    d.type_cmd("clap init ui --template imgui-app && cd ui", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap sync", settle=1.0)
    d.wait_text("in sync", 240)
    d.wait(0.8)
    d.type_cmd("clap build --profile windows-x86_64", settle=1.0)
    d.wait_text("Built", 600)
    d.wait(1.0)
    d.type_cmd("file ui-windows-x86_64.exe | cut -c1-72", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)


def scenario_openglapp(d, work):
    """The opengl-app template: a complete glfw + OpenGL window application —
    vendored dependencies, render loop, keyboard input — scaffolded in one
    command and cross-compiled to a real Windows executable."""
    d.type_cmd("clap init gfx --template opengl-app && cd gfx", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap sync", settle=1.0)
    d.wait_text("in sync", 240)
    d.wait(0.8)
    d.type_cmd("clap build --profile windows-x86_64", settle=1.0)
    d.wait_text("Built", 600)
    d.wait(1.0)
    d.type_cmd("file gfx-windows-x86_64.exe | cut -c1-72", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)


def scenario_volk(d, work):
    """Zero-setup vulkan: clap add volk pins the meta-loader AND the khronos
    headers in one atomic edit — the driver loads at runtime, no SDK."""
    (work / "main.c").write_text(
        "#include <volk.h>\n"
        "#include <stdio.h>\n"
        "int main(void) {\n"
        "    if (volkInitialize() != VK_SUCCESS) return 1;\n"
        "    uint32_t v = 0;\n"
        "    vkEnumerateInstanceVersion(&v);\n"
        '    printf("vulkan %u.%u ready\\n", VK_VERSION_MAJOR(v), VK_VERSION_MINOR(v));\n'
        "    return 0;\n"
        "}\n"
    )
    d.type_cmd("clap init vkdemo && cd vkdemo", settle=1.0)
    d.wait_text("Created", 30)
    d.shell.sendline("cp ../main.c main.c")
    d.wait(0.4)
    d.type_cmd("cat main.c | head -8", settle=0.8)
    d.wait(1.4)
    d.type_cmd("clap add volk", settle=1.0)
    d.wait_text("vulkan-headers", 120)
    d.wait(1.0)
    d.type_cmd("clap sync && clap run", settle=1.0)
    d.wait_text("vulkan", 300)
    d.wait(1.2)
    d.finish(1.6)


def scenario_sanitize(d, work):
    """Sanitizer catches silent memory corruption in release builds."""
    (work / "main.c").write_text(
        '#include <stdio.h>\n'
        'int main(void) {\n'
        '    int table[4] = {10, 20, 30, 40};\n'
        '    int total = 0;\n'
        '    for (int i = 0; i <= 4; i++)\n'
        '        total += table[i];\n'
        '    printf("total: %d\\n", total);\n'
        '    return 0;\n}\n'
    )
    d.type_cmd("clap run --release main.c", settle=1.0)
    d.wait_text("total:", 60)
    d.wait(1.2)
    d.type_cmd("clap run --release --sanitize undefined main.c", settle=1.0)
    d.wait_text("out of bounds", 60)
    d.wait(1.4)
    d.finish(1.6)


def scenario_analyze(d, work):
    """--analyze: the static analyzer catches a null dereference without running."""
    (work / "bug.c").write_text(
        '#include <stdio.h>\n'
        'static int read_value(int *p) { return *p; }\n'
        'int main(void) {\n'
        '    int *config = 0;\n'
        '    printf("%d\\n", read_value(config));\n'
        '    return 0;\n'
        '}\n'
    )
    d.type_cmd("cat bug.c", settle=0.8)
    d.wait(1.4)
    d.type_cmd("clap build bug.c --analyze", settle=1.0)
    d.wait_text("null pointer", 120)
    d.wait(2.2)
    d.type_cmd(r"sed -i 's/int \*config = 0;/int value = 7; int *config = \&value;/' bug.c", settle=0.8)
    d.wait(0.8)
    d.type_cmd("clap build bug.c --analyze", settle=1.0)
    d.wait_text("no findings", 120)
    d.finish(1.8)


def scenario_wasm(d, work):
    """--profile wasm: C compiles to WebAssembly and runs in wasmtime."""
    (work / "main.c").write_text(
        '#include <stdio.h>\n'
        'int fib(int n) { return n < 2 ? n : fib(n-1) + fib(n-2); }\n'
        'int main(void) { printf("fib(20) = %d\\n", fib(20)); return 0; }\n'
    )
    d.type_cmd("cat main.c", settle=1.2)
    d.wait(1.4)
    d.type_cmd("clap run main.c --profile wasm", settle=1.0)
    d.wait_text("fib(20) = 6765", 180)
    d.finish(1.8)


def scenario_cmake(d, work):
    """CMake backend: existing CMake projects build with zero host tooling."""
    (work / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(cmakehello C)\n"
        "add_executable(hello main.c util.c)\n"
        "enable_testing()\n"
        "add_test(NAME hello COMMAND hello)\n"
    )
    (work / "main.c").write_text(
        "#include <stdio.h>\nint util(void);\n"
        'int main(void){printf("cmake hello: %d\\n", util());return 0;}\n'
    )
    (work / "util.c").write_text("int util(void){return 42;}\n")
    d.type_cmd("cat CMakeLists.txt | head -4", settle=0.8)
    d.wait(1.8)
    d.type_cmd("clap cmake .", settle=1.0)
    d.wait_text("Built CMake project", 240)
    d.wait(0.8)
    d.type_cmd("clap test", settle=0.8)
    d.wait_text("Tests passed", 120)
    d.finish(1.6)


def scenario_watch(d, work):
    src = work / "main.c"
    src.write_text('#include <stdio.h>\nint main(void){puts("v1");return 0;}\n')
    d.type_cmd("clap run main.c --watch", settle=1.2)
    d.wait_text("watching for changes", 120)
    d.wait(1.0)
    # edit the source mid-session: the watcher rebuilds live
    src.write_text('#include <stdio.h>\nint main(void){puts("v2 - reloaded");return 0;}\n')
    d.wait_text("v2 - reloaded", 60)
    d.finish(1.8)


def scenario_coldstart(d, work):
    """Proof of the zero-setup claim: no toolchain in the user cache, one
    command downloads the pinned Zig, verifies it, builds, and runs."""
    cache = Path.home() / ".cache" / "clap" / "toolchains"
    backup = Path.home() / ".cache" / "clap" / "toolchains-demo-backup"
    moved = False
    if cache.exists():
        shutil.rmtree(backup, ignore_errors=True)
        shutil.move(str(cache), str(backup))
        moved = True
    try:
        main = work / "main.c"
        main.write_text(
            "#include <stdio.h>\n"
            "int main(void) {\n"
            '    printf("Hello from CLAP\\n");\n'
            "    return 0;\n"
            "}\n"
        )
        d.type_cmd("ls ~/.cache/clap/toolchains 2>&1 | head -1", settle=0.8)
        d.wait(1.2)
        d.type_cmd("clap run main.c", settle=1.0)
        d.wait_text("Preparing the pinned Zig toolchain", 30)
        d.type_cmd("# no compiler? clap downloads a pinned one itself", settle=2.0)
        d.wait_text("Hello from CLAP", 240)
        d.finish(1.5)
    finally:
        if moved and not cache.exists():
            shutil.move(str(backup), str(cache))
        else:
            shutil.rmtree(backup, ignore_errors=True)



def scenario_quickjs(d, work):
    d.type_cmd("clap init js && cd js", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap add quickjs", settle=1.0)
    d.wait_text("pinned quickjs", 60)
    d.wait(1.0)
    prog = "\n".join([
        "cat > main.c <<'EOF'",
        "#include <stdio.h>",
        "#include <quickjs.h>",
        "int main(void) {",
        "    JSRuntime *rt = JS_NewRuntime();",
        "    JSContext *ctx = JS_NewContext(rt);",
        '    JSValue v = JS_Eval(ctx, "40+2", 4, "t.js", 0);',
        "    int32_t r = -1;",
        "    JS_ToInt32(ctx, &r, v);",
        '    printf("js-answer=%d\\n", r);',
        "    JS_FreeValue(ctx, v);",
        "    JS_FreeContext(ctx);",
        "    JS_FreeRuntime(rt);",
        "    return r == 42 ? 0 : 1;",
        "}",
        "EOF",
    ])
    d.type_cmd(prog, settle=1.0)
    d.wait(1.2)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text("js-answer=42", 600)
    d.wait(1.5)
    d.finish(1.6)


def scenario_cpphttplib(d, work):
    """C++ networking: clap add cpp-httplib, server and client round-trip in one binary."""
    d.type_cmd("clap init http && cd http", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap add cpp-httplib", settle=1.0)
    d.wait_text("pinned cpp-httplib", 60)
    d.wait(1.0)
    prog = "\n".join([
        "cat > main.cpp <<'EOF'",
        "#include <httplib.h>",
        "#include <cstdio>",
        "#include <thread>",
        "int main() {",
        "    httplib::Server svr;",
        "    svr.Get(\"/\", [](const httplib::Request &, httplib::Response &res) {",
        "        res.set_content(\"cpp-answer=\" \"42\", \"text/plain\");",
        "    });",
        "    int port = svr.bind_to_any_port(\"127.0.0.1\");",
        "    std::thread t([&] { svr.listen_after_bind(); });",
        "    httplib::Client cli(\"127.0.0.1\", port);",
        "    auto res = cli.Get(\"/\");",
        "    printf(\"%s\\n\", res ? res->body.c_str() : \"no-response\");",
        "    svr.stop();",
        "    t.join();",
        "    return res && res->body.size() == 13 ? 0 : 1;",
        "}",
        "EOF",
    ])
    d.type_cmd(prog, settle=1.0)
    d.wait(1.2)
    d.type_cmd("rm main.c && sed -i 's/main\\.c/main.cpp/' clap.toml && clap run", settle=1.0)
    d.wait_text("cpp-answer=42", 600)
    d.wait(1.5)
    d.finish(1.6)


def scenario_search(d, work):
    """Registry discovery: clap search filters the pins, then add+build what you found."""
    d.type_cmd("clap search json", settle=1.0)
    d.wait_text("yyjson", 30)
    d.wait(1.2)
    d.type_cmd("clap init sj && cd sj", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap add yyjson", settle=1.0)
    d.wait_text("pinned yyjson", 60)
    d.wait(1.0)
    prog = "\n".join([
        "cat > main.c <<'EOF'",
        "#include <stdio.h>",
        "#include <string.h>",
        "#define YYJSON_IMPLEMENTATION",
        "#include <yyjson.h>",
        "int main(void) {",
        "    const char *doc = \"{\\\"answer\\\": 42}\";",
        "    yyjson_doc *j = yyjson_read(doc, strlen(doc), 0);",
        "    int answer = (int) yyjson_get_int(yyjson_obj_get(yyjson_doc_get_root(j), \"answer\"));",
        "    yyjson_doc_free(j);",
        "    printf(\"search-found=%d\\n\", answer);",
        "    return answer == 42 ? 0 : 1;",
        "}",
        "EOF",
    ])
    d.type_cmd(prog, settle=1.0)
    d.wait(1.2)
    d.type_cmd("clap run", settle=1.0)
    d.wait_text("search-found=42", 600)
    d.wait(1.5)
    d.finish(1.6)


def scenario_devdeps(d, work):
    """Dev-dependencies: add --dev lands in the dev table, tests run green,
    and clap deps proves the scope without --json."""
    d.type_cmd("clap init calc --template cpp && cd calc", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap add doctest --dev", settle=1.0)
    d.wait_text("pinned doctest", 60)
    d.wait(1.0)
    d.type_cmd("grep -A2 'dev-dependencies' clap.toml", settle=1.0)
    d.wait_text("sha256", 30)
    d.wait(1.4)
    prog = "\n".join([
        "mkdir -p tests && cat > tests/test_calc.cpp <<'EOF'",
        "#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN",
        "#include <doctest.h>",
        "int add(int a, int b) { return a + b; }",
        'TEST_CASE("addition") {',
        "    int total = add(19, 23);",
        '    printf("dev-scope-total=%d\\n", total);',
        "    CHECK(total == 42);",
        "}",
        "EOF",
    ])
    d.type_cmd(prog, settle=1.0)
    d.wait(1.2)
    d.type_cmd("clap sync && clap test", settle=1.0)
    d.wait_text("1 passed", 600)
    d.wait(1.2)
    d.type_cmd("clap deps", settle=1.0)
    d.wait_text("[dev]", 60)
    d.wait(1.5)
    d.finish(1.8)


def scenario_luaembed(d, work):
    """Embedding a scripting runtime: clap add lua, then twenty lines of C
    execute real Lua in-process and print the answer."""
    d.type_cmd("clap init game --template c && cd game", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap add lua", settle=1.0)
    d.wait_text("pinned lua", 90)
    d.wait(1.0)
    prog = "\n".join([
        "cat > main.c <<'EOF'",
        "#include <stdio.h>",
        "#include <lua.h>",
        "#include <lauxlib.h>",
        "#include <lualib.h>",
        "int main(void) {",
        "    lua_State *L = luaL_newstate();",
        "    luaL_openlibs(L);",
        "    luaL_dostring(L, \"score = 19 + 23\");",
        "    lua_getglobal(L, \"score\");",
        "    int score = (int)lua_tointeger(L, -1);",
        "    lua_close(L);",
        "    printf(\"lua-score=%d\\n\", score);",
        "    return score == 42 ? 0 : 1;",
        "}",
        "EOF",
    ])
    d.type_cmd(prog, settle=1.0)
    d.wait(1.2)
    d.type_cmd("clap sync && clap run", settle=1.0)
    d.wait_text("lua-score=42", 600)
    d.wait(1.5)
    d.finish(1.8)


def scenario_termui(d, work):
    """Full-screen terminal UI with zero setup: clap add termbox2, then thirty
    lines of C render a colored animated TUI that exits by itself."""
    d.type_cmd("clap init tui --template c && cd tui", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap add termbox2", settle=1.0)
    d.wait_text("pinned termbox2", 90)
    d.wait(1.0)
    prog = "\n".join([
        "cat > main.c <<'EOF'",
        "#define TB_IMPL",
        "#include \"termbox2.h\"",
        "#include <stdio.h>",
        "#include <unistd.h>",
        "int main(void) {",
        "    int rc = tb_init();",
        "    if (rc != 0) {",
        "        printf(\"tb-init-fail=%d\\n\", rc);",
        "        return 1;",
        "    }",
        "    for (int frame = 0; frame < 20; frame++) {",
        "        tb_clear();",
        "        tb_print(2, 1, TB_GREEN | TB_BOLD, TB_DEFAULT, \"clap + termbox2\");",
        "        tb_print(2, 2, TB_CYAN, TB_DEFAULT, \"full-screen TUI — zero setup\");",
        "        int fill = (frame + 1) * 30 / 20;",
        "        for (int i = 0; i < 30; i++) {",
        "            tb_set_cell(2 + i, 4, (uint32_t)' ', TB_DEFAULT, i < fill ? TB_GREEN : TB_BLACK);",
        "        }",
        "        tb_present();",
        "        usleep(120000);",
        "    }",
        "    tb_shutdown();",
        "    printf(\"tui-done=%d\\n\", 42);",
        "    return 0;",
        "}",
        "EOF",
    ])
    d.type_cmd(prog, settle=1.0)
    d.wait(1.2)
    d.type_cmd("clap sync && clap run", settle=1.0)
    d.wait_text("tui-done=42", 600)
    d.wait(1.5)
    d.finish(1.8)


def scenario_wasmgame(d, work):
    """The wasm-game template: a complete browser game — input, rules, rendering
    all in C — compiled to freestanding WebAssembly with zero JavaScript game
    logic, scaffolded in one command."""
    d.type_cmd("clap init snake --template wasm-game && cd snake", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.8)
    d.type_cmd("clap build", settle=1.0)
    d.wait_text("Built", 240)
    d.wait(1.0)
    d.type_cmd("ls -la snake.wasm | awk '{print $5, $9}'", settle=0.8)
    d.wait(1.6)
    d.type_cmd("grep -a -o -E 'key_state|framebuffer|step|init' snake.wasm | sort -u", settle=0.8)
    d.wait(2.0)
    d.finish(1.6)


def scenario_lanqr(d, work):
    """Scan-to-play: `clap run --host lan` prints the lan url and a qr code —
    point a phone camera at the terminal and the game opens. the encoder is
    in-tree pure python; zero-setup means the qr costs no install."""
    d.type_cmd("clap init snake --template wasm-game && cd snake", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.6)
    d.type_cmd("clap run --host lan", settle=1.0)
    d.wait_text("phone playtest", 240)
    # hold on the qr so the viewer can read what it is — the blocks are the point
    d.wait(5.0)
    d.finish(1.4)


def scenario_wasmtest(d, work):
    """Browser-module testing: test_*.c files compile into a test variant of the
    module and every exported test_* runs in headless chromium — the page is
    the runtime, so the browser is where the tests live."""
    d.type_cmd("clap init snake --template wasm-game && cd snake", settle=1.0)
    d.wait_text("Created", 30)
    d.wait(0.6)
    d.type_cmd("head -12 test_game.c", settle=0.8)
    d.wait(1.8)
    d.type_cmd("clap test", settle=1.0)
    d.wait_text("browser tests passed", 240)
    d.finish(1.8)


SCENARIOS = {
    "termui": scenario_termui,
    "quickjs": scenario_quickjs,
    "cpphttplib": scenario_cpphttplib,
    "search": scenario_search,
    "devdeps": scenario_devdeps,
    "luaembed": scenario_luaembed,
    "wasm": scenario_wasm,
    "cmake": scenario_cmake,
    "crossrun": scenario_crossrun,
    "winecross": scenario_winecross,
    "game": scenario_game,
    "raylib": scenario_raylib,
    "imguiapp": scenario_imguiapp,
    "openglapp": scenario_openglapp,
    "wasmgame": scenario_wasmgame,
    "lanqr": scenario_lanqr,
    "wasmtest": scenario_wasmtest,
    "volk": scenario_volk,
    "sanitize": scenario_sanitize,
    "analyze": scenario_analyze,
    "add": scenario_add,
    "lifecycle": scenario_lifecycle,
    "compiled-deps": scenario_compiled_deps,
    "quickstart": scenario_quickstart,
    "firstfail": scenario_firstfail,
    "coldstart": scenario_coldstart,
    "doctest": scenario_doctest,
    "cross": scenario_cross,
    "static": scenario_static,
    "sync": scenario_sync,
    "watch": scenario_watch,
    "ubsan": scenario_ubsan,
    "coverage": scenario_coverage,
    "matrix": scenario_matrix,
    "dist": scenario_dist,
    "update": scenario_update,
    "shorthand": scenario_shorthand,
    "mongoose": scenario_mongoose,
    "zip": scenario_zip,
    "vendor": scenario_vendor,
    "init-ci": scenario_init_ci,
    "sqlite": scenario_sqlite,
    "lua-adopt": scenario_lua_adopt,
    "zstd-adopt": scenario_zstd_adopt,
    "lz4-adopt": scenario_lz4_adopt,
    "tdd": scenario_tdd,
    "sqlite-adopt": scenario_sqlite_adopt,
}


def record(name, out_dir):
    work = Path.home() / "demo" / name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    shell, screen, stream = new_session(cwd=work)
    d = Driver(shell, screen, stream)
    try:
        SCENARIOS[name](d, work)
    finally:
        try:
            shell.close()
        except Exception:
            pass
    out = Path(out_dir) / f"demo-{name}.gif"
    out.parent.mkdir(parents=True, exist_ok=True)
    n = render_gif(d.frames, out)
    size = out.stat().st_size
    print(f"{name}: {n} frames -> {out} ({size/1024:.0f} KiB)")
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    out_dir = "docs/public/assets"
    args = sys.argv[1:]
    if "--output" in args:
        idx = args.index("--output")
        out_dir = args[idx + 1]
        args = args[:idx] + args[idx + 2:]
    names = args or list(SCENARIOS)
    for scenario in names:
        record(scenario, out_dir)
