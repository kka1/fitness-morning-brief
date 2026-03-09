# Phase 11: Credential & Token Security - Research

**Researched:** 2026-03-09
**Domain:** Credential storage, secret detection, dependency pinning
**Confidence:** HIGH

## Summary

This phase migrates OAuth token storage from plaintext JSON (`token_store.json`) to the system keychain via the `keyring` library, adds file permission hardening, installs pre-commit hooks to prevent accidental secret commits, and pins all Python dependencies to exact versions.

The codebase currently stores Fitbit tokens at the top level and Withings tokens under a `"withings"` sub-key in `token_store.json` (plaintext JSON, git-ignored but world-readable). The `keyring` library provides a simple `get_password`/`set_password` API backed by macOS Keychain natively. For environments where the keychain is unavailable (headless servers, CI), `keyrings.cryptfile` provides an AES-encrypted file fallback. Pre-commit hooks using the `pre-commit` framework (pip package) with custom `pygrep` regex hooks can catch API key patterns before they reach git history.

**Primary recommendation:** Create a `token_manager.py` module that abstracts token storage behind `keyring` with `keyrings.cryptfile` fallback, update all existing token load/save callsites to use it, and add a migration function to move existing `token_store.json` data into the keychain.

<user_constraints>
## User Constraints (from conversation)

### Locked Decisions
- Use `keyring` library for token storage with encrypted file fallback
- Use `pre-commit` framework (pip package, Option B) with `.pre-commit-config.yaml`
- Pin dependencies from `pip freeze` output
- chmod 600 on sensitive files
- User accepts needing to re-authenticate Fitbit/Withings once after migration

### Claude's Discretion
- Internal architecture of the token manager module
- Specific regex patterns for secret detection hooks
- Whether to keep token_store.json as a fallback or remove entirely after migration

### Deferred Ideas (OUT OF SCOPE)
- None specified
</user_constraints>

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| keyring | 25.7.0 | System keychain access (macOS Keychain, Windows Credential Locker, Linux Secret Service) | De facto Python standard for credential storage; MIT licensed; maintained by jaraco |
| keyrings.cryptfile | 1.3.9 | AES-encrypted file backend fallback when system keychain unavailable | Uses argon2 KDF + AES-OCB; official keyring ecosystem package |
| pre-commit | 4.5.1 | Git hook framework for secret detection | Industry standard; MIT licensed; maintained by asottile |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pre-commit-hooks | v6.0.0 | Built-in hooks (detect-private-key, check-yaml, etc.) | Standard companion to pre-commit framework |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| keyrings.cryptfile | Custom Fernet encryption | cryptfile is battle-tested with argon2+AES; hand-rolling crypto is risky |
| pre-commit pygrep | detect-secrets (Yelp) | detect-secrets is heavier, requires baseline file management; pygrep is simpler for known patterns |
| pre-commit pygrep | gitleaks | Go binary dependency; overkill for a small project with known key patterns |

**Installation:**
```bash
pip install keyring keyrings.cryptfile pre-commit
```

## Architecture Patterns

### Pattern 1: Token Manager Module
**What:** A `token_manager.py` module that wraps `keyring` with fallback logic, replacing all direct `token_store.json` read/write calls.
**When to use:** All token load/save operations throughout the codebase.

The token manager should:
1. Try `keyring.get_password()` / `keyring.set_password()` first
2. If keyring raises `NoKeyringError` or backend is `null`, fall back to `keyrings.cryptfile`
3. Store tokens as JSON strings under service name `"fitness-brief"` with username keys like `"fitbit"`, `"withings"`, `"google"`
4. Provide a `migrate_from_json()` function to move existing `token_store.json` data into the keychain

### Token Storage Schema
```
Service: "fitness-brief"
Username: "fitbit" -> JSON string of {access_token, refresh_token, expires_at}
Username: "withings" -> JSON string of {access_token, refresh_token, expires_at, userid}
Username: "google" -> JSON string of {token, refresh_token, ...}
```

### Pattern 2: File Permission Enforcement
**What:** Set chmod 600 on `.env` and `token_store.json` (if it still exists as fallback) at startup.
**When to use:** In `config.py` during initialization, and in setup scripts after creating files.

```python
import os
import stat

def secure_file_permissions(filepath: str) -> None:
    """Set file to owner-only read/write (chmod 600)."""
    if os.path.exists(filepath):
        os.chmod(filepath, stat.S_IRUSR | stat.S_IWUSR)  # 0o600
```

### Pattern 3: Pre-commit Secret Detection
**What:** `.pre-commit-config.yaml` with pygrep hooks matching known API key patterns.
**When to use:** Installed once, runs on every `git commit`.

### Callsites That Must Be Updated

These functions currently read/write `token_store.json` directly and must be migrated:

| File | Function | Current Behavior |
|------|----------|-----------------|
| `data_fetchers.py` | `_load_tokens()` | Reads entire `token_store.json` for Fitbit tokens |
| `data_fetchers.py` | `_save_tokens()` | Atomic write callback for Fitbit token refresh |
| `data_fetchers.py` | `_load_withings_tokens()` | Reads `data.get("withings")` from `token_store.json` |
| `data_fetchers.py` | `_save_withings_tokens()` | Reads existing file, updates `withings` key, atomic write |
| `data_fetchers.py` | `_refresh_withings_token()` | Calls `_save_withings_tokens()` |
| `drive_fetcher.py` | Token load/save functions | Google Drive tokens from `token_store.json` |
| `fitbit_setup.py` | Initial token save | Writes tokens after OAuth flow |
| `withings_setup.py` | Initial token save | Writes tokens after OAuth flow |
| `google_setup.py` | Initial token save | Writes tokens after OAuth flow |

### Anti-Patterns to Avoid
- **Storing tokens as separate keyring entries per field:** Store the entire token dict as a JSON string under one username key. Splitting `access_token`, `refresh_token`, `expires_at` into separate entries causes race conditions during refresh.
- **Catching all exceptions from keyring:** Catch specific exceptions (`keyring.errors.NoKeyringError`, `keyring.errors.KeyringError`) to distinguish "no backend" from "backend broken."
- **Hardcoding the cryptfile password:** If using cryptfile fallback, derive the password from a machine-specific value or prompt the user, not a hardcoded string.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Credential storage | Custom encrypted JSON file | `keyring` + `keyrings.cryptfile` | System keychain integrates with OS security; custom crypto is error-prone |
| Secret detection in commits | Custom bash git hook with grep | `pre-commit` framework with pygrep | pre-commit handles hook installation, updates, and cross-platform compat |
| Dependency pinning | Manual version editing | `pip freeze > requirements.txt` | pip freeze captures exact transitive dependency versions |
| File encryption | Custom AES implementation | `keyrings.cryptfile` (argon2 + AES-OCB) | Authenticated encryption with proper KDF; audited by community |

**Key insight:** Credential security is a domain where "simple-looking" custom solutions hide critical vulnerabilities. Using established libraries eliminates entire classes of bugs (weak KDF, unauthenticated encryption, timing attacks).

## Common Pitfalls

### Pitfall 1: Keyring Backend Not Available
**What goes wrong:** On headless servers or in CI, `keyring` may select the `null` backend which silently returns `None` for all `get_password` calls.
**Why it happens:** No desktop environment means no system keychain daemon running.
**How to avoid:** Check `keyring.get_keyring()` at startup. If it returns a null/chainer-with-null backend, explicitly switch to `keyrings.cryptfile`.
**Warning signs:** `get_password()` returns `None` even after `set_password()` was called.

### Pitfall 2: Token Refresh Race Condition During Migration
**What goes wrong:** If the Fitbit `refresh_cb` fires during migration (old callback writes JSON, new code reads keyring), tokens get lost.
**Why it happens:** The python-fitbit library's `refresh_cb` is set to `_save_tokens` which writes to JSON.
**How to avoid:** Update `refresh_cb` to use the new token manager BEFORE any API calls. Migration script should be run separately, not during pipeline execution.
**Warning signs:** "No Fitbit tokens" error after migration even though tokens were migrated.

### Pitfall 3: Pre-commit Not Installed After pip Install
**What goes wrong:** Installing `pre-commit` via pip only installs the binary. The git hooks are NOT active until `pre-commit install` is run in the repo.
**Why it happens:** Two-step setup (pip install + hook installation) is easy to forget.
**How to avoid:** Add `pre-commit install` to the setup guide. Optionally check in `config.py` startup whether `.git/hooks/pre-commit` exists and warn if not.
**Warning signs:** Commits with secrets go through without being rejected.

### Pitfall 4: keyring Stores Strings, Not Dicts
**What goes wrong:** Attempting to store a Python dict directly in keyring fails or corrupts data.
**Why it happens:** `keyring.set_password()` only accepts string values.
**How to avoid:** Always `json.dumps()` before storing, `json.loads()` after retrieving.
**Warning signs:** TypeError on set_password or garbled data on get_password.

### Pitfall 5: Requirements.txt Already Has Ranges
**What goes wrong:** Current `requirements.txt` uses `>=` ranges (e.g., `python-dotenv>=1.0`). Simply running `pip freeze` in a conda environment will include hundreds of unrelated packages.
**Why it happens:** The user's Python environment is a system/conda install with many packages.
**How to avoid:** Use `pip freeze` output but filter to only project-relevant packages. Or use `pip-compile` from `pip-tools` to generate pinned versions from the current `requirements.txt`.
**Warning signs:** `requirements.txt` with 200+ entries, or missing project dependencies.

### Pitfall 6: chmod 600 on macOS Ignores Inherited ACLs
**What goes wrong:** On macOS, files may have extended ACLs that override POSIX permissions.
**Why it happens:** macOS uses both POSIX permissions and ACL-based access control.
**How to avoid:** Use `os.chmod()` with `stat.S_IRUSR | stat.S_IWUSR` which sets POSIX permissions. For this project's use case (personal machine), this is sufficient.
**Warning signs:** `ls -le` shows ACL entries that grant broader access.

## Code Examples

### Token Manager Module
```python
# token_manager.py
import json
import logging
import keyring
from keyring.errors import NoKeyringError, KeyringError

logger = logging.getLogger("fitness_brief")

SERVICE_NAME = "fitness-brief"

def _get_backend_info() -> str:
    """Return description of active keyring backend."""
    return str(keyring.get_keyring())

def store_tokens(provider: str, token_dict: dict) -> None:
    """Store OAuth tokens for a provider in the system keychain.

    Args:
        provider: One of "fitbit", "withings", "google"
        token_dict: Dict with access_token, refresh_token, etc.
    """
    token_json = json.dumps(token_dict)
    try:
        keyring.set_password(SERVICE_NAME, provider, token_json)
        logger.debug("Tokens stored in keychain for %s", provider)
    except (NoKeyringError, KeyringError) as e:
        logger.warning("Keychain unavailable (%s), using encrypted file fallback", e)
        _store_tokens_cryptfile(provider, token_json)

def load_tokens(provider: str) -> dict | None:
    """Load OAuth tokens for a provider from the system keychain.

    Returns:
        Token dict or None if not found.
    """
    try:
        token_json = keyring.get_password(SERVICE_NAME, provider)
        if token_json:
            return json.loads(token_json)
        return None
    except (NoKeyringError, KeyringError) as e:
        logger.warning("Keychain unavailable (%s), trying encrypted file fallback", e)
        return _load_tokens_cryptfile(provider)

def delete_tokens(provider: str) -> None:
    """Remove stored tokens for a provider."""
    try:
        keyring.delete_password(SERVICE_NAME, provider)
    except (NoKeyringError, KeyringError):
        pass  # Already gone or no backend

def _store_tokens_cryptfile(provider: str, token_json: str) -> None:
    """Fallback: store tokens in encrypted file."""
    from keyrings.cryptfile.cryptfile import CryptFileKeyring
    kr = CryptFileKeyring()
    # Use a machine-derived key or prompt user
    kr.set_password(SERVICE_NAME, provider, token_json)

def _load_tokens_cryptfile(provider: str) -> dict | None:
    """Fallback: load tokens from encrypted file."""
    from keyrings.cryptfile.cryptfile import CryptFileKeyring
    kr = CryptFileKeyring()
    token_json = kr.get_password(SERVICE_NAME, provider)
    if token_json:
        return json.loads(token_json)
    return None
```

### Migration Function
```python
def migrate_from_json(json_path: str) -> dict:
    """Migrate tokens from token_store.json to keychain.

    Returns dict of {provider: bool} indicating success.
    """
    import json
    from pathlib import Path

    path = Path(json_path)
    if not path.exists():
        return {}

    with open(path) as f:
        data = json.load(f)

    results = {}

    # Fitbit tokens are at top level
    if "access_token" in data:
        fitbit_tokens = {
            k: data[k] for k in ("access_token", "refresh_token", "expires_at")
            if k in data
        }
        store_tokens("fitbit", fitbit_tokens)
        results["fitbit"] = True

    # Withings tokens under "withings" key
    if "withings" in data:
        store_tokens("withings", data["withings"])
        results["withings"] = True

    # Google tokens under "google" key (if present)
    if "google" in data:
        store_tokens("google", data["google"])
        results["google"] = True

    return results
```

### Pre-commit Configuration
```yaml
# .pre-commit-config.yaml
repos:
  # Standard hooks
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v5.0.0
    hooks:
      - id: detect-private-key
      - id: check-yaml
      - id: check-added-large-files

  # Custom secret detection using pygrep
  - repo: local
    hooks:
      - id: detect-api-keys
        name: Detect API keys and secrets
        entry: '(?i)(sk-ant-[a-zA-Z0-9_-]+|sk-[a-zA-Z0-9]{20,}|AKIA[0-9A-Z]{16}|ghp_[a-zA-Z0-9]{36}|"access_token"\s*:\s*"[^"]{20,}"|"refresh_token"\s*:\s*"[^"]{20,}"|"client_secret"\s*:\s*"[^"]{10,}"|GMAIL_APP_PASSWORD\s*=\s*["\'][^"\']{8,})'
        language: pygrep
        types: [text]
        exclude: '(\.pre-commit-config\.yaml|RESEARCH\.md|PLAN\.md)$'
```

### File Permission Enforcement
```python
# In config.py or a security utility module
import os
import stat
from pathlib import Path

def enforce_file_permissions(project_root: Path) -> None:
    """Set chmod 600 on sensitive files if they exist."""
    sensitive_files = [
        project_root / ".env",
        project_root / "token_store.json",
        project_root / "credentials.json",
    ]
    for filepath in sensitive_files:
        if filepath.exists():
            current_mode = os.stat(filepath).st_mode
            desired_mode = stat.S_IRUSR | stat.S_IWUSR  # 0o600
            if current_mode & 0o777 != desired_mode:
                os.chmod(filepath, desired_mode)
```

### Dependency Pinning
```bash
# Generate pinned requirements from current environment
# Filter to only project-relevant packages
pip freeze | grep -iE "^(python-dotenv|pyyaml|requests|fitbit|anthropic|google-api-python-client|google-auth-oauthlib|requests-oauthlib|keyring|keyrings.cryptfile|pre-commit)==" > requirements.txt
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Plaintext JSON token storage | System keychain via `keyring` | Standard practice | Tokens encrypted at rest by OS |
| Manual grep for secrets | `pre-commit` framework hooks | pre-commit 2.x+ (2020+) | Automated, runs on every commit |
| `>=` version ranges | Exact pinning (`==`) | pip-tools / modern practice | Reproducible builds |
| World-readable config files | chmod 600 at creation | Always been best practice | Prevents other users reading secrets |

## Open Questions

1. **cryptfile password source**
   - What we know: `keyrings.cryptfile` needs a password to encrypt/decrypt the file. It can be set via `KEYRING_CRYPTFILE_PASSWORD` env var or `kr.keyring_key` programmatically.
   - What's unclear: What password to use on a headless fallback scenario -- hardcoding defeats the purpose, env var is circular (we're trying to protect secrets).
   - Recommendation: For this project (personal machine, macOS), the keychain will work. The cryptfile fallback is a safety net. Use a machine-identifier-derived key or prompt the user interactively on first use.

2. **pip freeze filtering in conda environment**
   - What we know: User's Python is in a conda environment with hundreds of packages. Raw `pip freeze` output would be unusable.
   - What's unclear: Whether user has a virtualenv for this project specifically.
   - Recommendation: Manually pin the 7-8 direct dependencies to their current exact versions from the pip freeze output, plus the 3 new ones (keyring, keyrings.cryptfile, pre-commit).

3. **Google Drive token migration**
   - What we know: `drive_fetcher.py` and `google_setup.py` also use `token_store.json` for Google OAuth tokens.
   - What's unclear: Exact key structure for Google tokens in the JSON file.
   - Recommendation: Include Google tokens in migration alongside Fitbit and Withings.

## Sources

### Primary (HIGH confidence)
- [PyPI keyring 25.7.0](https://pypi.org/project/keyring/) - Version, API, backends
- [keyring documentation](https://keyring.readthedocs.io/) - Backend selection, fallback behavior, programmatic backend setting
- [PyPI pre-commit 4.5.1](https://pypi.org/project/pre-commit/) - Version, installation
- [pre-commit.com](https://pre-commit.com/) - Configuration format, pygrep language, local hooks
- [pre-commit-hooks repo](https://github.com/pre-commit/pre-commit-hooks) - Available built-in hooks (detect-private-key, etc.)
- [PyPI keyrings.cryptfile 1.3.9](https://pypi.org/project/keyrings.cryptfile/) - Encrypted file backend
- Codebase analysis: `data_fetchers.py`, `config.py`, `drive_fetcher.py`, `fitbit_setup.py`, `withings_setup.py`, `google_setup.py`

### Secondary (MEDIUM confidence)
- [keyrings.cryptfile GitHub](https://github.com/frispete/keyrings.cryptfile) - AES-OCB + argon2 details, configuration via env vars
- [pre-commit secret detection patterns](https://blog.gitguardian.com/setting-up-a-pre-commit-git-hook-with-gitguardian-shield-to-scan-for-secrets/) - Regex pattern examples for API keys

### Tertiary (LOW confidence)
- None; all findings verified with official sources

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - Official PyPI pages confirm versions and APIs
- Architecture: HIGH - Based on direct codebase analysis of all callsites
- Pitfalls: HIGH - Known issues from official keyring docs and codebase analysis

**Research date:** 2026-03-09
**Valid until:** 2026-04-09 (stable libraries, 30-day validity)
