from experiments.mixed_workload_gate import QUERIES


def test_mixed_workload_contains_all_scan_selectivities():
    assert set(QUERIES) == {"scan_rare", "scan_medium", "scan_common"}
