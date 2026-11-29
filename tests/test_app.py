from streamlit.testing.v1 import AppTest


class DemoEmbedder:
    def embed(self, text):
        is_promo = "code" in text.lower()
        return [float(is_promo), float(not is_promo)] + [0.0] * 382


def test_dashboard_submit_and_retry(tmp_path, monkeypatch):
    # Use real UI callbacks and Qdrant persistence with controlled vectors.
    monkeypatch.setenv("QUEST_HOME", str(tmp_path))
    monkeypatch.setattr("quest.storage.LocalEmbedder", lambda path: DemoEmbedder())
    app = AppTest.from_file("app.py").run(timeout=30)
    assert not app.exception
    app.selectbox(key="example").select("Duplicate report").run()
    app.button(key="FormSubmitter:report-Triage ticket").click().run()
    assert not app.exception
    assert app.success[0].value == "Duplicate linked"
    saved = app.session_state.result.ticket_id
    app.button(key="FormSubmitter:report-Triage ticket").click().run()
    assert app.session_state.result.ticket_id == saved
    app.button(key="reopen_result").click().run()
    assert not app.exception
    assert app.session_state.result.decision.status == "open"


def test_ticket_library_filters_and_navigation(tmp_path, monkeypatch):
    monkeypatch.setenv("QUEST_HOME", str(tmp_path))
    monkeypatch.setattr("quest.storage.LocalEmbedder", lambda path: DemoEmbedder())
    app = AppTest.from_file("app.py").run(timeout=30)
    app.radio[0].set_value("Ticket library").run()
    assert not app.exception
    app.text_input[0].set_value("nonexistent report text").run()
    assert "No reports match" in app.info[0].value
    app.text_input[0].set_value("Password reset").run()
    assert len(app.expander) == 1
    assert "Password reset" in app.expander[0].label
    app.radio[0].set_value("How it works").run()
    assert not app.exception
    assert app.title[0].value == "How it works"


def test_sidebar_review_shortcut(tmp_path, monkeypatch):
    monkeypatch.setenv("QUEST_HOME", str(tmp_path))
    monkeypatch.setattr("quest.storage.LocalEmbedder", lambda path: DemoEmbedder())
    app = AppTest.from_file("app.py").run(timeout=30)
    app.selectbox(key="example").select("Needs review").run()
    app.button(key="FormSubmitter:report-Triage ticket").click().run()
    app.button(key="open_review_queue").click().run()
    assert not app.exception
    assert app.radio(key="navigation").value == "Ticket library"
    assert app.selectbox(key="library_status").value == "Needs review"
