"""Slice 1a: configuration loading (FR support: fail-closed defaults, no secret leakage)."""
import pytest

from otd.config import ConfigError, Settings

GOOD = {
    "DB_APP_USER": "otd_app",
    "DB_APP_PASSWORD": "s3cret-app",
    "DB_SYNC_USER": "otd_sync",
    "DB_SYNC_PASSWORD": "s3cret-sync",
    "DB_VAULT_USER": "otd_vault",
    "DB_VAULT_PASSWORD": "s3cret-vault",
    "APP_SECRET": "long-random-secret",
}


def env(**overrides):
    e = dict(GOOD)
    e.update(overrides)
    return e


def test_defaults_match_the_reports():
    s = Settings.from_env(GOOD)
    assert (s.mysql_host, s.mysql_port, s.mysql_database) == ("127.0.0.1", 3307, "otd_core")
    assert s.stall_days == 14
    assert s.irb_followup_days == 14
    assert s.annual_review_days == 365
    assert s.sync_max_sessions == 25
    assert s.sync_daily_call_budget == 25000
    assert s.sync_manual_cooldown_seconds == 120


def test_missing_required_values_are_all_reported():
    with pytest.raises(ConfigError) as exc:
        Settings.from_env({})
    for name in ("DB_APP_USER", "DB_APP_PASSWORD", "APP_SECRET"):
        assert name in str(exc.value)


def test_placeholder_secrets_are_rejected():
    with pytest.raises(ConfigError) as exc:
        Settings.from_env(env(APP_SECRET="change-me"))
    assert "APP_SECRET" in str(exc.value)


def test_invalid_integer_is_rejected():
    with pytest.raises(ConfigError):
        Settings.from_env(env(STALL_DAYS="soon"))


def test_non_positive_thresholds_are_rejected():
    with pytest.raises(ConfigError):
        Settings.from_env(env(STALL_DAYS="0"))


def test_invalid_ai_mode_is_rejected():
    with pytest.raises(ConfigError):
        Settings.from_env(env(AI_MODE="autopilot"))


def test_ai_defaults_to_manual():
    assert Settings.from_env(GOOD).effective_ai_mode == "manual"


@pytest.mark.parametrize(
    "attestation,key,expected",
    [
        ("false", "k", "manual"),  # no OIT attestation -> fail closed
        ("true", "", "manual"),  # attested but no key -> fail closed
        ("true", "k", "real"),
    ],
)
def test_real_ai_mode_fails_closed(attestation, key, expected):
    s = Settings.from_env(
        env(AI_MODE="real", AI_ATTESTATION_VERIFIED=attestation, AI_API_KEY=key, AI_MODEL="m")
    )
    assert s.effective_ai_mode == expected


def test_db_params_per_role():
    s = Settings.from_env(GOOD)
    assert s.db_params("app") == {
        "host": "127.0.0.1", "port": 3307, "user": "otd_app",
        "password": "s3cret-app", "database": "otd_core",
    }
    assert s.db_params("vault")["user"] == "otd_vault"
    # Schema isolation: only the vault role points at the restricted vault schema.
    assert s.db_params("vault")["database"] == "otd_vault"
    assert s.db_params("sync")["database"] == "otd_core"
    with pytest.raises(ConfigError):
        s.db_params("root")


def test_repr_never_leaks_secrets():
    s = Settings.from_env(env(AI_API_KEY="sk-live-123"))
    text = repr(s)
    for secret in ("s3cret-app", "s3cret-sync", "s3cret-vault", "long-random-secret", "sk-live-123"):
        assert secret not in text


# ---------- admin (migration) role ----------
def test_admin_role_requires_the_root_password():
    s = Settings.from_env(GOOD)
    with pytest.raises(ConfigError):
        s.db_params("admin")


def test_admin_role_uses_root_when_configured():
    s = Settings.from_env(env(MYSQL_ROOT_PASSWORD="root-s3cret"))
    p = s.db_params("admin")
    assert (p["user"], p["password"], p["database"]) == ("root", "root-s3cret", "otd_core")


def test_placeholder_root_password_is_rejected():
    with pytest.raises(ConfigError):
        Settings.from_env(env(MYSQL_ROOT_PASSWORD="change-me"))


def test_repr_never_leaks_the_root_password():
    assert "root-s3cret" not in repr(Settings.from_env(env(MYSQL_ROOT_PASSWORD="root-s3cret")))


def test_app_secret_is_exposed_for_session_signing_but_never_in_repr():
    s = Settings.from_env(GOOD)
    assert s.app_secret == "long-random-secret"
    assert "long-random-secret" not in repr(s)


# ---- slice 10: OpenAI-compatible provider URL -------------------------------------------------
def test_ai_api_url_defaults_to_empty_meaning_anthropic():
    assert Settings.from_env(GOOD).ai_api_url == ""


def test_ai_api_url_accepts_https_and_trims_whitespace():
    s = Settings.from_env(env(AI_API_URL="  https://chat.example.edu/openai/chat/completions \n"))
    assert s.ai_api_url == "https://chat.example.edu/openai/chat/completions"


@pytest.mark.parametrize("bad", ["http://chat.example.edu/v1/chat/completions", "chat.example.edu", "ftp://x/y",
                                 "https://", "javascript:alert(1)"])
def test_ai_api_url_must_be_an_https_url(bad):
    with pytest.raises(ConfigError, match="AI_API_URL"):
        Settings.from_env(env(AI_API_URL=bad))


# ---- slice 10b: provider selector with per-provider settings ----------------------------------
def test_provider_defaults_to_anthropic_and_is_inferred_openai_from_a_url():
    assert Settings.from_env(GOOD).ai_provider == "anthropic"
    assert Settings.from_env(env(AI_API_URL="https://x.example.edu/v1/chat/completions")).ai_provider == "openai"


def test_unknown_provider_is_rejected():
    with pytest.raises(ConfigError, match="AI_PROVIDER"):
        Settings.from_env(env(AI_PROVIDER="skynet"))


def test_anthropic_provider_ignores_the_openai_block():
    s = Settings.from_env(env(AI_MODE="real", AI_ATTESTATION_VERIFIED="true", AI_PROVIDER="anthropic",
                              AI_ANTHROPIC_API_KEY="sk-ant-1", AI_ANTHROPIC_MODEL="claude-x",
                              AI_OPENAI_API_KEY="sk-oa-2", AI_OPENAI_MODEL="mini",
                              AI_OPENAI_API_URL="https://x.example.edu/v1/chat/completions"))
    assert (s.ai_provider, s.ai_model, s.ai_api_key, s.ai_api_url) == ("anthropic", "claude-x", "sk-ant-1", "")
    assert s.effective_ai_mode == "real"


def test_openai_provider_uses_its_own_block():
    s = Settings.from_env(env(AI_MODE="real", AI_ATTESTATION_VERIFIED="true", AI_PROVIDER="openai",
                              AI_ANTHROPIC_API_KEY="sk-ant-1", AI_ANTHROPIC_MODEL="claude-x",
                              AI_OPENAI_API_KEY="sk-oa-2", AI_OPENAI_MODEL="mini",
                              AI_OPENAI_API_URL="https://x.example.edu/v1/chat/completions"))
    assert (s.ai_provider, s.ai_model, s.ai_api_key) == ("openai", "mini", "sk-oa-2")
    assert s.ai_api_url == "https://x.example.edu/v1/chat/completions"


def test_generic_ai_settings_remain_a_fallback_for_both_providers():
    s = Settings.from_env(env(AI_MODE="real", AI_ATTESTATION_VERIFIED="true", AI_API_KEY="k", AI_MODEL="m"))
    assert (s.ai_provider, s.ai_model, s.ai_api_key) == ("anthropic", "m", "k")


def test_openai_provider_without_a_url_is_rejected():
    with pytest.raises(ConfigError, match="AI_OPENAI_API_URL"):
        Settings.from_env(env(AI_PROVIDER="openai"))


def test_provider_keys_are_not_in_repr():
    s = Settings.from_env(env(AI_ANTHROPIC_API_KEY="sk-ant-secret", AI_OPENAI_API_KEY="sk-oa-secret"))
    assert "sk-ant-secret" not in repr(s) and "sk-oa-secret" not in repr(s)


# ---- slice 11: Salesforce read-only credential ------------------------------------------------
def test_sfdc_token_defaults_to_empty_and_disables_sync():
    s = Settings.from_env(GOOD)
    assert s.sfdc_api_token == "" and s.sync_enabled is False


def test_sfdc_token_enables_sync_and_stays_out_of_repr():
    s = Settings.from_env(env(SFDC_API_TOKEN="  tok-secret-123 "))
    assert s.sfdc_api_token == "tok-secret-123" and s.sync_enabled is True
    assert "tok-secret-123" not in repr(s)


def test_sfdc_mock_url_must_be_http_or_https():
    assert Settings.from_env(env(SFDC_MOCK_URL="http://localhost:8081")).sfdc_mock_url == "http://localhost:8081"
    with pytest.raises(ConfigError, match="SFDC_MOCK_URL"):
        Settings.from_env(env(SFDC_MOCK_URL="file:///etc/passwd"))
