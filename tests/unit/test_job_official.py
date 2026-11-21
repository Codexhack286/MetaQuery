"""Offline safety tests for official JOB assets; never connect to PostgreSQL."""
import io
import tarfile
from pathlib import Path

import pytest

from benchmarks.job import official


def query_paths():
    # Independent published JOB template inventory.
    counts = [4, 4, 3, 3, 3, 6, 3, 4, 4, 3, 4, 3, 4, 3, 4, 4, 6,
              3, 4, 3, 3, 4, 3, 2, 3, 3, 3, 3, 3, 3, 3, 2, 3]
    return [Path(f"{n}{chr(97+i)}.sql")
            for n, count in enumerate(counts, 1) for i in range(count)]


@pytest.mark.parametrize("name,role", [
    ("adaptivedb", "primary"), ("metaquery_job_primary_v1", "shadow"),
    ("metaquery_job_shadow_v1", "primary"), ("metaquery_job_primary_v1", "other"),
])
def test_refuses_unapproved_database(name, role):
    with pytest.raises(ValueError):
        official.validate_database_name(name, role)


def test_accepts_only_exact_job_inventory():
    official.validate_query_inventory(query_paths())
    for paths in (query_paths()[:-1], query_paths() + [Path("sample_heavy_join.sql")],
                  query_paths()[:-1] + [query_paths()[0]]):
        with pytest.raises(ValueError):
            official.validate_query_inventory(paths)


def make_archive(path, bad_name=None, symlink=False):
    with tarfile.open(path, "w:gz") as tar:
        for table in official.TABLES:
            info = tarfile.TarInfo(f"{table}.csv")
            data = b"1,test\n"
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if bad_name:
            info = tarfile.TarInfo(bad_name)
            if symlink:
                info.type = tarfile.SYMTYPE
                info.linkname = "../outside"
            tar.addfile(info, None)


@pytest.mark.parametrize("name,link", [
    ("../escape.csv", False), ("/absolute.csv", False),
    ("extra.csv", False), ("title.csv", True), ("title.csv", False),
])
def test_rejects_unsafe_or_duplicate_archive_members(tmp_path, name, link):
    archive = tmp_path / "imdb.tgz"
    make_archive(archive, name, link)
    with pytest.raises(ValueError):
        official.inspect_archive(archive)


def test_archive_inventory_and_extract_hashes(tmp_path):
    archive = tmp_path / "imdb.tgz"
    make_archive(archive)
    info = official.inspect_archive(archive)
    assert len(info) == 21
    out = tmp_path / "csv"
    hashes = official.extract_archive(archive, out)
    assert len(hashes) == 21
    assert (out / "title.csv").read_bytes() == b"1,test\n"
    with pytest.raises(FileExistsError):
        official.extract_archive(archive, out)


def test_official_archive_schema_companion_is_preserved_only_inside_tar(tmp_path):
    archive = tmp_path / "imdb.tgz"
    make_archive(archive, "schematext.sql")
    assert len(official.inspect_archive(archive)) == 21
    out = tmp_path / "csv"
    official.extract_archive(archive, out)
    assert not (out / "schematext.sql").exists()
    assert len(list(out.iterdir())) == 21


def test_schema_companion_cannot_be_a_link(tmp_path):
    archive = tmp_path / "imdb.tgz"
    make_archive(archive, "schematext.sql", symlink=True)
    with pytest.raises(ValueError):
        official.inspect_archive(archive)


def test_download_refuses_existing_or_partial_without_network(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("network must not run on existing files")
    monkeypatch.setattr(official.subprocess, "run", forbidden)
    target = tmp_path / "asset"
    target.with_suffix(".partial").write_text("interrupted")
    with pytest.raises(FileExistsError):
        official.download("https://example.org/data", target)
    target.write_text("existing")
    with pytest.raises(FileExistsError):
        official.download("https://example.org/data", target)


def test_download_refuses_plain_http(tmp_path):
    with pytest.raises(ValueError):
        official.download("http://example.org/data", tmp_path / "file")


def test_rejects_invalid_manifest(tmp_path):
    import json
    (tmp_path / "manifest.json").write_text(json.dumps({
        "revision": "a" * 40, "files": {"../outside": "a" * 64},
    }))
    with pytest.raises(ValueError):
        official.verify_assets(tmp_path)


def test_load_refuses_application_database_before_io(tmp_path, monkeypatch):
    monkeypatch.setattr(official, "verify_assets", lambda _: pytest.fail("asset I/O"))
    with pytest.raises(ValueError):
        official.load_database("dbname=adaptivedb", "adaptivedb", tmp_path, "primary")


def test_admin_route_refuses_cross_role_or_remote_server():
    primary = "host=localhost port=5432 dbname=adaptivedb user=adaptivedb password=test"
    official.validate_admin_route(primary, "primary")
    with pytest.raises(ValueError):
        official.validate_admin_route(primary, "shadow")
    with pytest.raises(ValueError):
        official.validate_admin_route(
            "host=unapproved.example port=5432 dbname=adaptivedb user=adaptivedb", "primary"
        )


def test_existing_database_is_never_reused(tmp_path, monkeypatch):
    from contextlib import nullcontext

    class Admin:
        def execute(self, query, parameters=None):
            assert query == "SELECT datname, pg_database_size(oid) FROM pg_database"
            return self

        def fetchall(self):
            return [("metaquery_job_primary_v1", 8192), ("adaptivedb", 8192)]

    monkeypatch.setattr(official, "verify_assets", lambda _: {"status": "complete"})
    monkeypatch.setattr(official, "check_disk_space", lambda: None)
    monkeypatch.setattr(official.psycopg, "connect", lambda *a, **kw: nullcontext(Admin()))
    with pytest.raises(FileExistsError):
        official.load_database(
            "host=localhost port=5432 user=adaptivedb dbname=adaptivedb password=secret",
            "metaquery_job_primary_v1", tmp_path, "primary",
        )


def test_connection_metadata_never_persists_credentials():
    assert official.safe_connection_info(
        "postgresql://alice:topsecret@localhost:5433/some_db?sslmode=prefer"
    ) == {"host": "localhost", "port": "5433", "dbname": "some_db"}


@pytest.mark.parametrize("extra", ["hostaddr=192.0.2.44", "service=unapproved"])
def test_admin_rejects_effective_route_overrides(extra):
    with pytest.raises(ValueError):
        official.validate_admin_route(
            f"host=localhost port=5432 dbname=adaptivedb user=adaptivedb {extra}", "primary"
        )


@pytest.mark.parametrize("variable", ["PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"])
def test_admin_rejects_environment_route_overrides(monkeypatch, variable):
    monkeypatch.setenv(variable, "unapproved")
    with pytest.raises(ValueError):
        official.validate_admin_route(
            "host=localhost port=5432 dbname=adaptivedb user=adaptivedb", "primary"
        )


def test_download_ignores_curl_config_before_all_other_options(tmp_path, monkeypatch):
    def run(command, **kwargs):
        assert command[:2] == ["curl.exe", "--disable"]
        assert "--insecure" not in command and "-k" not in command
        assert command[command.index("--proto-redir") + 1] == "=https"
        Path(command[command.index("--output") + 1]).write_bytes(b"verified payload")
    monkeypatch.setattr(official.subprocess, "run", run)
    target = tmp_path / "asset.tgz"
    official.download("https://example.org/data", target)
    assert target.read_bytes() == b"verified payload"


def complete_manifest_fixture(root):
    import hashlib
    import json
    paths = ["schema.sql", "fkindexes.sql", "README.md", "imdb.tgz"]
    paths += [f"queries/{path.name}" for path in query_paths()]
    paths += [f"csv/{name}.csv" for name in official.TABLES]
    files = {}
    for name in paths:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
        files[name] = hashlib.sha256(b"fixture").hexdigest()
    manifest = {"status": "complete", "revision": official.REVISION, "files": files}
    (root / "manifest.json").write_text(json.dumps(manifest))
    return manifest


def test_valid_assets_then_hash_tampering_is_rejected(tmp_path):
    complete_manifest_fixture(tmp_path)
    official.verify_assets(tmp_path)
    (tmp_path / "queries" / "33c.sql").write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        official.verify_assets(tmp_path)


def test_valid_revision_cannot_authorize_path_escape(tmp_path):
    import json
    manifest = complete_manifest_fixture(tmp_path)
    manifest["files"]["../outside"] = manifest["files"].pop("schema.sql")
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="inventory"):
        official.verify_assets(tmp_path)


def test_failed_transfer_keeps_partial_and_never_finalizes(tmp_path, monkeypatch):
    import subprocess
    target = tmp_path / "asset.tgz"

    def run(command, **kwargs):
        Path(command[command.index("--output") + 1]).write_bytes(b"incomplete")
        raise subprocess.CalledProcessError(18, command)

    monkeypatch.setattr(official.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        official.download("https://example.org/data", target)
    assert not target.exists()
    assert (tmp_path / "asset.tgz.partial").read_bytes() == b"incomplete"
