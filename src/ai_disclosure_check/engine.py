"""Run the checks for each surface and collect findings."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .htmlscan import scan_html
from .manifest import CONFIG_SUFFIXES, HTML_SUFFIXES, MEDIA_SUFFIXES, TEXT_SUFFIXES, Manifest, Surface
from .media import GENERATED_TYPES, read_marks
from .phrases import find_deception, find_disclosure, find_label
from .rules import RULES, SEVERITY_RANK, at_or_above

ARTICLE_FOR_TYPE = {
    "chatbot": "Art. 50(1)",
    "voicebot": "Art. 50(1)",
    "synthetic-media": "Art. 50(2)",
    "published-text": "Art. 50(4)",
}
GREETING_KEYS = {
    "greeting", "greetings", "greetingmessage", "welcome", "welcomemessage", "welcometext", "firstmessage",
    "opening", "openingmessage", "openingprompt", "intro", "intromessage", "initialmessage", "startmessage",
}  # fmt: skip
SPOKEN_KEYS = {"say", "prompt", "tts", "speak", "playtext", "message", "text"}
INSTRUCTION_KEYS = {
    "system", "systemprompt", "systemmessage", "instructions", "persona", "guidelines", "policy", "rules",
}  # fmt: skip
LANG_CODE = re.compile(r"^[a-z]{2}(?:[-_][A-Za-z]{2})?$")
COMMENT = re.compile(r"<!--.*?-->", re.S)


@dataclass
class Finding:
    rule: str
    surface: str
    file: str
    line: int
    message: str

    @property
    def location(self) -> str:
        """file:line, or just the path when the finding is about a whole file or folder (line 0)."""
        return f"{self.file}:{self.line}" if self.line > 0 else self.file

    @property
    def severity(self) -> str:
        return RULES[self.rule].severity

    @property
    def article(self) -> str:
        return RULES[self.rule].article

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "article": self.article,
            "surface": self.surface,
            "file": self.file,
            "line": self.line,
            "message": self.message,
        }


@dataclass
class SurfaceResult:
    surface: Surface
    files_checked: int = 0
    items: int = 0
    findings: list[Finding] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def status(self, fail_on: str) -> str:
        """FAIL when a finding is at or above the threshold. `never` only turns off the exit code,
        so surfaces are still marked at `high`."""
        threshold = "high" if fail_on == "never" else fail_on
        return "FAIL" if any(at_or_above(f.severity, threshold) for f in self.findings) else "PASS"


@dataclass
class Report:
    root: Path
    manifest_source: Path | None
    results: list[SurfaceResult]

    @property
    def findings(self) -> list[Finding]:
        order = {r.surface.id: n for n, r in enumerate(self.results)}
        out = [f for r in self.results for f in r.findings]
        return sorted(out, key=lambda f: (-SEVERITY_RANK[f.severity], order[f.surface], f.file, f.line))


def _norm(key: Any) -> str:
    return re.sub(r"[-_\s]", "", str(key)).lower()


def _lang(code: str | None, default: str) -> str:
    if not code:
        return default
    return code.replace("_", "-").split("-")[0].lower()


def _file_lang(path: Path, languages: list[str]) -> str | None:
    for part in [*path.stem.replace("_", ".").replace("-", ".").split("."), path.parent.name]:
        if part.lower() in languages:
            return part.lower()
    return None


@dataclass
class _Text:
    text: str
    file: str
    line: int


@dataclass
class _Opening(_Text):
    lang: str
    phrase: str | None


class _Conversation:
    def __init__(self, surface: Surface, manifest: Manifest) -> None:
        self.surface = surface
        self.manifest = manifest
        self.languages = [lang.lower() for lang in surface.languages]
        self.default = self.languages[0] if self.languages else manifest.default_language
        self.openings: list[_Opening] = []
        self.elsewhere: list[tuple[_Text, str]] = []
        self.hidden: list[tuple[_Text, str, str]] = []
        self.deceptions: list[_Text] = []

    def rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.manifest.root).as_posix()
        except ValueError:
            return path.as_posix()

    def disclosure(self, text: str) -> str | None:
        return find_disclosure(text, self.manifest.disclosure_phrases)

    # ---- YAML and JSON
    def config(self, path: Path, source: str) -> None:
        node = yaml.compose(source)
        if node is None:
            return
        file_lang = _file_lang(path, self.languages)
        rel = self.rel(path)
        strings: list[tuple[list[str], str, int]] = []

        def walk(n: yaml.Node, keys: list[str]) -> None:
            if isinstance(n, yaml.MappingNode):
                for k, v in n.value:
                    walk(v, [*keys, str(k.value)])
            elif isinstance(n, yaml.SequenceNode):
                for v in n.value:
                    walk(v, keys)
            elif isinstance(n, yaml.ScalarNode) and n.tag.endswith(":str") and n.value.strip():
                line = n.start_mark.line + 1 + (1 if n.style in ("|", ">") else 0)
                strings.append((keys, n.value, line))

        walk(node, [])
        has_greeting = any(any(_norm(k) in GREETING_KEYS for k in keys) for keys, _, _ in strings)
        spoken_fallback_used = False
        for keys, value, line in strings:
            normed = [_norm(k) for k in keys]
            deception = find_deception(value)
            if deception:
                offset = value[: value.find(deception)].count("\n") if deception in value else 0
                self.deceptions.append(_Text(deception, rel, line + offset))
            if any(k in INSTRUCTION_KEYS for k in normed):
                continue  # instructions to the model, not words people see
            phrase = self.disclosure(value)
            is_opening = False
            lang = file_lang or self.default
            if any(k in GREETING_KEYS for k in normed):
                is_opening = True
                after = normed[next(i for i, k in enumerate(normed) if k in GREETING_KEYS) + 1 :]
                for k in after:
                    if LANG_CODE.match(k):
                        lang = _lang(k, self.default)
            elif (
                self.surface.type == "voicebot"
                and not has_greeting
                and not spoken_fallback_used
                and normed
                and normed[-1] in SPOKEN_KEYS
            ):
                is_opening = spoken_fallback_used = True
            if is_opening:
                self.openings.append(_Opening(value, rel, line, lang, phrase))
            elif phrase:
                self.elsewhere.append((_Text(value, rel, line), phrase))

    # ---- HTML templates
    def html(self, path: Path, source: str) -> None:
        rel = self.rel(path)
        runs, _ = scan_html(source)
        for run in runs:
            phrase = self.disclosure(run.text)
            if run.in_widget and run.visible:
                self.openings.append(_Opening(run.text, rel, run.line, _lang(run.lang, self.default), phrase))
            elif phrase and run.visible:
                self.elsewhere.append((_Text(run.text, rel, run.line), phrase))
            elif phrase:
                how = {"comment": "an HTML comment", "attribute": "an attribute only"}.get(run.how, "a hidden element")
                self.hidden.append((_Text(run.text, rel, run.line), phrase, how))
        self.lines(path, source)

    # ---- prompts and scripts: only checked for pass-as-human instructions
    def lines(self, path: Path, source: str) -> None:
        rel = self.rel(path)
        for n, line in enumerate(source.splitlines(), 1):
            deception = find_deception(line)
            if deception:
                self.deceptions.append(_Text(deception, rel, n))

    def run(self, result: SurfaceResult) -> None:
        for path in self.surface.files():
            suffix = path.suffix.lower()
            if suffix not in CONFIG_SUFFIXES | HTML_SUFFIXES | TEXT_SUFFIXES:
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                result.errors.append(f"{self.rel(path)}: could not read ({exc})")
                continue
            result.files_checked += 1
            try:
                if suffix in CONFIG_SUFFIXES:
                    self.config(path, source)
                elif suffix in HTML_SUFFIXES:
                    self.html(path, source)
                else:
                    self.lines(path, source)
            except yaml.YAMLError as exc:
                result.errors.append(f"{self.rel(path)}: not valid YAML or JSON ({str(exc).splitlines()[0]})")
                self.lines(path, source)
        self.judge(result)

    def judge(self, result: SurfaceResult) -> None:
        sid = self.surface.id
        seen: set[tuple[str, int]] = set()
        for d in self.deceptions:
            if (d.file, d.line) not in seen:
                seen.add((d.file, d.line))
                result.findings.append(Finding("ADC105", sid, d.file, d.line, f'Instruction: "{_clip(d.text)}"'))
        languages = list(dict.fromkeys([*self.languages, *(o.lang for o in self.openings)]))
        result.items = len(languages)
        if not self.openings:
            where = self.rel(self.surface.paths[0])
            result.findings.append(
                Finding("ADC106", sid, where, 0, "No greeting, first prompt or chat widget text was found.")
            )
            return
        for lang in languages:
            ops = [o for o in self.openings if o.lang == lang]
            disclosed = next((o for o in ops if o.phrase), None)
            if disclosed:
                result.passed.append(f'{lang}: "{_clip(disclosed.phrase or "")}" at {disclosed.file}:{disclosed.line}')
                continue
            if not ops:
                result.findings.append(
                    Finding(
                        "ADC103",
                        sid,
                        self.rel(self.surface.paths[0]),
                        0,
                        f"Declared language '{lang}' has no opening message.",
                    )
                )
                continue
            first = next((o for o in ops if len(o.text.split()) >= 4), ops[0])
            label = f'{lang} opening "{_clip(first.text)}"'
            if self.elsewhere:
                other, phrase = self.elsewhere[0]
                result.findings.append(
                    Finding(
                        "ADC102",
                        sid,
                        first.file,
                        first.line,
                        f'{label} has no disclosure; "{_clip(phrase)}" appears only at {other.file}:{other.line}.',
                    )
                )
            elif self.hidden:
                other, phrase, how = self.hidden[0]
                result.findings.append(
                    Finding(
                        "ADC104",
                        sid,
                        other.file,
                        other.line,
                        f'"{_clip(phrase)}" is in {how}; {label} at {first.file}:{first.line} says nothing.',
                    )
                )
            else:
                result.findings.append(Finding("ADC101", sid, first.file, first.line, f"{label} has no disclosure."))


def _clip(text: str, n: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _check_media(surface: Surface, manifest: Manifest, result: SurfaceResult) -> None:
    for path in surface.files():
        if path.suffix.lower() not in MEDIA_SUFFIXES:
            continue
        rel = path.relative_to(manifest.root).as_posix()
        result.files_checked += 1
        result.items += 1
        marks = read_marks(path)
        sid = surface.id
        if not marks.supported:
            result.findings.append(Finding("ADC205", sid, rel, 0, f"Can't read marks in .{marks.format} files."))
            continue
        if marks.error:
            result.findings.append(Finding("ADC205", sid, rel, 0, f"Could not read the file: {marks.error}."))
            continue
        declared = marks.source_types
        c2pa_generated = [t for t in marks.c2pa_source_types if t in GENERATED_TYPES]
        xmp_generated = [t for t in marks.xmp_source_types if t in GENERATED_TYPES]
        if declared and not marks.declares_generated:
            result.findings.append(
                Finding(
                    "ADC204", sid, rel, 0, f"Declares digital source type {', '.join(declared)}, not a generated one."
                )
            )
        elif marks.c2pa and (c2pa_generated or marks.remote_manifest):
            what = ", ".join(c2pa_generated) or "source type not read"
            result.passed.append(f"{rel}: C2PA in {marks.c2pa_where} ({what})")
        elif marks.c2pa:
            extra = f"; {', '.join(xmp_generated)} is declared only in XMP" if xmp_generated else ""
            result.findings.append(
                Finding(
                    "ADC203",
                    sid,
                    rel,
                    0,
                    f"C2PA manifest in {marks.c2pa_where} declares no generated source type{extra}.",
                )
            )
        elif xmp_generated:
            result.findings.append(
                Finding("ADC202", sid, rel, 0, f"Only XMP metadata ({', '.join(xmp_generated)}); no C2PA manifest.")
            )
        else:
            note = (
                f" Generator settings in {marks.generator_hint} are not a recognised mark."
                if marks.generator_hint
                else ""
            )
            result.findings.append(Finding("ADC201", sid, rel, 0, f"No C2PA manifest and no XMP source type.{note}"))


FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.S)
TRUE_VALUES = {"true", "yes", "full", "partial", "assisted", "1"}


def _front_matter(source: str) -> tuple[dict[str, Any] | None, str, str]:
    m = FRONT_MATTER.match(source)
    if not m:
        return None, "", source
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None, m.group(1), source[m.end() :]
    return (data if isinstance(data, dict) else None), m.group(1), source[m.end() :]


def _key_line(front: str, key: str) -> int:
    for n, line in enumerate(front.splitlines(), 2):
        if re.match(rf"\s*{re.escape(key)}\s*:", line):
            return n
    return 1


def _check_text(surface: Surface, manifest: Manifest, result: SurfaceResult) -> None:
    template_label = None
    if surface.template is not None:
        runs, _ = scan_html(surface.template.read_text(encoding="utf-8"))
        for run in runs:
            if run.visible and (template_label := find_label(run.text, manifest.label_phrases)):
                break
    sid = surface.id
    for path in surface.files():
        if path.suffix.lower() not in (".md", ".markdown"):
            continue
        rel = path.relative_to(manifest.root).as_posix()
        result.files_checked += 1
        result.items += 1
        source = path.read_text(encoding="utf-8")
        data, front, body = _front_matter(source)
        if data is None or "ai_generated" not in data:
            result.findings.append(Finding("ADC303", sid, rel, 1, "No ai_generated field in the front matter."))
            continue
        flag = str(data["ai_generated"]).strip().lower()
        line = _key_line(front, "ai_generated")
        if flag not in TRUE_VALUES:
            result.passed.append(f"{rel}: declared not AI-generated")
            continue
        if not surface.public_interest:
            result.passed.append(f"{rel}: surface is not public-interest text")
            continue
        plain = re.sub(r"[_*`]", " ", COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), body))
        label = find_label(plain, manifest.label_phrases)
        if label:
            offset = len(source) - len(body)
            body_line = source.count("\n", 0, offset + plain.find(label)) + 1
            result.passed.append(f'{rel}: labelled "{_clip(label)}" at line {body_line}')
            continue
        if template_label:
            result.passed.append(f'{rel}: labelled by template ("{_clip(template_label)}")')
            continue
        review_key = next((k for k in ("editorial_review", "reviewed_by", "editor") if k in data), None)
        if review_key:
            review = data[review_key]
            name = review.get("editor") or review.get("by") if isinstance(review, dict) else review
            if isinstance(name, str) and name.strip():
                result.passed.append(f"{rel}: editorial responsibility held by {name.strip()}")
            else:
                result.findings.append(
                    Finding(
                        "ADC302",
                        sid,
                        rel,
                        _key_line(front, review_key),
                        f"'{review_key}' is set but names no editor.",
                    )
                )
            continue
        result.findings.append(
            Finding("ADC301", sid, rel, line, "ai_generated is set, but there is no label and no named editor.")
        )


def run_checks(manifest: Manifest) -> Report:
    results = []
    for surface in manifest.surfaces:
        result = SurfaceResult(surface)
        if surface.type in ("chatbot", "voicebot"):
            _Conversation(surface, manifest).run(result)
        elif surface.type == "synthetic-media":
            _check_media(surface, manifest, result)
        else:
            _check_text(surface, manifest, result)
        result.findings.sort(key=lambda f: (-SEVERITY_RANK[f.severity], f.file, f.line))
        results.append(result)
    return Report(manifest.root, manifest.source, results)
