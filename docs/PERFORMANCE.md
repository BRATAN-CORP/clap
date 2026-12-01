# Local performance measurements

These are local maintainer measurements produced by `scripts/benchmark.py`, not universal performance guarantees. They use the system GCC offline so the numbers measure CLAP/Ninja orchestration rather than a first-time toolchain download.

- recorded: `2026-12-01T23:33:29.123052+00:00`
- machine: `Linux 6.8.0-1060-aws x86_64`, Python `3.10.12`, CPUs `8`
- compiler: `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`
- repetitions per scenario: `3`

| Scenario | Median | Min | Max | Meaning |
| --- | ---: | ---: | ---: | --- |
| `direct-cold` | 0.160s | 0.110s | 0.226s | first build of a fresh two-source direct project |
| `direct-noop` | 0.076s | 0.075s | 0.077s | unchanged Ninja rebuild check |
| `direct-incremental` | 0.103s | 0.101s | 0.104s | rebuild after changing a shared header |
| `coverage-report` | 0.113s | 0.109s | 0.115s | instrumented run plus gcov summary generation |
| `object-cache-cold` | 0.953s | 0.933s | 0.983s | first opt-in object-cache build of an optimization-heavy project |
| `object-cache-hit-small` | 0.127s | 0.123s | 0.136s | clean rebuild of a small two-source project with matching cached objects |
| `object-cache-hit` | 0.125s | 0.125s | 0.132s | clean rebuild of the same heavy project with matching cached objects |

Refresh this file with:

```bash
python scripts/benchmark.py --format markdown --output docs/PERFORMANCE.md
```
