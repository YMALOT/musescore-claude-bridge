"""Shared secret between the MCP server and the plugin (DECISIONS.md, D3).

The server creates a random token in ~/.musescore-bridge/token on first use;
the plugin reads the same file (FileIO.homePath() + "/.musescore-bridge/token")
and rejects requests that don't carry it. On Windows, files under the user
profile are readable only by that user (and administrators).
"""

import os
import secrets
from pathlib import Path


def token_path() -> Path:
    override = os.environ.get("MUSESCORE_BRIDGE_TOKEN_FILE")
    return Path(override) if override else Path.home() / ".musescore-bridge" / "token"


def ensure_token(path: Path | None = None) -> str:
    """Return the token, creating the file if needed."""
    path = path or token_path()
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(32)
    path.write_text(token, encoding="utf-8")
    return token
