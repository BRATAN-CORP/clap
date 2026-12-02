import json
import subprocess
import sys
from pathlib import Path


def test_benchmark_script_can_measure_one_selected_scenario(tmp_path):
    output = tmp_path / "bench.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).parents[1] / "scripts" / "benchmark.py"),
            "--scenario",
            "direct-noop",
            "--repetitions",
            "1",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert list(data["results"]) == ["direct-noop"]
    assert data["results"]["direct-noop"]["median_seconds"] > 0


def test_benchmark_script_rejects_unknown_scenario():
    completed = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).parents[1] / "scripts" / "benchmark.py"),
            "--scenario",
            "not-a-scenario",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "invalid choice" in completed.stderr


def test_benchmark_script_parallel_scaling_scenarios(tmp_path):
    output = tmp_path / "parallel.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).parents[1] / "scripts" / "benchmark.py"),
            "--scenario",
            "parallel-j1",
            "--scenario",
            "parallel-j4",
            "--repetitions",
            "1",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert list(data["results"]) == ["parallel-j1", "parallel-j4"]
    assert all(data["results"][name]["median_seconds"] > 0 for name in data["results"])
