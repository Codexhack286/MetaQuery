"""Load AdaptiveShop schema into primary + shadow."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg


def load_schema(dsn: str) -> None:
    ddl = Path("benchmarks/adaptiveshop/schema.sql").read_text()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(ddl)


def main() -> None:
    primary = os.getenv(
        "POSTGRES_DSN",
        "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb",
    )
    shadow = os.getenv(
        "SHADOW_POSTGRES_DSN",
        "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow",
    )
    load_schema(primary)
    load_schema(shadow)
    print("AdaptiveShop schema loaded.")


if __name__ == "__main__":
    main()
