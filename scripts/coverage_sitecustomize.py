# Installed as sitecustomize.py on PYTHONPATH by scripts/coverage-gate.sh so
# that EVERY python process in the test run — pytest itself, xdist workers and
# every CLI subprocess the tests spawn — starts coverage measurement when
# COVERAGE_PROCESS_START is set. Python imports sitecustomize automatically at
# interpreter startup; outside the gate this file never lands on PYTHONPATH.
try:
    import coverage

    coverage.process_startup()
except Exception:
    # a broken coverage setup must never break the build being tested
    pass
