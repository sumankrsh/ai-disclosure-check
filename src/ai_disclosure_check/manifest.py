"""The disclosure manifest (disclosure.yaml): which surfaces exist and where their files live.

Without a manifest, `discover` proposes one from file names and contents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .htmlscan import scan_html
from .phrases import compile_extra

MANIFEST_NAME = "disclosure.yaml"
SURFACE_TYPES = ("chatbot", "voicebot", "synthetic-media", "published-text")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox", ".mypy_cache"}

MEDIA_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".wav",
    ".mp3",
    ".mp4",
    ".m4a",
    ".mov",
    ".gif",
    ".svg",
    ".avif",
    ".heic",
}
HTML_SUFFIXES = {".html", ".htm", ".jinja", ".j2", ".njk", ".hbs", ".liquid"}
CONFIG_SUFFIXES = {".yaml", ".yml", ".json"}
TEXT_SUFFIXES = {".txt", ".md", ".prompt", ".ssml", ".xml"}


class ManifestError(ValueError):
    pass


@dataclass
class Surface:
    id: str
    type: str
    paths: list[Path]
    name: str = ""
    languages: list[str] = field(default_factory=list)
    template: Path | None = None
    public_interest: bool = True
    discovered: bool = False

    def files(self) -> list[Path]:
        out: list[Path] = []
        for p in self.paths:
            if p.is_file():
                out.append(p)
            elif p.is_dir():
                out.extend(f for f in sorted(p.rglob("*")) if f.is_file() and not (set(f.parts) & SKIP_DIRS))
        return sorted(dict.fromkeys(out))


@dataclass
class Manifest:
    root: Path
    surfaces: list[Surface]
    default_language: str = "en"
    disclosure_phrases: list[re.Pattern[str]] = field(default_factory=list)
    label_phrases: list[re.Pattern[str]] = field(default_factory=list)
    source: Path | None = None


def _as_list(value: Any, what: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    raise ManifestError(f"{what} must be a string or a list of strings")


def load_manifest(path: Path) -> Manifest:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ManifestError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError(f"{path}: expected a mapping at the top level")
    root = path.parent
    default_language = str(data.get("default_language", "en"))
    raw_surfaces = data.get("surfaces")
    if not isinstance(raw_surfaces, list) or not raw_surfaces:
        raise ManifestError(f"{path}: 'surfaces' must be a non-empty list")
    surfaces: list[Surface] = []
    seen: set[str] = set()
    for n, raw in enumerate(raw_surfaces, 1):
        if not isinstance(raw, dict):
            raise ManifestError(f"{path}: surface {n} must be a mapping")
        sid = str(raw.get("id") or "").strip()
        if not sid:
            raise ManifestError(f"{path}: surface {n} has no id")
        if sid in seen:
            raise ManifestError(f"{path}: surface id {sid!r} is used twice")
        seen.add(sid)
        stype = raw.get("type")
        if stype not in SURFACE_TYPES:
            raise ManifestError(f"{path}: surface {sid!r} has type {stype!r}; use one of {', '.join(SURFACE_TYPES)}")
        rel_paths = _as_list(raw.get("paths"), f"surface {sid!r} paths")
        if not rel_paths:
            raise ManifestError(f"{path}: surface {sid!r} lists no paths")
        paths = []
        for rel in rel_paths:
            p = (root / rel).resolve()
            if not p.exists():
                raise ManifestError(f"{path}: surface {sid!r}: {rel} does not exist")
            paths.append(p)
        template = None
        if raw.get("template"):
            template = (root / str(raw["template"])).resolve()
            if not template.is_file():
                raise ManifestError(f"{path}: surface {sid!r}: template {raw['template']} does not exist")
        surfaces.append(
            Surface(
                id=sid,
                type=stype,
                paths=paths,
                name=str(raw.get("name", "")),
                languages=_as_list(raw.get("languages"), f"surface {sid!r} languages") or [default_language],
                template=template,
                public_interest=bool(raw.get("public_interest", True)),
            )
        )
    try:
        disclosure = compile_extra(_as_list(data.get("disclosure_phrases"), "disclosure_phrases"))
        labels = compile_extra(_as_list(data.get("label_phrases"), "label_phrases"))
    except ValueError as exc:
        raise ManifestError(f"{path}: {exc}") from exc
    return Manifest(root.resolve(), surfaces, default_language, disclosure, labels, path)


# ---------------------------------------------------------------- discovery

GENERATED_DIR = re.compile(r"^(?:generated|synthetic|genai|ai[-_]?(?:generated|images|media|art|assets)?)$", re.I)
VOICE_HINT = re.compile(r"voice|ivr|phone|call|telephony|speech", re.I)
GREETING_KEY = re.compile(
    r"^\s*[\"']?(?:greeting|welcome|first_?message|opening|intro|initial_?message)\w*[\"']?\s*:", re.I | re.M
)
SPOKEN_KEY = re.compile(r"^\s*-?\s*[\"']?(?:say|tts|speak)[\"']?\s*:", re.I | re.M)
FRONT_MATTER_FLAG = re.compile(r"\A---\s*\n(?:.*\n)*?\s*ai_generated\s*:", re.I)


def _walk(root: Path) -> list[Path]:
    out = []
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root)
        if f.is_file() and not (set(rel.parts) & SKIP_DIRS) and f.name != MANIFEST_NAME:
            out.append(f)
    return out


def discover(root: Path) -> Manifest:
    """Propose surfaces from what is in the folder. The result is a starting point to edit."""
    root = root.resolve()
    found: dict[tuple[str, Path], None] = {}
    for f in _walk(root):
        rel = f.relative_to(root)
        suffix = f.suffix.lower()
        if suffix in MEDIA_SUFFIXES:
            for i, part in enumerate(rel.parts[:-1]):
                if GENERATED_DIR.match(part):
                    found[("synthetic-media", root.joinpath(*rel.parts[: i + 1]))] = None
                    break
            continue
        try:
            head = f.read_text(encoding="utf-8", errors="ignore")[:20000]
        except OSError:
            continue
        if suffix == ".md" and FRONT_MATTER_FLAG.search(head):
            found[("published-text", f.parent)] = None
        elif suffix in CONFIG_SUFFIXES and (GREETING_KEY.search(head) or SPOKEN_KEY.search(head)):
            voice = VOICE_HINT.search(str(rel)) or not GREETING_KEY.search(head)
            found[("voicebot" if voice else "chatbot", f.parent)] = None
        elif suffix in HTML_SUFFIXES and scan_html(head)[1]:
            found[("chatbot", f.parent)] = None
    surfaces = []
    used: set[str] = set()
    for (kind, folder), _ in found.items():
        rel = folder.relative_to(root)
        base = "-".join(rel.parts) if rel.parts else "root"
        sid = re.sub(r"[^a-z0-9-]+", "-", base.lower()).strip("-") or kind
        while sid in used:
            sid += "-2"
        used.add(sid)
        surfaces.append(Surface(sid, kind, [folder], languages=["en"], discovered=True))
    return Manifest(root, surfaces, source=None)


def manifest_yaml(manifest: Manifest) -> str:
    """Write a manifest out as YAML, for `init`."""
    body: dict[str, Any] = {"version": 1, "default_language": manifest.default_language, "surfaces": []}
    for s in manifest.surfaces:
        entry: dict[str, Any] = {
            "id": s.id,
            "type": s.type,
            "paths": [str(p.relative_to(manifest.root)) or "." for p in s.paths],
        }
        if s.type in ("chatbot", "voicebot"):
            entry["languages"] = s.languages
        body["surfaces"].append(entry)
    header = (
        "# Drafted by `ai-disclosure-check init` from file names and contents.\n"
        "# Check every surface: add languages, merge folders, remove anything that isn't AI.\n"
    )
    return header + yaml.safe_dump(body, sort_keys=False, allow_unicode=True)
