# configure-time feature detection

The autoconf/cmake shape: compile-only probes against the target toolchain answer what the platform provides, and the answers substitute into a config header template.

```bash
clap build    # probes run once, cache afterwards
./configure-demo
clap build --profile windows-x86_64   # answers change with the target
```

`HAVE_STRLCPY` honestly stays undefined on glibc; `HAVE_EPOLL` flips to 0 when cross-building for windows — the probes follow the target, never the host.
