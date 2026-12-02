# Platform validation evidence

`scripts/validate_platform.py` is the repeatable end-to-end validation harness for platform-sensitive behavior. It exercises direct and CMake builds, a Unicode path containing spaces, incremental rebuilds, cached toolchain verification, doctor metadata, coverage reports when host GCC/Clang coverage tools exist, process-tree termination, and optional deep paths.

Run it from a source checkout after installing the declared runtime dependencies:

```bash
python -m pip install -e .
python scripts/validate_platform.py --cold-cache --deep-path --timeout 300 --output report.json
```

`--cold-cache` uses an isolated empty CLAP cache, so the first direct run includes the pinned toolchain download and cold compiler-runtime cache population. `--deep-path` creates a project path longer than 270 characters. On Windows, creating that path requires operating-system long-path support; if the OS cannot create it, the harness records an environment skip rather than blaming CLAP. When the path can be created, CLAP is invoked from a short working directory with deep source/output paths, matching the documented supported Windows workflow.

## Baseline single-run results

These are single validation runs recorded on 2026-12-02 with the harness at commit `5800cd86fdeaccbc5d14f02d453ec62dff8c140c`. They are evidence of real platform behavior, not performance guarantees or statistically rigorous benchmarks.

| Scenario | Linux x86_64, Python 3.10 | macOS arm64, Python 3.9 | Windows Server 2022, Python 3.13 |
| --- | ---: | ---: | ---: |
| cold-cache direct run | 16.871s | 13.841s | 55.560s |
| incremental no-op build | 0.116s | 0.185s | 0.210s |
| toolchain verify | 0.398s | 0.336s | 1.240s |
| CMake + CTest | 0.627s | 0.796s | 1.100s |
| coverage report | 0.249s | 0.169s | skipped: no GCC/gcov |
| deep-path direct run | 0.137s warm-cache run | 0.306s | skipped: OS long paths disabled |
| process-tree termination | passed | passed | passed |

All non-skipped scenarios passed in these runs. The Windows cold-cache direct time includes both the pinned Zig download and first cold compile; subsequent no-op builds are subsecond because the runtime and project caches are warm.
