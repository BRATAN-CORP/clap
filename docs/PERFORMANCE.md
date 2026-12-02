# Local performance measurements

These are local maintainer measurements produced by `scripts/benchmark.py`, not universal performance guarantees. They use the system GCC offline so the numbers measure CLAP/Ninja orchestration rather than a first-time toolchain download.

- recorded: `2026-12-02T00:48:06.655445+00:00`
- machine: `Linux 6.8.0-1060-aws x86_64`, Python `3.10.12`, CPUs `8`
- compiler: `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`
- repetitions per scenario: `3`

| Scenario | Median | Min | Max | Meaning |
| --- | ---: | ---: | ---: | --- |
| `raw-compiler-cold` | 0.042s | 0.039s | 0.053s | one direct GCC compile/link invocation without CLAP |
| `direct-cold` | 0.109s | 0.108s | 0.114s | first CLAP build of a fresh two-source direct project |
| `direct-noop` | 0.139s | 0.079s | 0.144s | unchanged Ninja rebuild check |
| `direct-incremental` | 0.108s | 0.106s | 0.141s | rebuild after changing a shared header |
| `coverage-report` | 0.112s | 0.109s | 0.115s | instrumented run plus gcov summary generation |
| `raw-cmake-cold` | 0.246s | 0.239s | 0.251s | raw CMake configure plus Ninja build without CLAP |
| `clap-cmake-cold` | 0.249s | 0.247s | 0.255s | CLAP configure plus build of the same fresh CMake project |
| `object-cache-cold` | 1.028s | 1.011s | 1.291s | first opt-in object-cache build of an optimization-heavy project |
| `object-cache-hit-small` | 0.128s | 0.125s | 0.128s | clean rebuild of a small two-source project with matching cached objects |
| `object-cache-hit` | 0.136s | 0.135s | 0.136s | clean rebuild of the same heavy project with matching cached objects |

How to read the comparisons:

- `raw-compiler-cold` is only the compiler driver invocation. `direct-cold` additionally includes Python startup, project/config discovery, Ninja file generation, dependency-file setup, JSON result construction, and CLAP's incremental-build bookkeeping.
- `raw-cmake-cold` and `clap-cmake-cold` both configure and build the same CMake project with Ninja. CLAP additionally performs compiler discovery/probing setup, exports compile commands, and emits structured metadata; small median differences at this scale should be treated as noise unless they persist across machines.
- The object-cache comparison is the meaningful scaling signal: a heavy clean rebuild with matching cached objects is close to the small-project cache-hit cost instead of the heavy cold-compile cost.

Refresh this file with:

```bash
python scripts/benchmark.py --format markdown --output docs/PERFORMANCE.md
```
