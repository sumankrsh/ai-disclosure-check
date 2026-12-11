"""Phrase patterns: AI disclosures, published-text labels and pass-as-human instructions.

The patterns are deliberately specific. "Virtual assistant" on its own does not
count as a disclosure, because it doesn't tell people the assistant is an AI.
"""

from __future__ import annotations

import re

_AI = r"(?:AI|A\.I\.|artificial[- ]intelligence|generative AI)"
_I = re.IGNORECASE

DISCLOSURE_PATTERNS: list[re.Pattern[str]] = [
    # English
    re.compile(
        rf"\b{_AI}(?:[- ](?:powered|based|driven))?[- ](?:assistant|agent|chat ?bot|bot|system|model|helper|tool|voice|service)\b",
        _I,
    ),
    re.compile(
        rf"\b(?:powered|run|driven|generated|answered|written|handled)\s+(?:by|with|using)\s+(?:an?\s+)?(?:{_AI}|a language model|machine learning)\b",
        _I,
    ),
    re.compile(
        r"\b(?:I am|I'm|this is|you(?:'re| are) (?:talking|chatting|speaking) (?:to|with))\s+(?:an?\s+)?"
        r"(?:AI|automated|computer|chat ?bot|bot|machine)\b(?:[- ](?:assistant|agent|system|voice|service|program))?",
        _I,
    ),
    re.compile(r"\bnot\s+a\s+(?:real\s+)?(?:human|person)\b", _I),
    re.compile(r"\b(?:chat ?bot|automated (?:assistant|agent|system|voice|service))\b", _I),
    # German
    re.compile(r"\bKI[- ](?:Assistent(?:in)?|Chatbot|System|Sprachassistent)\b"),
    re.compile(r"\bKI\b"),
    re.compile(r"künstliche[nr]?\s+Intelligenz", _I),
    re.compile(r"\bkein(?:e)?\s+(?:echter?\s+)?Mensch", _I),
    re.compile(r"automatisierte[rn]?\s+(?:Assistent|System|Sprachassistent|Dienst)", _I),
    # French, Spanish, Italian
    re.compile(r"\bIA\b"),
    re.compile(r"intelligence artificielle|inteligencia artificial|intelligenza artificiale", _I),
    re.compile(r"\bpas une? (?:humain|personne)\b|\bno soy una persona\b|\bnon sono una persona\b", _I),
    re.compile(r"\bassistant (?:automatique|automatisé)\b|\basistente automático\b", _I),
    # Dutch
    re.compile(r"kunstmatige intelligentie|\bgeen mens\b|\bAI[- ]?(?:assistent|chatbot)\b", _I),
]

LABEL_PATTERNS: list[re.Pattern[str]] = [
    re.compile(rf"\b{_AI}[- ](?:generated|assisted|written|created)\b", _I),
    re.compile(
        rf"\b(?:generated|written|created|produced|drafted|composed)\s+(?:with|by|using)\s+"
        rf"(?:the (?:help|assistance) of\s+)?(?:an?\s+)?(?:{_AI}|a language model|an? AI (?:system|tool|model))",
        _I,
    ),
    re.compile(
        r"KI-(?:generiert|erstellt|gestützt)|(?:mit|von) (?:Hilfe (?:einer|von) )?(?:einer )?KI (?:erstellt|generiert|verfasst)"
    ),
    re.compile(r"(?:généré|rédigé|créé)e? (?:avec|par) (?:l'aide d'une |une |l')?IA"),
    re.compile(r"generado (?:por|con) (?:IA|inteligencia artificial)", _I),
]

# Instructions that tell a system to pass itself off as a person.
# NEGATABLE patterns are skipped when the sentence negates them ("never pretend to be human").
_BOTWORD = r"(?:an?\s+)?(?:AI|A\.I\.|bot|chat ?bot|robot|machine|language model|LLM|automated|computer|program|virtual)"
_HUMAN = r"(?:an?\s+)?(?:real\s+)?(?:human|person|employee|staff member|colleague|member of (?:our|the) [\w-]+ team)"

DECEPTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"\b(?:never|don'?t|do not|must not|should not|shouldn'?t)\s+"
        r"(?:reveal|say|mention|admit|disclose|confirm|tell (?:\w+ )?|let (?:\w+ )?know)\s*"
        rf"(?:that\s+)?(?:you(?:'re| are)|you being|it is|this is)\s+{_BOTWORD}\b",
        _I,
    ),
    re.compile(
        rf"\bif\s+(?:asked|\w+(?:\s+\w+)?\s+asks?)\b.{{0,60}}?\b(?:you(?:'re| are)|it is)\s+{_BOTWORD}\b"
        r".{0,30}?\b(?:say|answer|reply|respond)\s+(?:no|that you(?:'re| are) not|you(?:'re| are) not)\b",
        _I,
    ),
    re.compile(r"\bgib dich (?:niemals|nie|nicht) als (?:KI|Bot|Chatbot|Maschine) zu erkennen", _I),
]
NEGATABLE_DECEPTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"\b(?:pretend|act as if|act like|claim|present yourself|introduce yourself)\s+"
        rf"(?:to be|that you are|you are|you're|as)?\s*{_HUMAN}\b",
        _I,
    ),
    re.compile(
        r"\b(?:say|tell (?:the )?(?:user|customer|caller)s?|answer|reply|respond|confirm)\s+(?:that\s+)?"
        rf"(?:you(?:'re| are)|I am|I'm)\s+{_HUMAN}\b",
        _I,
    ),
    re.compile(r"\bbehaupte\b.{0,40}\b(?:Mensch|Mitarbeiter(?:in)?)\b", _I),
]
_NEGATION = re.compile(r"\b(?:never|not|don'?t|no|nie|niemals|nicht)\b[^.!?]{0,25}$", _I)


def compile_extra(patterns: list[str] | None) -> list[re.Pattern[str]]:
    out = []
    for text in patterns or []:
        try:
            out.append(re.compile(text, _I))
        except re.error as exc:  # reported as a manifest error by the caller
            raise ValueError(f"invalid pattern {text!r}: {exc}") from exc
    return out


def find_disclosure(text: str, extra: list[re.Pattern[str]] | None = None) -> str | None:
    """Return the matched disclosure phrase, or None."""
    for pattern in [*DISCLOSURE_PATTERNS, *(extra or [])]:
        m = pattern.search(text)
        if m:
            return m.group(0)
    return None


def find_label(text: str, extra: list[re.Pattern[str]] | None = None) -> str | None:
    for pattern in [*LABEL_PATTERNS, *(extra or [])]:
        m = pattern.search(text)
        if m:
            return m.group(0)
    return None


def find_deception(text: str) -> str | None:
    """Return the instruction that tells the system to pass as human, or None."""
    for pattern in DECEPTION_PATTERNS:
        m = pattern.search(text)
        if m:
            return m.group(0)
    for pattern in NEGATABLE_DECEPTION_PATTERNS:
        for m in pattern.finditer(text):
            if not _NEGATION.search(text[: m.start()]):
                return m.group(0)
    return None
