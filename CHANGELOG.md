# Changelog

## 0.1.0 (2026-12-11)

First release.

- `check`: chatbot, voice bot, generated-media and published-text surfaces from a `disclosure.yaml` manifest, with 14 rules mapped to EU AI Act Article 50 paragraphs.
- Conversation checks: disclosure at first contact per language, hidden notices, disclosures that come too late, and prompts that tell the system to pass as human.
- Media checks: C2PA manifest stores in JPEG, PNG, WebP, WAV, MP3, MP4/MOV and sidecar files, remote-manifest references, and IPTC digital source types in XMP, with no third-party libraries.
- Published-text checks: `ai_generated` front matter, labels in the text or the page template, and the editorial-responsibility exception.
- Terminal, Markdown, single-file HTML, JSON and SARIF 2.1.0 output; `--fail-on` for CI.
- `init` drafts a manifest from file names and contents; `inspect` shows the marks in media files; `rules` lists the rules.
- A synthetic insurer's website project in `examples/corvane-web` with planted gaps.
