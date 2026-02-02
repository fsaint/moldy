"""Configuration CLI commands."""

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Configuration commands")
console = Console()

CONFIG_DIR = Path.home() / ".moldy"
CONFIG_FILE = CONFIG_DIR / "config.toml"
ENV_FILE = Path.cwd() / ".env"


def init_config(force: bool = False) -> None:
    """Initialize Moldy configuration."""
    # Create config directory
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    # Create .env file if not exists
    if ENV_FILE.exists() and not force:
        console.print(f"[yellow].env file already exists at {ENV_FILE}[/yellow]")
        console.print("Use --force to overwrite.")
    else:
        env_content = """# Moldy Configuration
MOLDY_ENV=development
MOLDY_DATABASE_URL=sqlite+aiosqlite:///data/moldy.db
MOLDY_REDIS_URL=redis://localhost:6379
MOLDY_SECRET_KEY=change-this-to-a-secure-secret-key
MOLDY_LOG_LEVEL=INFO

# LLM API Keys (uncomment and set as needed)
# MOLDY_ANTHROPIC_API_KEY=your-anthropic-key
# MOLDY_OPENAI_API_KEY=your-openai-key
# MOLDY_DEFAULT_LLM_PROVIDER=anthropic
# MOLDY_DEFAULT_MODEL=claude-sonnet-4-20250514

# Docker settings
# MOLDY_DOCKER_NETWORK=moldy-network
# MOLDY_CONTAINER_MEMORY_LIMIT=512m
# MOLDY_CONTAINER_CPU_LIMIT=0.5
"""
        ENV_FILE.write_text(env_content)
        console.print(f"[green]Created .env file at {ENV_FILE}[/green]")

    # Create data directory
    data_dir = Path.cwd() / "data"
    data_dir.mkdir(exist_ok=True)
    console.print(f"[green]Created data directory at {data_dir}[/green]")

    # Create audit_logs directory
    audit_dir = Path.cwd() / "audit_logs"
    audit_dir.mkdir(exist_ok=True)
    console.print(f"[green]Created audit_logs directory at {audit_dir}[/green]")

    console.print("\n[bold green]Moldy initialized successfully![/bold green]")
    console.print("\nNext steps:")
    console.print("  1. Edit .env to configure your settings")
    console.print("  2. Run 'moldy doctor' to verify setup")
    console.print("  3. Run 'moldy start' to start the system")


@app.command("show")
def show_config() -> None:
    """Show current configuration."""
    from moldy.core.config import settings

    table = Table(title="Current Configuration")
    table.add_column("Setting", style="cyan")
    table.add_column("Value", style="green")

    # Show non-sensitive settings
    table.add_row("Environment", settings.env)
    table.add_row("API Host", settings.api_host)
    table.add_row("API Port", str(settings.api_port))
    table.add_row("Database URL", _mask_url(settings.database_url))
    table.add_row("Redis URL", _mask_url(settings.redis_url))
    table.add_row("Log Level", settings.log_level)
    table.add_row("Docker Network", settings.docker_network)
    table.add_row("Agent Image", settings.agent_image)
    table.add_row("Memory Limit", settings.container_memory_limit)
    table.add_row("CPU Limit", str(settings.container_cpu_limit))
    table.add_row("Default LLM", settings.default_llm_provider)
    table.add_row("Default Model", settings.default_model)
    table.add_row("Anthropic Key", "***" if settings.anthropic_api_key else "Not set")
    table.add_row("OpenAI Key", "***" if settings.openai_api_key else "Not set")
    table.add_row("Security Agent", "Enabled" if settings.security_agent_enabled else "Disabled")

    console.print(table)


@app.command("validate")
def validate_config() -> None:
    """Validate configuration settings."""
    from moldy.core.config import settings

    errors = []
    warnings = []

    # Check secret key
    if settings.secret_key == "development-secret-key-change-in-production":
        if settings.is_production:
            errors.append("Secret key must be changed in production")
        else:
            warnings.append("Using default secret key (OK for development)")

    # Check LLM keys
    if not settings.anthropic_api_key and not settings.openai_api_key:
        warnings.append("No LLM API keys configured - agents won't be able to use LLMs")

    # Check database URL
    if "sqlite" in settings.database_url and settings.is_production:
        warnings.append("SQLite is not recommended for production use")

    # Print results
    if errors:
        console.print("[red]Configuration Errors:[/red]")
        for error in errors:
            console.print(f"  [red]✗[/red] {error}")

    if warnings:
        console.print("[yellow]Configuration Warnings:[/yellow]")
        for warning in warnings:
            console.print(f"  [yellow]![/yellow] {warning}")

    if not errors and not warnings:
        console.print("[green]Configuration is valid![/green]")
    elif not errors:
        console.print("\n[green]Configuration is valid with warnings.[/green]")
    else:
        raise typer.Exit(1)


def _mask_url(url: str) -> str:
    """Mask sensitive parts of URLs."""
    if "@" in url:
        # Mask password in URL
        import re
        return re.sub(r"://([^:]+):([^@]+)@", r"://\1:***@", url)
    return url
