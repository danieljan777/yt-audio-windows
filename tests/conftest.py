import pytest


@pytest.fixture(autouse=True)
def no_browser_cookies(monkeypatch):
    """Testy nigdy nie czytają cookies z prawdziwej przeglądarki."""
    monkeypatch.setenv("YT_AUDIO_BROWSER", "")
