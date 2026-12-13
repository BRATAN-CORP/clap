import json
import os
import shutil
import time
from pathlib import Path

import pytest

from clap_compiler import builder, cli, object_cache


@pytest.mark.skipif(shutil.which("gcc") is None, reason="requires GCC")
@pytest.mark.parametrize("change", ["header", "source", "define"])
def test_object_cache_revisiting_a_variant_restores_the_object(
    tmp_path, change, monkeypatch, capsys
):
    """Changing A -> B -> A must run A, even with B's object still present."""
    monkeypatch.setenv("CLAP_CACHE", str(tmp_path / "cache"))
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "main.c"
    header = tmp_path / "value.h"
    body = '#include <stdio.h>\nint main(void){printf("%d\\n", VALUE);return 0;}\n'
    if change == "header":
        source.write_text('#include "value.h"\n' + body)
    elif change == "define":
        source.write_text(body)
    stores = []
    store = builder.store_cached_object

    def track(*args, **kwargs):
        stores.append(args[1])
        return store(*args, **kwargs)

    monkeypatch.setattr(builder, "store_cached_object", track)
    stamps = []
    for index, value in enumerate([42, 73, 42, 42]):
        flags = []
        if change == "define":
            flags = ["-D", f"VALUE={value}"]
        elif index < 3:
            changed = header if change == "header" else source
            text = f"#define VALUE {value}\n"
            changed.write_text(text if changed == header else text + body)
            timestamp = time.time() - 10 + index
            os.utime(changed, (timestamp, timestamp))
        assert (
            cli.main(
                [
                    "run",
                    "main.c",
                    "--system",
                    "--offline",
                    "--compiler",
                    "gcc",
                    "--object-cache",
                    "--json",
                    *flags,
                ]
            )
            == 0
        )
        data = json.loads(capsys.readouterr().out)
        assert data["run"]["stdout"].strip() == str(value)
        output = Path(data["output"])
        obj = next(
            (tmp_path / ".clap-ninja/obj").glob("*" + builder.object_file_suffix())
        )
        stamps.append((obj.stat().st_mtime_ns, output.stat().st_mtime_ns))
    assert len(stores) == 2
    assert stamps[-1] == stamps[-2]


def test_object_cache_keeps_matching_object_and_recovers_missing_coverage_note(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CLAP_OBJECT_CACHE_DEFER_PRUNE", "1")
    root = tmp_path / "cache"
    obj = tmp_path / "one.o"
    note = obj.with_suffix(".gcno")
    dep = obj.with_suffix(".d")
    obj.write_bytes(b"one")
    note.write_bytes(b"notes")
    dep.write_text("one.o:\n")
    object_cache.store_cached_object(root, "first", obj, dep, tmp_path)
    note.unlink()
    assert object_cache.find_cached_object(
        root,
        "first",
        obj,
        dep,
        tmp_path,
        require_coverage_note=True,
        preserve_matching=True,
    )
    assert note.read_bytes() == b"notes"
    stamp = obj.stat()
    obj.write_bytes(b"two")
    os.utime(obj, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert object_cache.find_cached_object(
        root,
        "first",
        obj,
        dep,
        tmp_path,
        require_coverage_note=True,
        preserve_matching=True,
    )
    assert obj.read_bytes() == b"one"
