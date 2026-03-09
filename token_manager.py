"""Secure token storage using system keychain with encrypted file fallback.

Abstracts OAuth token persistence behind the keyring library.
On macOS, uses the system Keychain. On Linux/headless, falls back to
keyrings.cryptfile (AES-encrypted file). Provides migration from the
legacy plaintext token_store.json.
"""

import json
import logging
from pathlib import Path

import keyring
import keyring.errors

SERVICE_NAME = "fitness-brief"
logger = logging.getLogger("fitness_brief")


def store_tokens(provider: str, token_dict: dict) -> None:
    """Store OAuth tokens for a provider in the system keychain.

    Args:
        provider: One of 'fitbit', 'withings', 'google'.
        token_dict: Token data to persist (access_token, refresh_token, etc.).
    """
    token_json = json.dumps(token_dict)
    try:
        keyring.set_password(SERVICE_NAME, provider, token_json)
        logger.debug("Stored %s tokens in keychain", provider)
    except (keyring.errors.NoKeyringError, keyring.errors.KeyringError) as exc:
        logger.warning(
            "Keychain unavailable (%s), falling back to encrypted file for %s",
            exc.__class__.__name__,
            provider,
        )
        _store_cryptfile(provider, token_json)


def load_tokens(provider: str) -> dict | None:
    """Load OAuth tokens for a provider from the system keychain.

    Returns:
        Token dict if found, None otherwise.
    """
    try:
        result = keyring.get_password(SERVICE_NAME, provider)
        if result is not None:
            return json.loads(result)
        return None
    except (keyring.errors.NoKeyringError, keyring.errors.KeyringError) as exc:
        logger.warning(
            "Keychain unavailable (%s), falling back to encrypted file for %s",
            exc.__class__.__name__,
            provider,
        )
        return _load_cryptfile(provider)


def delete_tokens(provider: str) -> None:
    """Delete OAuth tokens for a provider from the system keychain."""
    try:
        keyring.delete_password(SERVICE_NAME, provider)
    except (
        keyring.errors.NoKeyringError,
        keyring.errors.KeyringError,
        keyring.errors.PasswordDeleteError,
    ):
        pass


# --- Encrypted file fallback (headless / no keychain) ---


def _store_cryptfile(provider: str, token_json: str) -> None:
    """Store tokens using keyrings.cryptfile as fallback."""
    from keyrings.cryptfile.cryptfile import CryptFileKeyring

    kr = CryptFileKeyring()
    kr.set_password(SERVICE_NAME, provider, token_json)
    logger.debug("Stored %s tokens in encrypted file (cryptfile)", provider)


def _load_cryptfile(provider: str) -> dict | None:
    """Load tokens using keyrings.cryptfile as fallback."""
    from keyrings.cryptfile.cryptfile import CryptFileKeyring

    kr = CryptFileKeyring()
    result = kr.get_password(SERVICE_NAME, provider)
    if result is not None:
        return json.loads(result)
    return None


# --- Migration from legacy plaintext JSON ---


def migrate_from_json(json_path: str) -> dict[str, bool]:
    """Migrate tokens from legacy token_store.json to keychain.

    Args:
        json_path: Path to the legacy token_store.json file.

    Returns:
        Dict of provider names that were successfully migrated.
    """
    path = Path(json_path)
    if not path.exists():
        return {}

    with open(path) as f:
        data = json.load(f)

    migrated: dict[str, bool] = {}

    # Fitbit tokens are stored at the top level
    if "access_token" in data:
        fitbit_keys = ["access_token", "refresh_token", "expires_at", "user_id", "token_type"]
        fitbit_tokens = {k: data[k] for k in fitbit_keys if k in data}
        store_tokens("fitbit", fitbit_tokens)
        migrated["fitbit"] = True
        print(f"  Migrated fitbit tokens ({len(fitbit_tokens)} fields)")

    # Withings tokens under "withings" sub-key
    if "withings" in data:
        store_tokens("withings", data["withings"])
        migrated["withings"] = True
        print(f"  Migrated withings tokens")

    # Google tokens under "google" sub-key
    if "google" in data:
        store_tokens("google", data["google"])
        migrated["google"] = True
        print(f"  Migrated google tokens")

    return migrated


def get_backend_info() -> str:
    """Return a string describing the active keyring backend."""
    return str(keyring.get_keyring())


if __name__ == "__main__":
    import sys

    if "--migrate" in sys.argv:
        json_path = str(Path(__file__).parent / "token_store.json")
        results = migrate_from_json(json_path)
        if results:
            print(f"\nMigrated: {', '.join(results.keys())}")
            print("You can now delete token_store.json if desired.")
        else:
            print("No tokens found to migrate.")
    elif "--info" in sys.argv:
        print(f"Keyring backend: {get_backend_info()}")
        for provider in ("fitbit", "withings", "google"):
            tokens = load_tokens(provider)
            status = "found" if tokens else "not found"
            print(f"  {provider}: {status}")
    else:
        print("Usage:")
        print("  python token_manager.py --migrate    Migrate token_store.json to keychain")
        print("  python token_manager.py --info       Show keyring backend and stored tokens")
