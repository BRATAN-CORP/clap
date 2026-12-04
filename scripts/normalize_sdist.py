"""Normalize an sdist tarball into a reproducible artifact.

setuptools does not normalize tar member metadata even with
SOURCE_DATE_EPOCH set: member mtimes keep sub-second precision in pax
extended headers, so two builds of the same tree produce different
bytes. This rewrite pins every member's mtime/ownership, drops pax
overrides, sorts entries, and writes the gzip stream with a fixed
mtime, making the sdist a pure function of its content — reruns and
rebuilds then produce byte-identical artifacts.
"""

import gzip
import io
import os
import sys
import tarfile


def normalize(path: str, epoch: int) -> None:
    with tarfile.open(path, "r:gz") as tin:
        members = []
        for member in tin.getmembers():
            data = tin.extractfile(member).read() if member.isfile() else None
            member.mtime = epoch
            member.uid = member.gid = 0
            member.uname = member.gname = ""
            member.pax_headers = {}
            members.append((member, data))
    members.sort(key=lambda item: item[0].name)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tout:
        for member, data in members:
            tout.addfile(member, io.BytesIO(data) if data is not None else None)
    out = path + ".normalized"
    with open(out, "wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=epoch) as gz:
            gz.write(buffer.getvalue())
    os.replace(out, path)


def main() -> int:
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    for path in sys.argv[1:]:
        normalize(path, epoch)
        print(f"normalized {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
