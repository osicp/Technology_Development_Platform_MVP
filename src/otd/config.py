"""Application settings loaded from environment variables.

Standard library only. Fail-closed by design: AI runs in real mode only when
the OIT attestation flag is true AND an API key is present (architecture report v2).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping
from urllib.parse import urlparse

PLACEHOLDER = "change-me"
_REQUIRED = (
    "DB_APP_USER", "DB_APP_PASSWORD",
    "DB_SYNC_USER", "DB_SYNC_PASSWORD",
    "DB_VAULT_USER", "DB_VAULT_PASSWORD",
    "APP_SECRET",
)
_SECRETS = ("DB_APP_PASSWORD", "DB_SYNC_PASSWORD", "DB_VAULT_PASSWORD", "APP_SECRET")
_DB_ROLES = ("app", "sync", "vault")
_ALL_ROLES = _DB_ROLES + ("admin",)  # "admin" = MySQL root, used only for schema migrations
VAULT_DATABASE = "otd_vault"  # restricted schema, reachable only by the vault role


class ConfigError(ValueError):
    """Raised when configuration is missing or invalid."""


def _int(env: Mapping[str, str], name: str, default: int, minimum: int = 1) -> int:
    raw = env.get(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from None
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _http_url(env: Mapping[str, str], name: str, default: str) -> str:
    value = (env.get(name) or default).strip()
    if not (value.startswith(("http://", "https://")) and urlparse(value).netloc):
        raise ConfigError(f"{name} must be an http(s) URL, got {value!r}")
    return value


AI_PROVIDERS = ("anthropic", "openai")


def _ai_provider_settings(env: Mapping[str, str]) -> dict:
    """Resolve the AI provider and its model, key and URL.

    AI_PROVIDER picks 'anthropic' or 'openai' (OpenAI-compatible chat completions). Each provider reads its own
    AI_<PROVIDER>_API_KEY / _MODEL / _API_URL, falling back to the generic AI_API_KEY / AI_MODEL / AI_API_URL, so
    both blocks can sit in .env and one line switches between them. With no AI_PROVIDER, a URL implies 'openai'.
    The URL must be https so a key is never sent in clear text.
    """
    def pick(name: str, prefix: str) -> str:
        return (env.get(f"AI_{prefix}_{name}") or env.get(f"AI_{name}") or "").strip()

    provider = (env.get("AI_PROVIDER") or "").strip().lower()
    if provider and provider not in AI_PROVIDERS:
        raise ConfigError(f"AI_PROVIDER must be one of {AI_PROVIDERS}, got {provider!r}")
    if not provider:
        provider = "openai" if pick("API_URL", "OPENAI") else "anthropic"
    prefix = provider.upper()
    url = ""
    if provider == "openai":
        url = pick("API_URL", "OPENAI")
        name = "AI_OPENAI_API_URL" if env.get("AI_OPENAI_API_URL") else "AI_API_URL"
        if not url:
            raise ConfigError("AI_OPENAI_API_URL (or AI_API_URL) is required when AI_PROVIDER=openai")
        if not (url.startswith("https://") and urlparse(url).netloc):
            raise ConfigError(f"{name} must be an https:// URL, got {url!r}")
    return {"provider": provider, "model": pick("MODEL", prefix), "key": pick("API_KEY", prefix), "url": url}


@dataclass(frozen=True)
class Settings:
    mysql_host: str
    mysql_port: int
    mysql_database: str
    stall_days: int
    irb_followup_days: int
    annual_review_days: int
    sync_max_sessions: int
    sync_daily_call_budget: int
    sync_manual_cooldown_seconds: int
    ai_mode: str
    ai_attestation_verified: bool
    ai_provider: str
    ai_model: str
    ai_api_url: str
    sfdc_mock_url: str
    # Secrets are excluded from repr so they never reach logs.
    _db_users: dict = field(repr=False)
    _db_passwords: dict = field(repr=False)
    _app_secret: str = field(repr=False)
    _ai_api_key: str = field(repr=False)
    _sfdc_token: str = field(repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        missing = [n for n in _REQUIRED if not env.get(n)]
        if missing:
            raise ConfigError("Missing required settings: " + ", ".join(missing))
        placeholders = [n for n in _SECRETS + ("MYSQL_ROOT_PASSWORD",) if env.get(n) == PLACEHOLDER]
        if placeholders:
            raise ConfigError("Replace placeholder values for: " + ", ".join(placeholders))

        provider = _ai_provider_settings(env)
        ai_mode = env.get("AI_MODE", "manual")
        if ai_mode not in ("manual", "real"):
            raise ConfigError(f"AI_MODE must be 'manual' or 'real', got {ai_mode!r}")

        return cls(
            mysql_host=env.get("MYSQL_HOST", "127.0.0.1"),
            mysql_port=_int(env, "MYSQL_PORT", 3307),
            mysql_database=env.get("MYSQL_DATABASE", "otd_core"),
            stall_days=_int(env, "STALL_DAYS", 14),
            irb_followup_days=_int(env, "IRB_FOLLOWUP_DAYS", 14),
            annual_review_days=_int(env, "ANNUAL_REVIEW_DAYS", 365),
            sync_max_sessions=_int(env, "SYNC_MAX_SESSIONS", 25),
            sync_daily_call_budget=_int(env, "SYNC_DAILY_CALL_BUDGET", 25000),
            sync_manual_cooldown_seconds=_int(env, "SYNC_MANUAL_COOLDOWN_SECONDS", 120),
            ai_mode=ai_mode,
            ai_attestation_verified=env.get("AI_ATTESTATION_VERIFIED", "false").lower() == "true",
            ai_provider=provider["provider"],
            ai_model=provider["model"],
            ai_api_url=provider["url"],
            sfdc_mock_url=_http_url(env, "SFDC_MOCK_URL", "http://localhost:8081"),
            _db_users={**{r: env[f"DB_{r.upper()}_USER"] for r in _DB_ROLES}, "admin": "root"},
            _db_passwords={
                **{r: env[f"DB_{r.upper()}_PASSWORD"] for r in _DB_ROLES},
                "admin": env.get("MYSQL_ROOT_PASSWORD", ""),
            },
            _app_secret=env["APP_SECRET"],
            _ai_api_key=provider["key"],
            _sfdc_token=(env.get("SFDC_API_TOKEN") or "").strip(),
        )

    @property
    def effective_ai_mode(self) -> str:
        """'real' only with attestation and a key; otherwise fail closed to 'manual'."""
        if self.ai_mode == "real" and self.ai_attestation_verified and self._ai_api_key:
            return "real"
        return "manual"

    @property
    def app_secret(self) -> str:
        return self._app_secret

    @property
    def sfdc_api_token(self) -> str:
        return self._sfdc_token

    @property
    def sync_enabled(self) -> bool:
        """Salesforce sync runs only with a read-only credential configured (fail closed)."""
        return bool(self._sfdc_token)

    @property
    def ai_api_key(self) -> str:
        return self._ai_api_key

    def db_params(self, role: str) -> dict:
        if role not in _ALL_ROLES:
            raise ConfigError(f"Unknown database role {role!r}; expected one of {_ALL_ROLES}")
        if role == "admin" and not self._db_passwords["admin"]:
            raise ConfigError("MYSQL_ROOT_PASSWORD is required for the admin (migration) role")
        return {
            "host": self.mysql_host,
            "port": self.mysql_port,
            "user": self._db_users[role],
            "password": self._db_passwords[role],
            "database": VAULT_DATABASE if role == "vault" else self.mysql_database,
        }
