import pytest


@pytest.fixture(autouse=True)
def isolated_token_file(tmp_path, monkeypatch):
    """Never read or create the real ~/.musescore-bridge/token in tests."""
    monkeypatch.setenv("MUSESCORE_BRIDGE_TOKEN_FILE", str(tmp_path / "token"))
    # Nor the user's preferences (M38): tests see config/ as it is.
    monkeypatch.setenv("MUSESCORE_BRIDGE_PREFERENCES", str(tmp_path / "preferences.yaml"))
