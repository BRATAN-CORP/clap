# Local performance measurements

These are local maintainer measurements produced by `scripts/benchmark.py`, not universal performance guarantees. They use the system GCC offline so the numbers measure CLAP/Ninja orchestration rather than a first-time toolchain download.

- recorded: `2026-12-02T03:16:03.148632+00:00`
- machine: `Linux 6.8.0-1060-aws x86_64`, Python `3.10.12`, CPUs `8`
- compiler: `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`
- repetitions per scenario: `3`

| Scenario | Median | Min | Max | Meaning |
| --- | ---: | ---: | ---: | --- |
| `raw-compiler-cold` | 0.033s | 0.033s | 0.034s | one direct GCC compile/link invocation without CLAP |
| `direct-cold` | 0.105s | 0.105s | 0.109s | first CLAP build of a fresh two-source direct project |
| `direct-noop` | 0.077s | 0.077s | 0.078s | unchanged Ninja rebuild check |
| `direct-incremental` | 0.107s | 0.105s | 0.107s | rebuild after changing a shared header |
| `parallel-j1` | 0.438s | 0.434s | 0.443s | first Ninja build of 33 independent translation units with one job |
| `parallel-j4` | 0.195s | 0.194s | 0.197s | first Ninja build of 33 independent translation units with four jobs |
| `coverage-report` | 0.114s | 0.113s | 0.115s | instrumented run plus gcov summary generation |
| `raw-cmake-cold` | 0.247s | 0.245s | 0.252s | raw CMake configure plus Ninja build without CLAP |
| `clap-cmake-cold` | 0.270s | 0.252s | 0.282s | CLAP configure plus build of the same fresh CMake project |
| `cmake-object-cache-cold` | 1.125s | 1.106s | 1.192s | first optimized CLAP CMake configure/build of a heavy project with object caching enabled |
| `cmake-object-cache-hit` | 0.294s | 0.273s | 0.302s | clean optimized CLAP CMake configure/build of a heavy project after deleting the build directory with matching cached objects |
| `object-cache-cold` | 1.020s | 1.010s | 1.136s | first opt-in object-cache build of an optimization-heavy project |
| `object-cache-hit-small` | 0.157s | 0.127s | 0.275s | clean rebuild of a small two-source project with matching cached objects |
| `object-cache-hit` | 0.182s | 0.128s | 0.202s | clean rebuild of the same heavy project with matching cached objects |

How to read the comparisons:

- `raw-compiler-cold` is only the compiler driver invocation. `direct-cold` additionally includes Python startup, project/config discovery, Ninja file generation, dependency-file setup, JSON result construction, and CLAP's incremental-build bookkeeping.
- `raw-cmake-cold` and `clap-cmake-cold` both configure and build the same CMake project with Ninja. CLAP additionally performs compiler discovery/probing setup, exports compile commands, and emits structured metadata; small median differences at this scale should be treated as noise unless they persist across machines.
- The object-cache comparison is the meaningful scaling signal: a heavy clean rebuild with matching cached objects is close to the small-project cache-hit cost instead of the heavy cold-compile cost.
- For the heavy CMake project, deleting the build directory drops the measured median from the cold object-cache configure/build cost to roughly the configure-plus-cache-hit cost; CMake configure still dominates the small hit case, but the heavy compile work is avoided.

## Per-edge timing diagnostics

`clap build --timing` still reports the coarse toolchain/compile/run/total phases. For direct Ninja builds, JSON output additionally contains `timing_steps`: compile/link/archive edges whose Ninja log entries were refreshed by that invocation. Each step includes the raw Ninja output, resolved target, kind, start/end offsets in milliseconds, duration, and `source` when an object can be mapped back to an input source file. A no-op rebuild has an empty list; that is intentional and means Ninja found no work to do.

These edge timings are diagnostic data, not a CPU profiler. Parallel compile edges can overlap, very small edges are rounded to millisecond resolution by Ninja, and non-Ninja/CMake builds currently expose only the coarser phase timings.

Refresh this file with:

```bash
python scripts/benchmark.py --format markdown --output docs/PERFORMANCE.md
```
