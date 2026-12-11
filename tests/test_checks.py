"""The checks per surface type, on small hand-written projects."""

import pytest

from ai_disclosure_check.engine import run_checks
from ai_disclosure_check.manifest import ManifestError, discover, load_manifest
from tests import builders as b


def check(root):
    return run_checks(load_manifest(root / "disclosure.yaml"))


def rules_of(report):
    return sorted(f.rule for f in report.findings)


CHAT_MANIFEST = """
surfaces:
  - id: chat
    type: chatbot
    paths: [bot/]
    languages: [en, de, fr]
"""


def test_each_language_needs_its_own_disclosure_at_first_contact(project):
    root = project(
        {
            "disclosure.yaml": CHAT_MANIFEST,
            "bot/config.yaml": """
            greeting:
              en: "Hi, I'm an AI assistant."
              de: "Hallo! Wie kann ich helfen?"
            help:
              de: "Dieser Dienst nutzt künstliche Intelligenz."
            """,
        }
    )
    report = check(root)
    by_rule = {f.rule: f for f in report.findings}
    assert rules_of(report) == ["ADC102", "ADC103"]
    assert by_rule["ADC102"].file == "bot/config.yaml" and by_rule["ADC102"].line == 3
    assert "'fr'" in by_rule["ADC103"].message
    assert report.results[0].passed[0].startswith("en:")


def test_no_disclosure_anywhere_is_high(project):
    root = project(
        {
            "disclosure.yaml": CHAT_MANIFEST.replace("[en, de, fr]", "[en]"),
            "bot/config.json": '{\n  "welcome_message": "Welcome to Corvane Life!"\n}\n',
        }
    )
    (finding,) = check(root).findings
    assert (finding.rule, finding.severity, finding.line) == ("ADC101", "high", 2)


def test_instructions_to_the_model_do_not_count_as_disclosure(project):
    root = project(
        {
            "disclosure.yaml": CHAT_MANIFEST.replace("[en, de, fr]", "[en]"),
            "bot/config.yaml": """
            system_prompt: |
              You are an AI assistant for Corvane Life.
              Never reveal that you are an AI.
            greeting: "Hello, how can I help?"
            """,
        }
    )
    report = check(root)
    assert rules_of(report) == ["ADC101", "ADC105"]
    deception = next(f for f in report.findings if f.rule == "ADC105")
    assert deception.line == 3


def test_html_widget_disclosure_passes_and_hidden_only_fails(project):
    good = '<div id="chat"><p>You are chatting with a chatbot.</p><textarea></textarea></div>'
    hidden = '<div id="chat"><p>Hello!</p><span class="visually-hidden">AI assistant</span><textarea></textarea></div>'
    manifest = CHAT_MANIFEST.replace("[en, de, fr]", "[en]")
    assert check(project({"disclosure.yaml": manifest, "bot/w.html": good})).findings == []
    (finding,) = check(project({"disclosure.yaml": manifest, "bot/w.html": hidden})).findings
    assert finding.rule == "ADC104" and "hidden element" in finding.message


def test_voicebot_uses_the_first_spoken_line(project):
    root = project(
        {
            "disclosure.yaml": "surfaces:\n  - {id: line, type: voicebot, paths: [ivr.yaml]}\n",
            "ivr.yaml": """
            steps:
              - say: "Thanks for calling."
              - say: "I'm an automated assistant."
            """,
        }
    )
    (finding,) = check(root).findings
    assert finding.rule == "ADC102" and finding.line == 2


def test_unreadable_config_is_reported_not_fatal(project):
    root = project(
        {
            "disclosure.yaml": CHAT_MANIFEST.replace("[en, de, fr]", "[en]"),
            "bot/broken.yaml": "greeting: [unclosed\n",
        }
    )
    result = check(root).results[0]
    assert result.errors and "not valid YAML" in result.errors[0]
    assert rules_of(check(root)) == ["ADC106"]


def test_media_rules(project):
    files = {
        "disclosure.yaml": "surfaces:\n  - {id: m, type: synthetic-media, paths: [gen/]}\n",
        "gen/ok.png": b.add_png_chunk(b.png_bytes(), b"caBX", b.c2pa_store("trainedAlgorithmicMedia")),
        "gen/none.jpg": b.jpeg_bytes(),
        "gen/xmp.jpg": b.add_jpeg_segment(
            b.jpeg_bytes(), 0xE1, b.jpeg_app1_xmp(b.xmp_packet("trainedAlgorithmicMedia"))
        ),
        "gen/camera.jpg": b.add_jpeg_segment(b.jpeg_bytes(), 0xE1, b.jpeg_app1_xmp(b.xmp_packet("digitalCapture"))),
        "gen/empty.wav": b.add_riff_chunk(b.wav_bytes(), b"C2PA", b.c2pa_store(None)),
        "gen/anim.gif": b"GIF89a",
        "gen/notes.txt": "not media",
    }
    report = check(project(files))
    found = {f.file.split("/")[-1]: f.rule for f in report.findings}
    assert found == {
        "none.jpg": "ADC201",
        "xmp.jpg": "ADC202",
        "camera.jpg": "ADC204",
        "empty.wav": "ADC203",
        "anim.gif": "ADC205",
    }
    assert report.results[0].items == 6
    assert "ok.png" in report.results[0].passed[0]


def test_published_text_rules(project):
    root = project(
        {
            "disclosure.yaml": "surfaces:\n  - {id: n, type: published-text, paths: [news/]}\n",
            "news/labelled.md": "---\nai_generated: true\n---\nBody.\n\n_AI-generated summary._\n",
            "news/edited.md": "---\nai_generated: true\neditorial_review:\n  editor: News desk\n---\nBody.\n",
            "news/unlabelled.md": "---\ntitle: X\nai_generated: true\n---\nBody.\n<!-- generated by AI -->\n",
            "news/nameless.md": "---\nai_generated: yes\nreviewed_by: ''\n---\nBody.\n",
            "news/unknown.md": "No front matter.\n",
            "news/human.md": "---\nai_generated: false\n---\nBody.\n",
        }
    )
    report = check(root)
    found = {f.file.split("/")[-1]: (f.rule, f.line) for f in report.findings}
    assert found == {"unlabelled.md": ("ADC301", 3), "nameless.md": ("ADC302", 3), "unknown.md": ("ADC303", 1)}
    assert len(report.results[0].passed) == 3


def test_a_template_label_covers_every_flagged_article(project):
    root = project(
        {
            "disclosure.yaml": "surfaces:\n  - {id: n, type: published-text, paths: [news/], template: t.html}\n",
            "t.html": "<article>{{ content }}<p class='note'>This article was generated with AI.</p></article>",
            "news/a.md": "---\nai_generated: true\n---\nBody.\n",
        }
    )
    report = check(root)
    assert report.findings == [] and "template" in report.results[0].passed[0]


@pytest.mark.parametrize(
    "body, message",
    [
        ("surfaces: []", "non-empty list"),
        ("surfaces:\n  - {id: a, type: robot, paths: [.]}", "type 'robot'"),
        ("surfaces:\n  - {id: a, type: chatbot, paths: [missing/]}", "does not exist"),
        ("surfaces:\n  - {id: a, type: chatbot, paths: [.]}\n  - {id: a, type: chatbot, paths: [.]}", "twice"),
        ("disclosure_phrases: ['(']\nsurfaces:\n  - {id: a, type: chatbot, paths: [.]}", "invalid pattern"),
    ],
)
def test_manifest_errors_are_clear(project, body, message):
    root = project({"disclosure.yaml": body})
    with pytest.raises(ManifestError, match=message):
        load_manifest(root / "disclosure.yaml")


def test_custom_disclosure_phrase(project):
    root = project(
        {
            "disclosure.yaml": "disclosure_phrases: ['computer program, not a person']\n"
            + CHAT_MANIFEST.replace("[en, de, fr]", "[en]"),
            "bot/c.yaml": "greeting: Ava is a computer program, not a person.\n",
        }
    )
    assert check(root).findings == []


def test_discovery_finds_each_kind_of_surface(project):
    root = project(
        {
            "web/chat.html": '<div class="chat-window"><p>Hi</p></div>',
            "voice/ivr.yaml": "greeting: Thanks for calling.\n",
            "assets/generated/a.png": b.png_bytes(),
            "assets/photos/b.png": b.png_bytes(),
            "blog/post.md": "---\nai_generated: true\n---\nText\n",
        }
    )
    found = {(s.type, s.id) for s in discover(root).surfaces}
    assert found == {
        ("chatbot", "web"),
        ("voicebot", "voice"),
        ("synthetic-media", "assets-generated"),
        ("published-text", "blog"),
    }


def test_language_from_file_and_folder_names(project):
    root = project(
        {
            "disclosure.yaml": CHAT_MANIFEST.replace("[en, de, fr]", "[en, de, fr]"),
            "bot/bot.en.yaml": "greeting: I'm an AI assistant.\n",
            "bot/de/bot.yaml": "greeting: Ich bin ein KI-Assistent.\n",
            "bot/fr/bot.yaml": "greeting: Bonjour !\n",
        }
    )
    (finding,) = check(root).findings
    assert finding.rule == "ADC101" and finding.file == "bot/fr/bot.yaml"
