"""
AdaptiveDB — CLI entry point.
Run with: python -m adaptivedb
"""
from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.logging import RichHandler

from adaptivedb.config import get_settings
from adaptivedb.orchestrator import Orchestrator

app = typer.Typer(
    name="adaptivedb",
    help="AdaptiveDB — ML-Driven Meta-Optimizer for Distributed Data Infrastructure",
    add_completion=False,
)
console = Console()


def _setup_logging(log_level: str, log_file: Path) -> None:
    """Configure structured logging with Rich console handler."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RichHandler(rich_tracebacks=True, show_path=False),
        logging.FileHandler(log_file),
    ]
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        handlers=handlers,
    )


@app.command()
def run(
    config_file: Path | None = typer.Option(None, "--config", "-c", help="Optional .env config override"),
) -> None:
    """Start the AdaptiveDB async control loop."""
    settings = get_settings(config_file)
    _setup_logging(settings.log_level.value, settings.log_file)

    console.rule("[bold cyan]AdaptiveDB[/] starting up")
    console.print(f"  Postgres:    [green]{settings.postgres.dsn}[/]")
    console.print(f"  Shadow DB:   [green]{settings.shadow_postgres.dsn}[/]")
    console.print(f"  Gate mode:   [yellow]{settings.gate.mode.value}[/]")
    console.print(f"  Warm loop:   [dim]{settings.controller.warm_interval_sec}s[/]")
    console.print(f"  Deep loop:   [dim]{settings.controller.deep_interval_sec}s[/]")

    orchestrator = Orchestrator(settings=settings)
    try:
        asyncio.run(orchestrator.run())
    except KeyboardInterrupt:
        console.print("\n[yellow]Shutting down AdaptiveDB...[/]")
        sys.exit(0)


@app.command()
def status() -> None:
    """Print current configuration and service reachability."""
    settings = get_settings()
    _setup_logging(settings.log_level.value, settings.log_file)
    console.print("[bold]AdaptiveDB Configuration[/]")
    console.print(settings.model_dump())


if __name__ == "__main__":
    app()
