"""Basic CLI tests for Sprint 0."""

from typer.testing import CliRunner

from moldy import __version__
from moldy.cli.main import app

runner = CliRunner()


def test_cli_help():
    """Test that CLI shows help."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Agent Orchestrator" in result.stdout


def test_cli_version():
    """Test version command."""
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_cli_agent_help():
    """Test agent subcommand help."""
    result = runner.invoke(app, ["agent", "--help"])
    assert result.exit_code == 0
    assert "create" in result.stdout
    assert "list" in result.stdout
    assert "delete" in result.stdout


def test_cli_auth_help():
    """Test auth subcommand help."""
    result = runner.invoke(app, ["auth", "--help"])
    assert result.exit_code == 0
    assert "login" in result.stdout
    assert "logout" in result.stdout


def test_cli_config_help():
    """Test config subcommand help."""
    result = runner.invoke(app, ["config", "--help"])
    assert result.exit_code == 0
    assert "show" in result.stdout
    assert "validate" in result.stdout


def test_cli_security_help():
    """Test security subcommand help."""
    result = runner.invoke(app, ["security", "--help"])
    assert result.exit_code == 0
    assert "status" in result.stdout
    assert "logs" in result.stdout
    assert "rules" in result.stdout
