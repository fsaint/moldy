"""Status command implementation."""

import typer
from rich.console import Console
from rich.table import Table

console = Console()


def show_status() -> None:
    """Show status of all Moldy components."""
    from moldy.cli.api_client import APIClient

    client = APIClient()

    console.print("\n[bold]Moldy System Status[/bold]\n")

    # Check API health
    try:
        health = client.health_check()
        api_status = "[green]Healthy[/green]"
        api_details = health.get("version", "")
    except Exception:
        api_status = "[red]Unavailable[/red]"
        api_details = "Cannot connect to API"

    # Component status table
    table = Table()
    table.add_column("Component", style="cyan")
    table.add_column("Status")
    table.add_column("Details")

    table.add_row("API Server", api_status, api_details)

    # Check security agent
    try:
        sec_status = client.get_security_status()
        if sec_status.get("status") == "active":
            sec_display = "[green]Active[/green]"
        else:
            sec_display = f"[yellow]{sec_status.get('status', 'unknown')}[/yellow]"
        sec_details = f"Violations: {sec_status.get('total_violations', 0)}"
    except Exception:
        sec_display = "[red]Unavailable[/red]"
        sec_details = ""

    table.add_row("Security Agent", sec_display, sec_details)

    # Check Redis
    try:
        import redis
        from moldy.core.config import settings

        r = redis.from_url(settings.redis_url)
        r.ping()
        redis_status = "[green]Connected[/green]"
        redis_details = ""
    except Exception as e:
        redis_status = "[red]Unavailable[/red]"
        redis_details = str(e)[:30]

    table.add_row("Redis", redis_status, redis_details)

    # Check Docker
    try:
        import docker

        docker_client = docker.from_env()
        docker_client.ping()
        docker_status = "[green]Connected[/green]"
        docker_details = ""
    except Exception as e:
        docker_status = "[red]Unavailable[/red]"
        docker_details = str(e)[:30]

    table.add_row("Docker", docker_status, docker_details)

    console.print(table)

    # List running agents
    try:
        agents = client.list_agents(status="active")
        if agents:
            console.print(f"\n[bold]Running Agents: {len(agents)}[/bold]")
            for agent in agents:
                console.print(f"  - {agent['name']} ({agent['id'][:8]})")
        else:
            console.print("\n[dim]No running agents[/dim]")
    except Exception:
        pass
