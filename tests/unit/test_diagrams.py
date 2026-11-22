import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_diagram(name: str, function_name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return getattr(module, function_name)


render_architecture = load_diagram("diagram_architecture", "render")
render_coverage = load_diagram("diagram_coverage", "render")
render_results = load_diagram("diagram_results", "render")


def test_architecture_diagram_is_complete():
    text = render_architecture()
    assert "Protocol Layer" in text
    assert "Persistent Worker" in text
    assert "Offline Analyzer" in text
    assert "No registered result exists until collection is complete" in text


def test_coverage_diagram_does_not_claim_unavailable_evidence():
    text = render_coverage()
    assert "Coverage: UNAVAILABLE" in text
    assert "18 identities" not in text
    assert "All 3 blocks achieved" not in text


def test_results_diagram_does_not_invent_numbers():
    text = render_results()
    assert "Gross/net values: NOT AVAILABLE" in text
    assert "2227.45" not in text
    assert "Claim: UNAVAILABLE" in text
