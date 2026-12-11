"""Write a check result as Markdown, single-file HTML, SARIF or JSON."""

from __future__ import annotations

import html
import json
from collections import Counter
from typing import Any

from . import __version__
from .engine import ARTICLE_FOR_TYPE, Report, SurfaceResult
from .rules import RULES, SEVERITY_RANK

UNITS = {"chatbot": "language", "voicebot": "language", "synthetic-media": "file", "published-text": "article"}
SARIF_LEVEL = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}


def checked_label(r: SurfaceResult) -> str:
    unit = UNITS[r.surface.type]
    return f"{r.items} {unit}{'' if r.items == 1 else 's'}"


def counts_line(report: Report, fail_on: str) -> str:
    results = report.results
    failed = sum(1 for r in results if r.status(fail_on) == "FAIL")
    findings = report.findings
    by_sev = Counter(f.severity for f in findings)
    parts = [f"{by_sev[s]} {s}" for s in sorted(by_sev, key=lambda s: -SEVERITY_RANK[s])]
    detail = f" ({', '.join(parts)})" if parts else ""
    return (
        f"{len(results)} surface{'' if len(results) == 1 else 's'}: {len(results) - failed} pass, {failed} fail; "
        f"{len(findings)} finding{'' if len(findings) == 1 else 's'}{detail}"
    )


def as_dict(report: Report, fail_on: str) -> dict[str, Any]:
    return {
        "tool": "ai-disclosure-check",
        "version": __version__,
        "root": str(report.root),
        "manifest": str(report.manifest_source) if report.manifest_source else None,
        "fail_on": fail_on,
        "summary": counts_line(report, fail_on),
        "surfaces": [
            {
                "id": r.surface.id,
                "type": r.surface.type,
                "article": ARTICLE_FOR_TYPE[r.surface.type],
                "status": r.status(fail_on),
                "checked": checked_label(r),
                "findings": [f.as_dict() for f in r.findings],
                "passed": r.passed,
                "errors": r.errors,
            }
            for r in report.results
        ],
    }


def render_markdown(report: Report, fail_on: str) -> str:
    out = [
        "# AI disclosure check",
        "",
        f"**{counts_line(report, fail_on)}.** Failing means a finding at or above "
        f"`{fail_on if fail_on != 'never' else 'high'}`.",
        "",
        "| Surface | Type | Article | Checked | Findings | Result |",
        "|---|---|---|---|---|---|",
    ]
    for r in report.results:
        out.append(
            f"| {r.surface.id} | {r.surface.type} | {ARTICLE_FOR_TYPE[r.surface.type]} | {checked_label(r)} "
            f"| {len(r.findings)} | **{r.status(fail_on)}** |"
        )
    for r in report.results:
        out += ["", f"## {r.surface.id} ({r.surface.type})", ""]
        if r.findings:
            out += ["| Severity | Rule | Location | Finding |", "|---|---|---|---|"]
            for f in r.findings:
                msg = f.message.replace("|", "\\|")
                out.append(f"| {f.severity} | {f.rule} | `{f.location}` | {RULES[f.rule].title}. {msg} |")
        else:
            out.append("No findings.")
        if r.passed:
            out += ["", "Passed:", ""] + [f"- {p}" for p in r.passed]
        if r.errors:
            out += ["", "Could not check:", ""] + [f"- {e}" for e in r.errors]
    used = sorted({f.rule for f in report.findings})
    if used:
        out += ["", "## Rules", "", "| Rule | Article | Why it matters |", "|---|---|---|"]
        out += [f"| {RULES[u].id} {RULES[u].title} | {RULES[u].article} | {RULES[u].why} |" for u in used]
    out += [
        "",
        "This report reads the files as they are; it is not legal advice. C2PA signatures are not validated.",
        "",
    ]
    return "\n".join(out)


CSS = """
:root{--bg:#faf8f4;--ink:#1f1d1a;--muted:#6b665e;--line:#e3ded4;--card:#fff;--high:#b3261e;--med:#a15c00;--low:#365f8c;--ok:#2e6b3a}
@media (prefers-color-scheme:dark){:root{--bg:#191816;--ink:#ece8e1;--muted:#a39e95;--line:#38352f;--card:#22201d;--high:#ff8a80;--med:#f0b35a;--low:#8fb4e0;--ok:#86c99a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1040px;margin:0 auto;padding:32px 16px 64px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 8px}
.sub{color:var(--muted);margin:0 0 24px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}.card b{display:block;font-size:28px}
.card span{color:var(--muted);font-size:13px}.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;word-break:break-all}.sev{font-weight:600;font-size:12px;text-transform:uppercase}
.critical,.high{color:var(--high)}.medium{color:var(--med)}.low{color:var(--low)}.PASS{color:var(--ok);font-weight:700}.FAIL{color:var(--high);font-weight:700}
ul{margin:6px 0 0;padding-left:20px}.muted{color:var(--muted)}footer{margin-top:40px;color:var(--muted);font-size:13px}
"""


def render_html(report: Report, fail_on: str) -> str:
    e = html.escape
    findings = report.findings
    by_sev = Counter(f.severity for f in findings)
    failed = sum(1 for r in report.results if r.status(fail_on) == "FAIL")
    cards = [
        (len(report.results), "surfaces checked"),
        (failed, f"surfaces failing at {fail_on if fail_on != 'never' else 'high'} or above"),
        (by_sev["high"] + by_sev["critical"], "high findings"),
        (by_sev["medium"], "medium findings"),
        (by_sev["low"], "low findings"),
    ]
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>AI disclosure check</title><style>{CSS}</style></head><body><main>",
        "<h1>AI disclosure check</h1>",
        f"<p class='sub'>{e(counts_line(report, fail_on))}. EU AI Act Article 50 transparency duties.</p>",
        "<div class='cards'>"
        + "".join(f"<div class='card'><b>{n}</b><span>{e(t)}</span></div>" for n, t in cards)
        + "</div>",
        "<div class='wrap'><table><tr><th>Surface</th><th>Type</th><th>Article</th><th>Checked</th><th>Findings</th><th>Result</th></tr>",
    ]
    for r in report.results:
        status = r.status(fail_on)
        parts.append(
            f"<tr><td><a href='#s-{e(r.surface.id)}'>{e(r.surface.id)}</a></td><td>{e(r.surface.type)}</td>"
            f"<td>{e(ARTICLE_FOR_TYPE[r.surface.type])}</td><td>{e(checked_label(r))}</td>"
            f"<td>{len(r.findings)}</td><td class='{status}'>{status}</td></tr>"
        )
    parts.append("</table></div>")
    for r in report.results:
        status = r.status(fail_on)
        parts.append(f"<h2 id='s-{e(r.surface.id)}'>{e(r.surface.id)} <span class='{status}'>{status}</span></h2>")
        parts.append(
            f"<p class='muted'>{e(r.surface.type)}, {e(ARTICLE_FOR_TYPE[r.surface.type])}, {e(checked_label(r))} checked</p>"
        )
        if r.findings:
            parts.append(
                "<div class='wrap'><table><tr><th>Severity</th><th>Rule</th><th>Location</th><th>Finding</th></tr>"
            )
            for f in r.findings:
                parts.append(
                    f"<tr><td class='sev {f.severity}'>{f.severity}</td><td>{f.rule}<br><span class='muted'>{e(f.article)}</span></td>"
                    f"<td><code>{e(f.location)}</code></td><td><b>{e(RULES[f.rule].title)}.</b> {e(f.message)}</td></tr>"
                )
            parts.append("</table></div>")
        else:
            parts.append("<p>No findings.</p>")
        if r.passed:
            parts.append("<p class='muted'>Passed:</p><ul>" + "".join(f"<li>{e(p)}</li>" for p in r.passed) + "</ul>")
        if r.errors:
            parts.append(
                "<p class='muted'>Could not check:</p><ul>" + "".join(f"<li>{e(x)}</li>" for x in r.errors) + "</ul>"
            )
    used = sorted({f.rule for f in findings})
    if used:
        parts.append(
            "<h2>Rules in this report</h2><div class='wrap'><table><tr><th>Rule</th><th>Article</th><th>Why it matters</th></tr>"
        )
        for u in used:
            rule = RULES[u]
            parts.append(f"<tr><td>{rule.id} {e(rule.title)}</td><td>{e(rule.article)}</td><td>{e(rule.why)}</td></tr>")
        parts.append("</table></div>")
    parts.append(
        f"<footer>ai-disclosure-check {__version__}. Reads files as they are; not legal advice. "
        "C2PA signatures are not validated.</footer></main></body></html>"
    )
    return "\n".join(parts)


def render_sarif(report: Report) -> str:
    used = sorted({f.rule for f in report.findings})
    rules = [
        {
            "id": u,
            "name": RULES[u].title,
            "shortDescription": {"text": RULES[u].title},
            "fullDescription": {"text": RULES[u].why},
            "help": {"text": f"{RULES[u].why} ({RULES[u].article} EU AI Act)"},
            "defaultConfiguration": {"level": SARIF_LEVEL[RULES[u].severity]},
            "properties": {"tags": ["eu-ai-act", "transparency"], "article": RULES[u].article},
        }
        for u in used
    ]
    results = [
        {
            "ruleId": f.rule,
            "ruleIndex": used.index(f.rule),
            "level": SARIF_LEVEL[f.severity],
            "message": {"text": f"{RULES[f.rule].title}. {f.message} [{f.surface}]"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": f.file, "uriBaseId": "SRCROOT"},
                        **({"region": {"startLine": f.line}} if f.line > 0 else {}),
                    }
                }
            ],
        }
        for f in report.findings
    ]
    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ai-disclosure-check",
                        "version": __version__,
                        "informationUri": "https://github.com/sumankrsh/ai-disclosure-check",
                        "rules": rules,
                    }
                },
                "originalUriBaseIds": {"SRCROOT": {"uri": report.root.as_uri() + "/"}},
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)
