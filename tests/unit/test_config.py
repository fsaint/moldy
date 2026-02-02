"""Configuration tests."""

import os

import pytest


def test_settings_defaults():
    """Test default settings values."""
    from moldy.core.config import Settings

    settings = Settings()
    assert settings.env == "development"
    assert settings.api_port == 8080
    assert settings.is_development is True
    assert settings.is_production is False


def test_settings_from_env(monkeypatch):
    """Test settings loaded from environment."""
    monkeypatch.setenv("MOLDY_ENV", "production")
    monkeypatch.setenv("MOLDY_API_PORT", "9000")
    monkeypatch.setenv("MOLDY_LOG_LEVEL", "DEBUG")

    from moldy.core.config import Settings

    settings = Settings()
    assert settings.env == "production"
    assert settings.api_port == 9000
    assert settings.log_level == "DEBUG"
    assert settings.is_production is True


def test_settings_validation():
    """Test settings validation."""
    from moldy.core.config import Settings

    # Should not raise for valid settings
    settings = Settings(
        env="staging",
        api_port=8080,
    )
    assert settings.env == "staging"


def test_audit_log_path_conversion():
    """Test audit log path is converted to Path."""
    from pathlib import Path

    from moldy.core.config import Settings

    settings = Settings(audit_log_path="custom/logs")
    assert isinstance(settings.audit_log_path, Path)
    assert str(settings.audit_log_path) == "custom/logs"
