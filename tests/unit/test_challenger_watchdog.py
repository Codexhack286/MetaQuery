import sys

from experiments.challenger.watchdog import run_process


def test_watchdog_preserves_output_and_process_status():
    result = run_process([sys.executable, "-c", "print('ok')"], 5.0)
    assert result["status"] == "ok"
    assert result["stdout"].strip() == "ok"
    assert result["wall_ms"] > 0


def test_watchdog_kills_nonresponsive_child_and_charges_time():
    result = run_process([sys.executable, "-c", "import time; time.sleep(10)"], 0.3)
    assert result["status"] == "timeout"
    assert result["wall_ms"] >= 250
    assert result["wall_ms"] < 5000


def test_watchdog_does_not_report_failure_as_success():
    result = run_process([sys.executable, "-c", "raise SystemExit(3)"], 5.0)
    assert result["status"] == "error"
    assert result["returncode"] == 3


def test_watchdog_forwards_input_to_child():
    result = run_process([sys.executable, "-c", "import sys; print(sys.stdin.read())"],
                         5.0, input_text="hello")
    assert result["status"] == "ok"
    assert result["stdout"].strip() == "hello"
