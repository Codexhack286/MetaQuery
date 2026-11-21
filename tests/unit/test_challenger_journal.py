import json

import pytest

from experiments.challenger.journal import Journal, read_journal


def test_journal_records_sealed_events_and_never_overwrites(tmp_path):
    path = tmp_path / "events.jsonl"
    event = {"kind": "sample", "value": {"ms": 3}}
    with Journal(path) as journal:
        journal.append(event)
        event["value"]["ms"] = 99
        journal.append({"kind": "result"})
    records = read_journal(path)
    assert records == [{"seq": 1, "event": {"kind": "sample", "value": {"ms": 3}}},
                       {"seq": 2, "event": {"kind": "result"}}]
    with pytest.raises(FileExistsError):
        Journal(path)


def test_journal_refuses_corrupted_or_unfinished_records(tmp_path):
    path = tmp_path / "broken.jsonl"
    path.write_text(json.dumps({"seq": 1, "event": {}}) + "\n" + '{"seq":', encoding="utf-8")
    with pytest.raises(ValueError):
        read_journal(path)


def test_journal_refuses_duplicate_sequence(tmp_path):
    path = tmp_path / "duplicate.jsonl"
    line = json.dumps({"seq": 1, "event": {}}) + "\n"
    path.write_text(line + line, encoding="utf-8")
    with pytest.raises(ValueError):
        read_journal(path)
