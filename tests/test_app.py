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
    app.button[0].click().run()
    assert not app.exception
    assert app.success[0].value == "Duplicate linked"
    saved = app.session_state.result.ticket_id
    app.button[0].click().run()
    assert app.session_state.result.ticket_id == saved
    app.button[1].click().run()
    assert not app.exception
    assert app.session_state.result.decision.status == "open"
