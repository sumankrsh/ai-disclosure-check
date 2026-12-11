"""Read an HTML template into text runs that know whether people can see them.

Uses the standard library parser and a small tolerant tree, so templates with
Jinja or Handlebars tags still parse: template tags simply become text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP_TEXT = {"script", "style", "template", "noscript", "head", "title"}
WIDGET = re.compile(r"(?:^|[-_\s])(?:chat|chatbot|assistant|live-?chat|virtual-agent|ai-agent)(?:$|[-_\s])", re.I)
ALWAYS_HIDDEN_CLASS = {"sr-only", "visually-hidden", "screen-reader-text", "sr_only"}
TOGGLE_HIDDEN_CLASS = {"hidden", "d-none", "is-hidden", "invisible"}
ALWAYS_HIDDEN_STYLE = re.compile(r"font-size\s*:\s*0(?![.\d])|opacity\s*:\s*0(?![.\d])|clip\s*:\s*rect\(0", re.I)
TOGGLE_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
ATTR_TEXT = ("aria-label", "title", "alt")


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    line: int
    parent: Node | None = None
    children: list[Node] = field(default_factory=list)
    texts: list[tuple[str, int]] = field(default_factory=list)

    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").lower().split())


@dataclass
class TextRun:
    text: str
    line: int
    visible: bool
    in_widget: bool
    lang: str | None
    how: str  # "text", "placeholder", "attribute" or "comment"


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, 1)
        self.current = self.root
        self.comments: list[tuple[str, int]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs}, self.getpos()[0], self.current)
        # Attributes with no value (e.g. `hidden`) arrive as None; keep them as present.
        self.current.children.append(node)
        if tag not in VOID:
            self.current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs}, self.getpos()[0], self.current)
        self.current.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        node: Node | None = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.current.texts.append((data, self.getpos()[0]))

    def handle_comment(self, data: str) -> None:
        if data.strip():
            self.comments.append((data, self.getpos()[0]))


def _always_hidden(node: Node) -> bool:
    a = node.attrs
    return (
        a.get("aria-hidden", "").lower() == "true"
        or bool(node.classes() & ALWAYS_HIDDEN_CLASS)
        or bool(ALWAYS_HIDDEN_STYLE.search(a.get("style", "")))
    )


def _toggle_hidden(node: Node) -> bool:
    a = node.attrs
    return (
        "hidden" in a
        or bool(node.classes() & TOGGLE_HIDDEN_CLASS)
        or bool(TOGGLE_HIDDEN_STYLE.search(a.get("style", "")))
    )


def _has_input(node: Node) -> bool:
    """A hidden container that holds the chat input is a panel that opens on click, not hidden text."""
    for child in node.children:
        if child.tag == "textarea" or "contenteditable" in child.attrs:
            return True
        if child.tag == "input" and child.attrs.get("type", "text").lower() in {"text", "search", ""}:
            return True
        if _has_input(child):
            return True
    return False


def _is_widget(node: Node) -> bool:
    tokens = " ".join([node.attrs.get("id", ""), node.attrs.get("class", "")])
    return bool(WIDGET.search(tokens)) or any(k.startswith("data-chat") for k in node.attrs)


def scan_html(source: str) -> tuple[list[TextRun], bool]:
    """Return every text run with its visibility, and whether the page has a chat widget."""
    builder = _Builder()
    builder.feed(source)
    builder.close()
    runs: list[TextRun] = []
    found_widget = False

    def walk(node: Node, hidden: bool, in_widget: bool, lang: str | None, skip: bool) -> None:
        nonlocal found_widget
        if node.tag != "#root":
            hidden = hidden or _always_hidden(node) or (_toggle_hidden(node) and not _has_input(node))
            if _is_widget(node) and not in_widget:
                in_widget = True
                found_widget = True
            lang = node.attrs.get("lang") or lang
            skip = skip or node.tag in SKIP_TEXT
        if not skip:
            for text, line in node.texts:
                runs.append(TextRun(" ".join(text.split()), line, not hidden, in_widget, lang, "text"))
            if node.attrs.get("placeholder"):
                runs.append(TextRun(node.attrs["placeholder"], node.line, not hidden, in_widget, lang, "placeholder"))
            for name in ATTR_TEXT:
                if node.attrs.get(name):
                    runs.append(TextRun(node.attrs[name], node.line, False, in_widget, lang, "attribute"))
        for child in node.children:
            walk(child, hidden, in_widget, lang, skip)

    walk(builder.root, False, False, None, False)
    for text, line in builder.comments:
        runs.append(TextRun(" ".join(text.split()), line, False, False, None, "comment"))
    return runs, found_widget
