"""Security monitoring CLI commands."""

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Security monitoring commands")
console = Console()


def get_api_client():
    """Get configured API client."""
    from moldy.cli.api_client import APIClient

    return APIClient()


@app.command("status")
def security_status() -> None:
    """Show security agent status."""
    client = get_api_client()

    try:
        status = client.get_security_status()

        console.print("\n[bold]Security Agent Status[/bold]\n")
        status_color = "green" if status.get("status") == "active" else "red"
        console.print(f"  Status:          [{status_color}]{status.get('status', 'unknown')}[/{status_color}]")
        console.print(f"  Uptime:          {status.get('uptime', 'unknown')}")
        console.print(f"  Violations:      {status.get('total_violations', 0)}")
        console.print(f"  Blocked Actions: {status.get('blocked_actions', 0)}")
        console.print(f"  Active Rules:    {status.get('active_rules', 0)}")

    except Exception as e:
        console.print(f"[red]Error getting security status: {e}[/red]")
        raise typer.Exit(1)


@app.command("logs")
def security_logs(
    limit: int = typer.Option(50, "--limit", "-n", help="Number of log entries"),
    level: str = typer.Option(None, "--level", "-l", help="Filter by level (info, warning, violation)"),
    agent_id: str = typer.Option(None, "--agent", "-a", help="Filter by agent ID"),
) -> None:
    """View security audit logs."""
    client = get_api_client()

    try:
        logs = client.get_security_logs(limit=limit, level=level, agent_id=agent_id)

        if not logs:
            console.print("[yellow]No security logs found.[/yellow]")
            return

        table = Table(title="Security Audit Logs")
        table.add_column("Timestamp", style="dim")
        table.add_column("Level")
        table.add_column("Agent")
        table.add_column("Event")
        table.add_column("Details")

        for log in logs:
            level_style = {
                "info": "blue",
                "warning": "yellow",
                "violation": "red",
                "blocked": "red bold",
            }.get(log.get("level", ""), "")

            table.add_row(
                log.get("timestamp", ""),
                f"[{level_style}]{log.get('level', '')}[/{level_style}]",
                log.get("agent_id", "-")[:8] if log.get("agent_id") else "-",
                log.get("event", ""),
                log.get("details", "")[:50],
            )

        console.print(table)

    except Exception as e:
        console.print(f"[red]Error getting security logs: {e}[/red]")
        raise typer.Exit(1)


@app.command("rules")
def list_rules(
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """List active security rules."""
    client = get_api_client()

    try:
        rules = client.get_security_rules()

        if json_output:
            import json

            console.print(json.dumps(rules, indent=2))
            return

        table = Table(title="Security Rules")
        table.add_column("ID", style="cyan")
        table.add_column("Name")
        table.add_column("Type")
        table.add_column("Action")
        table.add_column("Enabled")

        for rule in rules:
            enabled_style = "green" if rule.get("enabled") else "red"
            table.add_row(
                rule.get("id", ""),
                rule.get("name", ""),
                rule.get("type", ""),
                rule.get("action", ""),
                f"[{enabled_style}]{rule.get('enabled', False)}[/{enabled_style}]",
            )

        console.print(table)

    except Exception as e:
        console.print(f"[red]Error getting security rules: {e}[/red]")
        raise typer.Exit(1)


def emergency_kill(agent_id: str, force: bool = False) -> None:
    """Emergency kill an agent."""
    client = get_api_client()

    if not force:
        console.print(f"[red bold]WARNING: This will immediately terminate agent '{agent_id}'![/red bold]")
        confirm = typer.confirm("Are you sure you want to proceed?")
        if not confirm:
            console.print("[yellow]Aborted.[/yellow]")
            raise typer.Exit(0)

    with console.status(f"Emergency killing agent '{agent_id}'..."):
        try:
            client.kill_agent(agent_id)
            console.print(f"[green]Agent '{agent_id}' has been terminated.[/green]")
            console.print("[yellow]This action has been logged in the security audit.[/yellow]")
        except Exception as e:
            console.print(f"[red]Error killing agent: {e}[/red]")
            raise typer.Exit(1)
