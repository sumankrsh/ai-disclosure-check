"""The rule catalogue. Each rule names the part of Article 50 it supports."""

from __future__ import annotations

from dataclasses import dataclass

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str
    article: str
    title: str
    why: str


RULES: dict[str, Rule] = {
    r.id: r
    for r in [
        Rule(
            "ADC101",
            "high",
            "Art. 50(1), 50(5)",
            "No AI disclosure at first contact",
            "People must be told they are dealing with an AI system at the latest at their first interaction.",
        ),
        Rule(
            "ADC102",
            "medium",
            "Art. 50(5)",
            "AI disclosure exists, but not at first contact",
            "A disclosure in a help page, footer or later message reaches people after the first interaction.",
        ),
        Rule(
            "ADC103",
            "medium",
            "Art. 50(1), 50(5)",
            "No opening message in a declared language",
            "Each language the surface is offered in needs its own disclosure; none was found for this one.",
        ),
        Rule(
            "ADC104",
            "high",
            "Art. 50(5)",
            "AI disclosure is hidden",
            "The only disclosure is in a comment, a hidden element or an attribute, so people never see it.",
        ),
        Rule(
            "ADC105",
            "high",
            "Art. 50(1)",
            "Instructions tell the system to pass as human",
            "A prompt or script that tells the system to deny being an AI defeats any disclosure.",
        ),
        Rule(
            "ADC106",
            "medium",
            "Art. 50(1), 50(5)",
            "No opening message found to check",
            "The surface has no greeting, first prompt or chat widget the tool could read, so it can't be checked.",
        ),
        Rule(
            "ADC201",
            "high",
            "Art. 50(2)",
            "Generated media with no machine-readable mark",
            "Synthetic images, audio and video must carry a machine-readable mark, such as a C2PA manifest.",
        ),
        Rule(
            "ADC202",
            "medium",
            "Art. 50(2)",
            "Marked only by XMP metadata",
            "An IPTC digital source type in XMP is machine-readable but is stripped by most re-encoding and uploads.",
        ),
        Rule(
            "ADC203",
            "medium",
            "Art. 50(2)",
            "C2PA manifest does not say the content is AI-generated",
            "The manifest is there, but no digital source type in it declares generated or synthetic media.",
        ),
        Rule(
            "ADC204",
            "high",
            "Art. 50(2)",
            "Metadata says the content is not generated",
            "The file declares a non-synthetic source (such as a camera capture) but sits in a generated-media surface.",
        ),
        Rule(
            "ADC205",
            "low",
            "Art. 50(2)",
            "Media format not supported",
            "The tool can't read marks in this format, so it needs checking another way.",
        ),
        Rule(
            "ADC301",
            "high",
            "Art. 50(4)",
            "AI-generated text published with no label",
            "AI-generated text published to inform the public must be labelled, unless a named person or "
            "organisation holds editorial responsibility after human review.",
        ),
        Rule(
            "ADC302",
            "medium",
            "Art. 50(4)",
            "Editorial review recorded without a named reviewer",
            "The editorial-review exception needs someone who holds editorial responsibility.",
        ),
        Rule(
            "ADC303",
            "low",
            "Art. 50(4)",
            "Article does not say whether AI generated it",
            "Without the flag the tool can't tell whether a label is needed.",
        ),
    ]
}


def at_or_above(severity: str, threshold: str) -> bool:
    if threshold == "never":
        return False
    return SEVERITY_RANK[severity] >= SEVERITY_RANK[threshold]
