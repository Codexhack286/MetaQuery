"""Load an isolated TPC-DS scale-1 fixture from DuckDB into PostgreSQL."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import psycopg
from psycopg import sql

DATABASES = {
    "primary": "metaquery_tpcds_primary_v1",
    "shadow": "metaquery_tpcds_shadow_v1",
}


def pg_type(duck_type: str) -> str:
    value = duck_type.upper()
    if value.startswith("DECIMAL"):
        return "NUMERIC"
    if value in {"DOUBLE", "DOUBLE PRECISION", "FLOAT", "FLOAT8"}:
        return "DOUBLE PRECISION"
    if value in {"REAL", "FLOAT4"}:
        return "REAL"
    if value in {"BIGINT", "HUGEINT"}:
        return "BIGINT"
    if value in {"INTEGER", "INT", "SMALLINT"}:
        return "INTEGER"
    if value in {"BOOLEAN", "BOOL"}:
        return "BOOLEAN"
    if value in {"DATE", "TIME", "TIMESTAMP"}:
        return value
    if value.startswith(("VARCHAR", "CHAR", "UUID")):
        return "TEXT"
    raise ValueError(f"Unsupported DuckDB type: {duck_type}")


def text_value(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "t" if value else "f"
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    text = str(value)
    return (
        text.replace("\\", "\\\\")
        .replace("\t", "\\t")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )


def load_database(duckdb_path: Path, dsn: str, database: str) -> dict[str, int]:
    with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (database,),
        ).fetchone()
        if exists:
            raise RuntimeError(
                f"Database {database} already exists; refuse to overwrite it"
            )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))

    counts = {}
    db_name = duckdb_path.as_posix()
    duck = duckdb.connect(db_name, read_only=True)
    table_rows = duck.execute("SHOW TABLES").fetchall()
    tables = [row[0] for row in table_rows]

    target_dsn = dsn.rsplit("/", 1)[0] + "/" + database
    with psycopg.connect(target_dsn, autocommit=True, connect_timeout=10) as conn:
        for table in tables:
            columns = duck.execute(f'DESCRIBE "{table}"').fetchall()
            column_sql = sql.SQL(", ").join(
                sql.SQL("{} {}").format(
                    sql.Identifier(column[0]),
                    sql.SQL(pg_type(column[1])),
                )
                for column in columns
            )
            conn.execute(
                sql.SQL("CREATE TABLE {} ({})").format(
                    sql.Identifier(table),
                    column_sql,
                )
            )

            cursor = duck.execute(f'Select * from "{table}"')
            count = 0
            with conn.cursor() as pg_cursor:
                while True:
                    rows = cursor.fetchmany(5000)
                    if not rows:
                        break
                    copy_query = sql.SQL(
                        "COPY {} ({}) FROM STDIN WITH (FORMAT text)"
                    ).format(
                        sql.Identifier(table),
                        sql.SQL(", ").join(
                            sql.Identifier(column[0]) for column in columns
                        ),
                    ).as_string(conn)
                    with pg_cursor.copy(copy_query) as copy:
                        for row in rows:
                            copy.write_row(
                                tuple(text_value(value) for value in row)
                            )
                    count += len(rows)
            counts[table] = count
            conn.execute(
                sql.SQL("ANALYZE {}").format(sql.Identifier(table))
            )
    duck.close()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--duckdb",
        type=Path,
        default=Path("data/tpcds-scale1.duckdb"),
    )
    parser.add_argument(
        "--primary-dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5432/postgres",
    )
    parser.add_argument(
        "--shadow-dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5433/postgres",
    )
    args = parser.parse_args()
    if not args.duckdb.is_file():
        raise SystemExit("Generate data/tpcds-scale1.duckdb first")

    counts = {}
    counts["primary"] = load_database(
        args.duckdb,
        args.primary_dsn,
        DATABASES["primary"],
    )
    counts["shadow"] = load_database(
        args.duckdb,
        args.shadow_dsn,
        DATABASES["shadow"],
    )
    print(
        "Loaded TPC-DS scale 1 into isolated databases:",
        json.dumps(counts, indent=2),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
