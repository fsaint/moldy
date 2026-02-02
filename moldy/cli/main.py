"""Main CLI application entry point."""

import typer
from rich.console import Console

from moldy import __version__

# Create main app
app = typer.Typer(
    name="moldy",
    help="Agent Orchestrator - Manage autonomous AI agents in isolated containers",
    no_args_is_help=True,
    rich_markup_mode="rich",
)

console = Console()


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        console.print(f"moldy version {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        None,
        "--version",
        "-v",
        callback=version_callback,
        is_eager=True,
        help="Show version and exit",
    ),
) -> None:
    """Moldy - Agent Orchestrator for autonomous AI agents."""
    pass


@app.command()
def init(
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing configuration"),
) -> None:
    """Initialize Moldy configuration."""
    from moldy.cli.config_cmd import init_config

    init_config(force=force)


@app.command()
def doctor() -> None:
    """Run diagnostic checks on the system."""
    from moldy.cli.doctor import run_diagnostics

    run_diagnostics()


@app.command()
def start(
    detach: bool = typer.Option(False, "--detach", "-d", help="Run in background"),
) -> None:
    """Start the Moldy system (orchestrator, security agent, etc.)."""
    from moldy.cli.start import start_system

    start_system(detach=detach)


@app.command()
def stop() -> None:
    """Stop the Moldy system gracefully."""
    from moldy.cli.stop import stop_system

    stop_system()


@app.command()
def status() -> None:
    """Show status of all Moldy components."""
    from moldy.cli.status import show_status

    show_status()


@app.command()
def logs(
    component: str = typer.Argument(None, help="Component name (e.g., orchestrator, security)"),
    follow: bool = typer.Option(False, "--follow", "-f", help="Follow log output"),
    tail: int = typer.Option(100, "--tail", "-n", help="Number of lines to show"),
) -> None:
    """View logs for a component."""
    from moldy.cli.logs import show_logs

    show_logs(component=component, follow=follow, tail=tail)


# Import and register subcommands
from moldy.cli.agents import app as agents_app
from moldy.cli.auth import app as auth_app
from moldy.cli.config_cmd import app as config_app
from moldy.cli.security_cmd import app as security_app
from moldy.cli.services import app as services_app

app.add_typer(agents_app, name="agent", help="Manage agents")
app.add_typer(auth_app, name="auth", help="Authentication commands")
app.add_typer(config_app, name="config", help="Configuration commands")
app.add_typer(security_app, name="security", help="Security monitoring commands")
app.add_typer(services_app, name="service", help="Manage external service integrations")


@app.command()
def message(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    text: str = typer.Argument(..., help="Message text"),
) -> None:
    """Send a message to an agent."""
    from moldy.cli.messaging import send_message

    send_message(agent_id=agent_id, text=text)


@app.command()
def chat(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
) -> None:
    """Start an interactive chat session with an agent."""
    from moldy.cli.messaging import interactive_chat

    interactive_chat(agent_id=agent_id)


@app.command()
def kill(
    agent_id: str = typer.Argument(..., help="Agent ID or name to emergency kill"),
    force: bool = typer.Option(False, "--force", "-f", help="Force kill without confirmation"),
) -> None:
    """Emergency kill an agent (security command)."""
    from moldy.cli.security_cmd import emergency_kill

    emergency_kill(agent_id=agent_id, force=force)


if __name__ == "__main__":
    app()
