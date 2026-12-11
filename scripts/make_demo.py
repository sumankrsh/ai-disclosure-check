"""Record real CLI output into docs/demo.svg.

Run from the project root:  python scripts/make_demo.py
"""

from __future__ import annotations

import io
import os
import shlex
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from ai_disclosure_check import cli

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ["ai-disclosure-check check examples/corvane-web --brief"]


def main() -> None:
    console = Console(record=True, width=100, file=io.StringIO(), force_terminal=True, highlight=False)
    cli.console = console
    cli.err = console
    os.chdir(ROOT)
    for command in COMMANDS:
        console.print(f"[bold green]$[/bold green] [bold]{command}[/bold]")
        result = CliRunner().invoke(cli.app, shlex.split(command)[1:])
        if result.exception and not isinstance(result.exception, SystemExit):
            raise result.exception
        console.print()
    (ROOT / "docs").mkdir(exist_ok=True)
    console.save_svg(str(ROOT / "docs" / "demo.svg"), title="ai-disclosure-check")
    print("wrote docs/demo.svg")


if __name__ == "__main__":
    main()
