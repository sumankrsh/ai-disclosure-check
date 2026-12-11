from ai_disclosure_check.htmlscan import scan_html


def runs_with(source, needle):
    runs, widget = scan_html(source)
    return [r for r in runs if needle in r.text], widget


def test_visible_text_inside_a_chat_widget():
    html = '<div id="chat-box"><p>You are chatting with an AI assistant.</p><textarea></textarea></div>'
    (run,), widget = runs_with(html, "AI assistant")
    assert widget and run.in_widget and run.visible and run.line == 1


def test_screen_reader_only_comment_and_attribute_text_is_hidden():
    html = """<div class="chat">
    <span class="sr-only">Uses AI</span>
    <!-- powered by AI -->
    <input type="text" aria-label="Ask the AI">
    <p aria-hidden="true">AI bot</p>
    </div>"""
    runs, _ = scan_html(html)
    hidden = [r for r in runs if not r.visible]
    assert {"text", "comment", "attribute"} <= {r.how for r in hidden}
    assert all(not r.visible for r in runs if "AI" in r.text)
    assert [r.line for r in hidden if r.how == "text"] == [2, 5]


def test_a_closed_chat_panel_that_holds_the_input_is_not_hidden_text():
    html = '<section class="chat-panel" hidden><p>AI assistant here</p><textarea></textarea></section>'
    (run,), _ = runs_with(html, "AI assistant")
    assert run.visible
    html = '<div class="chat"><p style="display: none">AI assistant here</p></div>'
    (run,), _ = runs_with(html, "AI assistant")
    assert not run.visible


def test_language_comes_from_the_nearest_lang_attribute():
    html = '<html lang="de-DE"><body><div class="chat"><p>Hallo</p><p lang="fr">Bonjour</p></div></body></html>'
    runs, _ = scan_html(html)
    langs = {r.text: r.lang for r in runs}
    assert langs == {"Hallo": "de-DE", "Bonjour": "fr"}


def test_scripts_and_template_tags_do_not_break_parsing():
    html = "<script>var x = '<p>AI</p>';</script>{% if page.ai %}<p>Hello {{ name }}</p>{% endif %}<br><p>Bye</p>"
    runs, widget = scan_html(html)
    texts = [r.text for r in runs]
    assert not widget
    assert "Bye" in texts and not any("var x" in t for t in texts)
