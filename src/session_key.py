"""Secret key that signs the web editor's login cookies."""
import logging
import os
import secrets

logger = logging.getLogger(__name__)

# Older versions fell back to this published value, so it must never sign anything.
PUBLISHED_KEY = "forever-stream-secret-key"
MIN_STORED_LENGTH = 32


def _read_stored_key(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            key = handle.read().strip()
    except FileNotFoundError:
        return ""
    if len(key) < MIN_STORED_LENGTH:
        return ""
    os.chmod(path, 0o600)
    return key


def _store_key(path: str, key: str) -> None:
    """Write the key to a file that only the owner can read, from the moment it exists."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.{secrets.token_hex(4)}.tmp"
    try:
        handle = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(key)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def load_session_key(configured: str, path: str) -> str:
    """Return FLASK_SECRET_KEY if it is set, otherwise a random key that is kept in `path`."""
    configured = configured.strip()
    if configured and configured != PUBLISHED_KEY:
        return configured
    if configured:
        logger.warning("FLASK_SECRET_KEY is a published example value and is ignored. Using a random key instead.")

    try:
        stored = _read_stored_key(path)
        if stored:
            return stored
        key = secrets.token_hex(32)
        _store_key(path, key)
        logger.info("Created a random session key for the web editor")
        return key
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning(f"Could not read or save the session key, so web editor logins end at every restart: {exc}")
        return secrets.token_hex(32)
