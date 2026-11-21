"""Isolated preparation of the original IMDb/JOB benchmark, never shop data."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

REVISION = "a39603662e023e449cb2121997a5034df9e02ebf"
REPOSITORY = "https://github.com/gregrahn/join-order-benchmark"
DATA_URL = "https://event.cwi.nl/da/job/imdb.tgz"
DATABASES = {"primary": "metaquery_job_primary_v1", "shadow": "metaquery_job_shadow_v1"}
TABLES = (
    "aka_name", "aka_title", "cast_info", "char_name", "comp_cast_type",
    "company_name", "company_type", "complete_cast", "info_type", "keyword",
    "kind_type", "link_type", "movie_companies", "movie_info", "movie_info_idx",
    "movie_keyword", "movie_link", "name", "person_info", "role_type", "title",
)
_COUNTS = (4, 4, 3, 3, 3, 6, 3, 4, 4, 3, 4, 3, 4, 3, 4, 4, 6,
           3, 4, 3, 3, 4, 3, 2, 3, 3, 3, 3, 3, 3, 3, 2, 3)
QUERY_NAMES = tuple(f"{n}{chr(97+i)}.sql"
                    for n, count in enumerate(_COUNTS, 1) for i in range(count))


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path: Path, data: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    temporary.replace(path)


def validate_database_name(name: str, role: str) -> None:
    if role not in DATABASES or name != DATABASES[role]:
        raise ValueError("Only the exact role-specific JOB database is permitted")


def validate_query_inventory(paths: list[Path]) -> None:
    names = [p.name for p in paths]
    if len(names) != 113 or set(names) != set(QUERY_NAMES):
        raise ValueError("Expected exactly the published 113 JOB query filenames")


def download(url: str, target: Path) -> str:
    """No overwrite/resume; TLS verification mandatory, including redirects."""
    if not url.startswith("https://"):
        raise ValueError("Verified HTTPS is required")
    partial = target.with_suffix(target.suffix + ".partial")
    if target.exists() or partial.exists():
        raise FileExistsError(f"Preserve existing download: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if url.startswith("https://raw.githubusercontent.com/"):
        with urllib.request.urlopen(url, timeout=60) as response, partial.open("xb") as out:
            if not response.url.startswith("https://"):
                raise ValueError("Insecure redirect refused")
            shutil.copyfileobj(response, out, length=1024 * 1024)
    else:
        # Windows curl uses the OS certificate trust; no -k/--insecure fallback.
        subprocess.run([
            "curl.exe", "--disable", "--fail", "--location", "--proto", "=https",
            "--proto-redir", "=https", "--connect-timeout", "30",
            "--max-time", "7200", "--silent", "--show-error",
            "--dump-header", str(target.with_suffix(target.suffix + ".headers")),
            "--output", str(partial), url,
        ], check=True, timeout=7210)
    partial.rename(target)
    return digest(target)


def inspect_archive(archive: Path) -> dict[str, int]:
    expected = {f"{table}.csv" for table in TABLES}
    found = {}
    seen = set()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if (member.name not in expected | {"schematext.sql"}
                    or not member.isfile() or member.name in seen):
                raise ValueError(f"Unexpected/unsafe/duplicate archive member: {member.name}")
            seen.add(member.name)
            if member.name in expected:
                found[member.name] = member.size
    if set(found) != expected:
        raise ValueError("IMDb archive must contain exactly 21 expected CSVs")
    return found


def extract_archive(archive: Path, destination: Path) -> dict[str, str]:
    inspect_archive(archive)  # Validate everything before any extraction.
    destination.mkdir(parents=True, exist_ok=False)
    hashes = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.name == "schematext.sql":
                continue  # Retain in the authenticated archive; never execute/extract.
            source = tar.extractfile(member)
            if source is None:
                raise ValueError("Missing CSV payload")
            target = destination / member.name
            with source, target.open("xb") as out:
                shutil.copyfileobj(source, out, length=1024 * 1024)
            hashes[member.name] = digest(target)
    return hashes


def verify_assets(destination: Path) -> dict:
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("revision") != REVISION or manifest.get("status") != "complete":
        raise ValueError("Unrecognized or incomplete pinned JOB assets")
    required = {"schema.sql", "fkindexes.sql", "README.md", "imdb.tgz"}
    required.update(f"queries/{name}" for name in QUERY_NAMES)
    required.update(f"csv/{table}.csv" for table in TABLES)
    if set(manifest.get("files", {})) != required:
        raise ValueError("Manifest inventory does not match official assets")
    for relative, expected in manifest["files"].items():
        path = destination / relative
        if not path.resolve().is_relative_to(destination.resolve()):
            raise ValueError("Manifest path escape")
        if not path.is_file() or path.is_symlink() or digest(path) != expected:
            raise ValueError(f"Asset hash mismatch: {relative}")
    validate_query_inventory(list((destination / "queries").glob("*.sql")))
    return manifest


def prepare_assets(destination: Path, revision: str) -> dict:
    if revision != REVISION:
        raise ValueError("This protocol accepts only its pinned upstream revision")
    destination.mkdir(parents=True, exist_ok=False)
    if shutil.disk_usage(destination).free < 100 * 1024**3:
        raise RuntimeError("Less than 100 GiB free host space; preparation stopped")
    manifest = {
        "status": "preparing", "revision": revision, "repository": REPOSITORY,
        "dataset_url": DATA_URL, "retrieved_at": datetime.now(UTC).isoformat(),
        "authentication": "HTTPS verified; local SHA-256 is not a publisher checksum",
        "license_reference": "README.md links IMDb terms; no redistribution permission implied",
        "files": {},
    }
    write_json(destination / "manifest.json", manifest)
    raw = f"https://raw.githubusercontent.com/gregrahn/join-order-benchmark/{revision}"
    assets = [(name, name) for name in ("schema.sql", "fkindexes.sql", "README.md")]
    assets += [(name, f"queries/{name}") for name in QUERY_NAMES]

    def fetch(item: tuple[str, str]) -> tuple[str, str]:
        remote, local = item
        return local, download(f"{raw}/{remote}", destination / local)

    with ThreadPoolExecutor(max_workers=4) as pool:
        for relative, sha in pool.map(fetch, assets):
            manifest["files"][relative] = sha
    validate_query_inventory(list((destination / "queries").glob("*.sql")))
    schema = (destination / "schema.sql").read_text()
    if set(re.findall(r"CREATE TABLE (\w+)", schema)) != set(TABLES):
        raise ValueError("Upstream schema inventory differs from 21-table protocol")
    manifest["phase"] = "downloading_dataset"
    write_json(destination / "manifest.json", manifest)
    print("Pinned SQL downloaded; retrieving original IMDb archive.", flush=True)
    manifest["files"]["imdb.tgz"] = download(DATA_URL, destination / "imdb.tgz")
    manifest["archive_bytes"] = (destination / "imdb.tgz").stat().st_size
    manifest["phase"] = "extracting"
    write_json(destination / "manifest.json", manifest)
    for name, sha in extract_archive(destination / "imdb.tgz", destination / "csv").items():
        manifest["files"][f"csv/{name}"] = sha
    manifest["status"] = "complete"
    manifest["phase"] = "ready_for_import"
    write_json(destination / "manifest.json", manifest)
    return manifest


def configured_dsn(role: str) -> str:
    from adaptivedb.config import get_settings
    if role not in DATABASES:
        raise ValueError("Unknown benchmark role")
    settings = get_settings()
    return settings.postgres.dsn if role == "primary" else settings.shadow_postgres.dsn


def safe_connection_info(dsn: str) -> dict:
    params = conninfo_to_dict(dsn)
    return {key: params.get(key, "") for key in ("host", "port", "dbname")}


def validate_admin_route(dsn: str, role: str) -> None:
    reject_route_overrides(dsn)
    expected = conninfo_to_dict(configured_dsn(role))
    supplied = conninfo_to_dict(dsn)
    for key in ("host", "port", "user", "dbname"):
        if supplied.get(key) != expected.get(key):
            raise ValueError(f"Connection must match configured {role} {key}")


def reject_route_overrides(dsn: str) -> None:
    supported = {
        "host", "port", "dbname", "user", "password", "connect_timeout",
        "sslmode", "client_encoding", "application_name",
    }
    if set(conninfo_to_dict(dsn)) - supported:
        raise ValueError("Unsupported libpq options may override the approved route")
    if any(os.environ.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")):
        raise ValueError("Remove libpq environment routing overrides before JOB operations")


def check_disk_space() -> None:
    if shutil.disk_usage(Path.cwd()).free < 100 * 1024**3:
        raise RuntimeError("Less than 100 GiB free host space")
    for container in ("adaptivedb_postgres", "adaptivedb_shadow"):
        result = subprocess.run([
            "docker", "exec", container, "df", "-B1", "--output=avail",
            "/var/lib/postgresql/data",
        ], capture_output=True, text=True, check=True, timeout=30)
        if int(result.stdout.splitlines()[-1].strip()) < 100 * 1024**3:
            raise RuntimeError("Less than 100 GiB free Docker backing filesystem space")


def copy_statement(table: str) -> sql.Composed:
    # Original IMDb CSV uses backslash-escaped quotes, not doubled quote escaping.
    return sql.SQL("COPY {} FROM STDIN WITH (FORMAT CSV, ESCAPE E'\\\\')").format(
        sql.Identifier(table)
    )


def sample_csv(path: Path, records: int = 20) -> bytes:
    """Retain raw complete CSV records, including any embedded newlines."""
    raw_lines = []
    with path.open(encoding="utf-8", newline="") as source:
        def lines():
            for line in source:
                raw_lines.append(line)
                yield line
        reader = csv.reader(lines(), escapechar="\\", doublequote=False, strict=True)
        for _ in range(records):
            if next(reader, None) is None:
                break
    return "".join(raw_lines).encode("utf-8")


def load_database(admin_dsn: str, database_name: str, assets: Path, role: str) -> dict:
    validate_database_name(database_name, role)
    validate_admin_route(admin_dsn, role)
    manifest = verify_assets(assets)
    check_disk_space()
    admin = make_conninfo(admin_dsn, dbname="postgres", connect_timeout=10)
    started = time.perf_counter()
    with psycopg.connect(admin, autocommit=True) as connection:
        before = dict(connection.execute(
            "SELECT datname, pg_database_size(oid) FROM pg_database"
        ).fetchall())
        if database_name in before:
            raise FileExistsError("JOB destination exists; preserve it, never reuse/reset")
        connection.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(
            sql.Identifier(database_name)
        ))
    result = {
        "status": "importing", "role": role, "database": database_name,
        "connection": safe_connection_info(make_conninfo(admin_dsn, dbname=database_name)),
        "existing_databases_before": before, "revision": manifest["revision"],
        "asset_manifest_sha256": digest(assets / "manifest.json"),
        "tables": {}, "started_at": datetime.now(UTC).isoformat(),
    }
    output = assets / f"import-{role}.json"
    write_json(output, result)
    dsn = make_conninfo(admin_dsn, dbname=database_name, connect_timeout=10)
    with psycopg.connect(dsn, autocommit=True) as connection:
        result["version"] = connection.execute("SELECT version()").fetchone()[0]
        result["settings"] = dict(connection.execute(
            "SELECT name, setting FROM pg_settings WHERE name IN "
            "('shared_buffers','work_mem','max_parallel_workers_per_gather',"
            "'random_page_cost','effective_cache_size','jit','default_statistics_target',"
            "'server_encoding','lc_collate')"
        ).fetchall())
        with connection.transaction():
            connection.execute((assets / "schema.sql").read_text(encoding="utf-8"))
        # Probe the actual source quoting with server COPY before expensive loading.
        for table in TABLES:
            with connection.transaction():
                temporary = f"job_sample_{table}"
                connection.execute(sql.SQL("CREATE TEMP TABLE {} (LIKE {}) ON COMMIT DROP").format(
                    sql.Identifier(temporary), sql.Identifier(table)
                ))
                with connection.cursor().copy(copy_statement(temporary)) as writer:
                    writer.write(sample_csv(assets / "csv" / f"{table}.csv"))
        for table in TABLES:
            table_start = time.perf_counter()
            with connection.transaction():
                with connection.cursor().copy(copy_statement(table)) as writer:
                    with (assets / "csv" / f"{table}.csv").open("rb") as source:
                        while block := source.read(1024 * 1024):
                            writer.write(block)
            count = connection.execute(sql.SQL("SELECT count(*) FROM {}").format(
                sql.Identifier(table)
            )).fetchone()[0]
            result["tables"][table] = {
                "rows": count, "load_seconds": time.perf_counter() - table_start,
            }
            write_json(output, result)
            print(f"{role}: loaded {table}: {count} rows", flush=True)
        connection.execute((assets / "fkindexes.sql").read_text(encoding="utf-8"))
        connection.execute("ANALYZE")
        invalid = connection.execute(
            "SELECT count(*) FROM pg_index WHERE NOT indisvalid"
        ).fetchone()[0]
        if invalid:
            raise RuntimeError("Invalid JOB indexes")
        result["database_bytes"] = connection.execute(
            "SELECT pg_database_size(current_database())"
        ).fetchone()[0]
        connection.execute("CREATE SCHEMA metaquery_job_control")
        connection.execute(
            "CREATE TABLE metaquery_job_control.fixture "
            "(manifest_sha256 text NOT NULL, revision text NOT NULL)"
        )
        connection.execute(
            "INSERT INTO metaquery_job_control.fixture VALUES (%s, %s)",
            (result["asset_manifest_sha256"], REVISION),
        )
    result["status"] = "complete"
    result["elapsed_seconds"] = time.perf_counter() - started
    write_json(output, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    assets = commands.add_parser("assets")
    assets.add_argument("--output", type=Path, required=True)
    assets.add_argument("--revision", required=True)
    load = commands.add_parser("load")
    load.add_argument("--role", choices=tuple(DATABASES), required=True)
    load.add_argument("--assets", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "assets":
        result = prepare_assets(args.output, args.revision)
        print(json.dumps({"status": result["status"], "files": len(result["files"])}))
    else:
        result = load_database(
            configured_dsn(args.role), DATABASES[args.role], args.assets, args.role
        )
        print(json.dumps({"status": result["status"], "database": result["database"]}))


if __name__ == "__main__":
    main()
