"""The command line, run on the bundled example."""

import json

from typer.testing import CliRunner

from ai_disclosure_check.cli import app
from tests.conftest import EXAMPLE

runner = CliRunner()


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


def test_example_check_fails_on_high_findings_and_lists_them(tmp_path):
    result = run("check", EXAMPLE, "--json", tmp_path / "r.json")
    assert result.exit_code == 1, result.output
    assert "6 surfaces: 2 pass, 4 fail; 13 findings (6 high, 6 medium, 1 low)" in result.output
    assert "chat/system-prompt.txt:7" in result.output
    data = json.loads((tmp_path / "r.json").read_text())
    status = {s["id"]: s["status"] for s in data["surfaces"]}
    assert status == {
        "web-chat": "FAIL",
        "broker-assistant": "FAIL",
        "quote-helper": "PASS",
        "claims-line": "PASS",
        "marketing-media": "FAIL",
        "newsroom": "FAIL",
    }


def test_fail_on_controls_the_exit_code():
    gate_off = run("check", EXAMPLE, "--fail-on", "never")
    assert gate_off.exit_code == 0 and "2 pass, 4 fail" in gate_off.output
    assert run("check", EXAMPLE, "--fail-on", "critical").exit_code == 0
    assert run("check", EXAMPLE, "--fail-on", "medium").exit_code == 1
    assert run("check", EXAMPLE, "--fail-on", "sometimes").exit_code == 2


def test_reports_are_written(tmp_path):
    out = {k: tmp_path / f"r.{k}" for k in ("md", "html", "sarif")}
    run("check", EXAMPLE, "--md", out["md"], "--html", out["html"], "--sarif", out["sarif"], "--fail-on", "never")
    html = out["html"].read_text()
    assert html.startswith("<!doctype html>") and "<script" not in html and "ADC105" in html
    assert "| web-chat | chatbot |" in out["md"].read_text()
    sarif = json.loads(out["sarif"].read_text())
    results = sarif["runs"][0]["results"]
    assert sarif["version"] == "2.1.0" and len(results) == 13
    prompt = next(r for r in results if r["ruleId"] == "ADC105")
    assert prompt["locations"][0]["physicalLocation"]["region"]["startLine"] == 7
    media = next(r for r in results if r["ruleId"] == "ADC201")
    assert "region" not in media["locations"][0]["physicalLocation"]


def test_check_without_manifest_uses_discovery(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "bot.yaml").write_text("greeting: Hello there!\n")
    result = run("check", tmp_path)
    assert result.exit_code == 1
    assert "ADC101" in result.output and "discovered" in result.output


def test_init_drafts_a_manifest_and_will_not_overwrite(tmp_path):
    (tmp_path / "chat").mkdir()
    (tmp_path / "chat" / "bot.yaml").write_text("greeting: Hi, I'm an AI assistant.\n")
    printed = run("init", tmp_path)
    assert printed.exit_code == 0 and "type: chatbot" in printed.output
    assert run("init", tmp_path, "--write").exit_code == 0
    assert (tmp_path / "disclosure.yaml").exists()
    assert run("init", tmp_path, "--write").exit_code == 2
    assert run("check", tmp_path).exit_code == 0


def test_inspect_and_rules():
    media = EXAMPLE / "media" / "generated"
    result = run("inspect", media / "hero-family.png", media / "office-scene.jpg")
    assert result.exit_code == 0
    assert "PNG caBX chunk" in result.output and "trainedAlgorithmicMedia" in result.output
    listing = run("rules")
    assert listing.exit_code == 0 and listing.output.count("ADC") == 14


def test_missing_path_is_a_usage_error(tmp_path):
    assert run("check", tmp_path / "nope").exit_code == 2
