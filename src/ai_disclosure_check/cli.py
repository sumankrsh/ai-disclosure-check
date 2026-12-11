"""Command-line interface."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from . import __version__
from .engine import ARTICLE_FOR_TYPE, Report, run_checks
from .manifest import MANIFEST_NAME, Manifest, ManifestError, discover, load_manifest, manifest_yaml
from .media import GENERATED_TYPES, read_marks
from .report import as_dict, checked_label, counts_line, render_html, render_markdown, render_sarif
from .rules import RULES, at_or_above

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Check chatbots, voice bots and content pipelines for EU AI Act Article 50 disclosures.",
)
console = Console(highlight=False)
err = Console(stderr=True, highlight=False)

SEV_STYLE = {"critical": "bold red", "high": "red", "medium": "yellow", "low": "cyan"}
FAIL_CHOICES = ("critical", "high", "medium", "low", "never")


def _fail(message: str, code: int = 2) -> None:
    err.print(f"[red]error:[/red] {message}")
    raise typer.Exit(code)


def _load(path: Path, manifest: Path | None) -> Manifest:
    if not path.exists():
        _fail(f"{path} does not exist")
    try:
        if manifest is not None:
            return load_manifest(manifest)
        if path.is_file():
            return load_manifest(path)
        if (path / MANIFEST_NAME).is_file():
            return load_manifest(path / MANIFEST_NAME)
    except ManifestError as exc:
        _fail(str(exc))
    found = discover(path)
    if not found.surfaces:
        _fail(f"no {MANIFEST_NAME} in {path} and no surfaces could be discovered; run `ai-disclosure-check init`")
    err.print(
        f"[yellow]No {MANIFEST_NAME}; checking {len(found.surfaces)} discovered surface(s). "
        f"Run `ai-disclosure-check init {path}` to save and edit them.[/yellow]"
    )
    return found


def _print_report(report: Report, fail_on: str, brief: bool) -> None:
    source = report.manifest_source.name if report.manifest_source else "discovered surfaces"
    console.print(f"[bold]ai-disclosure-check[/bold] {report.root.name} ({source})")
    table = Table(show_edge=False, pad_edge=False, header_style="bold")
    for col in ("Surface", "Type", "Article", "Checked", "Findings", "Result"):
        table.add_column(col)
    for r in report.results:
        status = r.status(fail_on)
        table.add_row(
            escape(r.surface.id),
            r.surface.type,
            ARTICLE_FOR_TYPE[r.surface.type],
            checked_label(r),
            str(len(r.findings)),
            f"[{'green' if status == 'PASS' else 'red'}]{status}[/]",
        )
    console.print(table)
    findings = report.findings
    if findings:
        console.print()
        shown = findings if not brief else [f for f in findings if f.severity in ("critical", "high")]
        for f in shown:
            style = SEV_STYLE[f.severity]
            console.print(
                f"[{style}]{f.severity.upper():<6}[/] {f.rule} [bold]{escape(f.location)}[/bold] {RULES[f.rule].title}"
            )
            console.print(Padding(Text(f.message, style="dim" if brief else ""), (0, 0, 0, 7)))
        if brief and len(shown) < len(findings):
            console.print(f"[dim]... and {len(findings) - len(shown)} medium or low findings (drop --brief)[/dim]")
    if not brief:
        passed = [(r.surface.id, p) for r in report.results for p in r.passed]
        if passed:
            console.print()
            for sid, p in passed:
                console.print(f"[green]PASS[/green]   {sid}: {escape(p)}")
    for r in report.results:
        for e in r.errors:
            err.print(f"[yellow]warning:[/yellow] {r.surface.id}: {escape(e)}")
    console.print()
    console.print(f"[bold]{counts_line(report, fail_on)}[/bold]")


@app.callback(invoke_without_command=True)
def _main(version: bool = typer.Option(False, "--version", help="Show the version and exit.")) -> None:
    if version:
        console.print(f"ai-disclosure-check {__version__}")
        raise typer.Exit()


@app.command()
def check(
    path: Path = typer.Argument(Path("."), help=f"Project folder (with {MANIFEST_NAME}) or a manifest file."),
    manifest: Path | None = typer.Option(None, "--manifest", "-m", help="Manifest to use instead."),
    fail_on: str = typer.Option(
        "high", help="Exit 1 if any finding is at or above: critical, high, medium, low, never."
    ),
    md: Path | None = typer.Option(None, "--md", help="Write a Markdown report."),
    html_out: Path | None = typer.Option(None, "--html", help="Write a single-file HTML report."),
    sarif: Path | None = typer.Option(None, "--sarif", help="Write SARIF 2.1.0 for code scanning."),
    json_out: Path | None = typer.Option(None, "--json", help="Write the result as JSON."),
    brief: bool = typer.Option(False, help="Show only high and critical findings, and no passes."),
) -> None:
    """Check every surface in the manifest and report each gap with its file and line."""
    if fail_on not in FAIL_CHOICES:
        _fail(f"--fail-on must be one of {', '.join(FAIL_CHOICES)}")
    report = run_checks(_load(path, manifest))
    _print_report(report, fail_on, brief)
    outputs = [
        (md, lambda: render_markdown(report, fail_on)),
        (html_out, lambda: render_html(report, fail_on)),
        (sarif, lambda: render_sarif(report)),
        (json_out, lambda: json.dumps(as_dict(report, fail_on), indent=2)),
    ]
    for target, render in outputs:
        if target is not None:
            target.write_text(render(), encoding="utf-8")
            console.print(f"wrote {target}")
    if any(at_or_above(f.severity, fail_on) for f in report.findings):
        raise typer.Exit(1)


@app.command()
def init(
    path: Path = typer.Argument(Path("."), help="Project folder to look through."),
    write: bool = typer.Option(False, "--write", help=f"Save the draft as {MANIFEST_NAME} in the folder."),
    force: bool = typer.Option(False, help=f"Overwrite an existing {MANIFEST_NAME}."),
) -> None:
    """Propose a manifest from file names and contents. Review it before relying on it."""
    if not path.is_dir():
        _fail(f"{path} is not a folder")
    found = discover(path)
    if not found.surfaces:
        _fail("no chatbot, voice, generated-media or published-text files were recognised")
    text = manifest_yaml(found)
    target = path / MANIFEST_NAME
    if not write:
        typer.echo(text, nl=False)
        return
    if target.exists() and not force:
        _fail(f"{target} already exists (use --force to overwrite)")
    target.write_text(text, encoding="utf-8")
    console.print(f"wrote {target} with {len(found.surfaces)} surface(s)")


@app.command()
def inspect(files: list[Path] = typer.Argument(..., help="Images, audio or video files.")) -> None:
    """Show the provenance marks found in media files."""
    code = 0
    for f in files:
        if not f.is_file():
            err.print(f"[red]error:[/red] {escape(str(f))} is not a file")
            code = 2
            continue
        m = read_marks(f)
        console.print(f"[bold]{escape(f.name)}[/bold]")
        if not m.supported:
            console.print(f"  format .{m.format} is not supported")
            continue
        if m.error:
            console.print(f"  unreadable: {escape(m.error)}")
            continue
        console.print(f"  C2PA: {escape(m.c2pa_where) or 'none'}")
        console.print(f"  XMP: {'yes' if m.xmp else 'none'}")
        if m.source_types:
            verdict = "[green]generated[/green]" if m.declares_generated else "[red]not generated[/red]"
            console.print(f"  source type: {', '.join(m.source_types)} ({verdict})")
        else:
            hint = f" (only generator settings in {escape(m.generator_hint)})" if m.generator_hint else ""
            console.print(f"  source type: not declared{hint}")
    console.print(
        f"[dim]Generated types: {', '.join(sorted(GENERATED_TYPES))}. C2PA signatures are not validated.[/dim]"
    )
    raise typer.Exit(code)


@app.command()
def rules() -> None:
    """List the rules, their default severity and the Article 50 paragraph each supports."""
    table = Table(show_edge=False, pad_edge=False, header_style="bold")
    for col in ("Rule", "Severity", "Article", "Title"):
        table.add_column(col)
    for rule in sorted(RULES.values(), key=lambda r: r.id):
        table.add_row(rule.id, f"[{SEV_STYLE[rule.severity]}]{rule.severity}[/]", rule.article, rule.title)
    console.print(table)


def main() -> None:
    app()


__all__ = ["app", "main"]
