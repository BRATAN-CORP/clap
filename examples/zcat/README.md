# zcat — a real gzip decompressor on one pin

Proof that a "real" library with compile-time configuration composes cleanly:
the zlib pin carries its own configuration macro (`Z_HAVE_UNISTD_H` — without
it gz io does not compile under zig), and the dependency declares it in
`clap.toml` so you never learn that fact the hard way.

```bash
clap sync examples/zcat
clap build examples/zcat
examples/zcat/zcat examples/zcat/sample.txt.gz   # prints the decompressed text
```

`sample.txt.gz` round-trips byte-identical against `expected.txt` — the CI
smoke compares them. Fifteen lines of actual program; the library does the
rest, as it should.
