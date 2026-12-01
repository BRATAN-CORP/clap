# Local performance measurements

These are local maintainer measurements produced by `scripts/benchmark.py`, not universal performance guarantees. They use the system GCC offline so the numbers measure CLAP/Ninja orchestration rather than a first-time toolchain download.

- recorded: `2026-12-01T22:02:33.509311+00:00`
- machine: `Linux 6.8.0-1060-aws x86_64`, Python `3.10.12`, CPUs `8`
- compiler: `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`
- repetitions per scenario: `3`

| Scenario | Median | Min | Max | Meaning |
| --- | ---: | ---: | ---: | --- |
| `direct-cold` | 0.104s | 0.103s | 0.104s | first build of a fresh two-source direct project |
| `direct-noop` | 0.076s | 0.076s | 0.088s | unchanged Ninja rebuild check |
| `direct-incremental` | 0.102s | 0.102s | 0.106s | rebuild after changing a shared header |
| `coverage-report` | 0.108s | 0.107s | 0.118s | instrumented run plus gcov summary generation |

Refresh this file with:

```bash
python scripts/benchmark.py --format markdown --output docs/PERFORMANCE.md
```
