import hashlib
import io
import json
import urllib.request
import zipfile

import pytest

from clap_compiler import cli


def _project(root):
    root.mkdir(exist_ok=True)
    (root / "clap.toml").write_text('[project]\nsources = ["main.c"]\n')
    (root / "main.c").write_text("int main(void) { return 0; }\n")


def _responses(monkeypatch, payloads):
    calls = []

    def get(request, timeout):
        url = request.full_url
        calls.append(url)
        if calls.count(url) > 1:
            raise OSError("second request unavailable")
        return io.BytesIO(payloads[url])

    monkeypatch.setattr(urllib.request, "urlopen", get)
    return calls


@pytest.mark.parametrize(
    ("archive", "options"),
    [(False, []), (False, ["--dev", "--json"]), (True, ["--json"]), (True, ["--dev"])],
)
def test_add_sync_uses_the_first_download(tmp_path, monkeypatch, capsys, archive, options):
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    header = b"#define ANSWER 42\n"
    url = "https://example.com/answer.h"
    data = header
    if archive:
        url = "https://example.com/answer.zip"
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as package:
            package.writestr("answer-1/include/answer.h", header)
        data = stream.getvalue()
    calls = _responses(monkeypatch, {url: data})
    assert cli.main(["add", url, "--name", "answer", *options]) == 0
    out = capsys.readouterr().out
    if "--json" in options:
        assert json.loads(out)["success"]
    else:
        assert "pinned answer" in out
    table = "dev-dependencies" if "--dev" in options else "dependencies"
    config = (tmp_path / "clap.toml").read_text()
    assert f"[{table}.answer]" in config
    digest = hashlib.sha256(data).hexdigest()
    assert digest in config
    folder = tmp_path / "vendor" / "answer"
    assert (folder / ("include/answer.h" if archive else "answer.h")).read_bytes() == header
    marker = ".clap-vendor.json" if archive else ".clap-vendor-answer.h.json"
    assert json.loads((folder / marker).read_text())["sha256"] == digest
    assert cli.main(["sync", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["synced"][0]["status"] == "up-to-date"
    assert calls == [url]


def test_add_fetches_companions_separately(tmp_path, monkeypatch, capsys):
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    payloads = {}
    for name in ("answer", "support"):
        url = f"https://example.com/{name}.h"
        payloads[url] = f"// {name}\n".encode()
        pin = {"url": url, "sha256": hashlib.sha256(payloads[url]).hexdigest()}
        if name == "answer":
            pin["requires"] = ["support"]
        monkeypatch.setitem(cli.CURATED_DEPENDENCIES, name, pin)

    calls = _responses(monkeypatch, payloads)
    assert cli.main(["add", "answer", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["success"]
    assert calls == list(payloads)
    for name, data in zip(("answer", "support"), payloads.values()):
        assert (tmp_path / "vendor" / name / f"{name}.h").read_bytes() == data


def test_add_does_not_cache_downloads_across_commands(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    _project(first)
    _project(second)
    url = "https://example.com/answer.h"
    data = b"// answer\n"
    calls = _responses(monkeypatch, {url: data})
    assert cli.main(["add", url, str(first)]) == 0
    assert calls == [url]
    (second / "clap.toml").write_text((first / "clap.toml").read_text())
    next_calls = _responses(monkeypatch, {url: data})
    assert cli.main(["sync", str(second)]) == 0
    assert next_calls == [url]


def test_add_verifies_curated_bytes_before_pinning(tmp_path, monkeypatch, capsys):
    _project(tmp_path)
    url = "https://example.com/answer.h"
    pin = {"url": url, "sha256": hashlib.sha256(b"// original\n").hexdigest()}
    monkeypatch.setitem(cli.CURATED_DEPENDENCIES, "answer", pin)
    calls = _responses(monkeypatch, {url: b"// changed\n"})
    assert cli.main(["add", "answer", str(tmp_path), "--json"]) == 1
    assert "curated pin" in json.loads(capsys.readouterr().out)["error"]
    assert calls == [url]
    assert "[dependencies" not in (tmp_path / "clap.toml").read_text()


def test_add_rechecks_the_payload_when_syncing():
    digest = hashlib.sha256(b"// original\n").hexdigest()
    with pytest.raises(ValueError, match="sha256 mismatch"):
        cli._verify_vendor_payload(b"// changed\n", digest)
