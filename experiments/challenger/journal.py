"""Append-only, fsynced experimental event journal."""
import json
import os
from pathlib import Path


class Journal:
    def __init__(self, path: Path):
        self._file = path.open("x", encoding="utf-8", newline="\n")
        self._sequence = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._file.close()

    def append(self, event: dict) -> None:
        """Persist a JSON snapshot; do not retain references to mutable values."""
        if not isinstance(event, dict):
            raise ValueError("event must be an object")
        sequence = self._sequence + 1
        line = json.dumps({"seq": sequence, "event": event}, allow_nan=False,
                          ensure_ascii=True, separators=(",", ":"))
        self._file.write(line + "\n")
        self._file.flush()
        os.fsync(self._file.fileno())
        self._sequence = sequence


def read_journal(path: Path) -> list[dict]:
    """Reject incomplete, malformed, or nonconsecutive event streams."""
    records = []
    with path.open("r", encoding="utf-8", newline="") as stream:
        for line in stream:
            if not line.endswith("\n"):
                raise ValueError("incomplete journal record")
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValueError("invalid journal record") from exc
            if (not isinstance(record, dict) or set(record) != {"seq", "event"}
                    or type(record["seq"]) is not int or record["seq"] != len(records) + 1
                    or not isinstance(record["event"], dict)):
                raise ValueError("invalid journal sequence or event")
            records.append(record)
    return records
