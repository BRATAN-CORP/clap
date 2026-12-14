"""Progress feedback for the pinned compiler download, without network sleeps."""

import hashlib
import io
from types import SimpleNamespace

import pytest

from clap_compiler import toolchains


MIB = 1024 * 1024


def _observe(monkeypatch, response, interactive):
    events = []
    total = response.getbuffer().nbytes

    class Terminal(io.StringIO):
        def isatty(self):
            return interactive

        def write(self, text):
            if "downloading zig" in text:
                events.append((total if response.closed else response.tell(), text))
            return super().write(text)

    stderr = Terminal()
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: response)
    monkeypatch.setattr(toolchains.sys, "stderr", stderr)
    # 1 MiB per simulated second, independent of how the response is chunked.
    clock = SimpleNamespace(monotonic=lambda: 1 + response.tell() / MIB)
    monkeypatch.setattr(toolchains, "time", clock)
    return stderr, events


@pytest.mark.parametrize("interactive", [False, True])
def test_first_download_feedback_does_not_wait_for_a_megabyte(
    monkeypatch, tmp_path, interactive
):
    payload = b"z" * (8 * MIB + 123)
    stderr, events = _observe(monkeypatch, io.BytesIO(payload), interactive)
    archive = tmp_path / "zig"
    toolchains._download_archive(
        "https://example.invalid/zig",
        archive,
        hashlib.sha256(payload).hexdigest(),
        len(payload),
    )
    assert archive.read_bytes() == payload
    assert 0 < events[0][0] <= 64 * 1024
    assert "<1%" in events[0][1]
    if interactive:
        assert all(b[0] - a[0] >= MIB // 4 for a, b in zip(events, events[1:]))
        assert 1 < len(events) <= 33
        assert all(text.endswith("\r") for _, text in events)
        assert all(len(b[1]) >= len(a[1]) for a, b in zip(events, events[1:]))
        assert stderr.getvalue().endswith("\r")
    else:
        assert len(events) == 5
        assert [event[1].split(" of ")[0].split()[-1] for event in events] == [
            "<1%",
            "25%",
            "50%",
            "75%",
            "100%",
        ]
        assert "\r" not in stderr.getvalue()


@pytest.mark.parametrize("failure", ["short", "long", "checksum"])
def test_failed_download_does_not_log_completion(monkeypatch, tmp_path, failure):
    payload = b"x" * (2 * MIB)
    size = len(payload) + {"short": 1, "long": -1, "checksum": 0}[failure]
    digest = hashlib.sha256(payload).hexdigest() if failure != "checksum" else "0" * 64
    stderr, _ = _observe(monkeypatch, io.BytesIO(payload), False)
    reason = "sha256" if failure == "checksum" else "size"
    with pytest.raises(toolchains.ToolchainError, match=reason):
        toolchains._download_archive(
            "https://example.invalid/zig", tmp_path / "zig", digest, size
        )
    assert "100%" not in stderr.getvalue()


def test_interrupted_download_clears_the_tty_line(monkeypatch, tmp_path):
    class Interrupted(io.BytesIO):
        def read(self, size=-1):
            if self.tell():
                raise TimeoutError("transfer stalled")
            return super().read(size)

    stderr, events = _observe(monkeypatch, Interrupted(b"z" * (2 * MIB)), True)
    with pytest.raises(TimeoutError, match="stalled"):
        toolchains._download_archive(
            "https://example.invalid/zig", tmp_path / "zig", "0" * 64, 2 * MIB
        )
    assert len(events) == 1
    assert stderr.getvalue().endswith("\r")
    assert not stderr.getvalue().split("\r")[-2].strip()
