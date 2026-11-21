"""Deadline-bound child processes, with no claim about database cleanup."""
import math
import subprocess
from time import perf_counter


def run_process(command: list[str], timeout_s: float, input_text: str | None = None) -> dict:
    """Capture child result; elapsed wall includes startup, termination and wait.

    Killing a client does not prove its PostgreSQL backend is quiescent. A
    database caller must separately confirm and charge backend cleanup.
    """
    if not command or not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError("command and positive finite deadline required")
    start = perf_counter()
    try:
        result = subprocess.run(command, input=input_text.encode() if input_text is not None else None,
                                capture_output=True, timeout=timeout_s, check=False)
        status = "ok" if result.returncode == 0 else "error"
        stdout, stderr, code = result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired as exc:
        status, stdout, stderr, code = "timeout", exc.stdout or b"", exc.stderr or b"", None
    return {"status": status, "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"), "returncode": code,
            "wall_ms": (perf_counter() - start) * 1000}
