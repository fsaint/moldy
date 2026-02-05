"""Agent management CLI commands."""

from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Manage agents")
console = Console()


def get_api_client():
    """Get configured API client."""
    from moldy.cli.api_client import APIClient

    return APIClient()


def parse_service(value: str) -> tuple[str, dict[str, str]]:
    """Parse a --service value like 'zendesk:api_key=sk-xxx,org=acme'.

    Returns (service_id, credentials_dict).
    """
    if ":" not in value:
        raise typer.BadParameter(
            f"Invalid service format '{value}'. Expected service_id:key=value[,key=value]"
        )
    service_id, creds_str = value.split(":", 1)
    credentials: dict[str, str] = {}
    for pair in creds_str.split(","):
        if "=" not in pair:
            raise typer.BadParameter(
                f"Invalid credential '{pair}'. Expected key=value"
            )
        k, v = pair.split("=", 1)
        credentials[k.strip()] = v.strip()
    return service_id.strip(), credentials


@app.command("create")
def create_agent(
    name: str = typer.Argument(..., help="Agent name"),
    role: str = typer.Option(..., "--role", "-r", help="Agent role description"),
    tools: Optional[str] = typer.Option(
        None, "--tools", "-t", help="Comma-separated list of allowed tools"
    ),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="LLM model to use"),
    service: Optional[list[str]] = typer.Option(
        None, "--service", help="Service to provision (format: service_id:key=value[,key=value])"
    ),
) -> None:
    """Create a new agent."""
    client = get_api_client()

    tools_list = [t.strip() for t in tools.split(",")] if tools else []

    with console.status(f"Creating agent '{name}'..."):
        try:
            result = client.create_agent(
                name=name,
                role=role,
                tools=tools_list,
                model=model,
            )
            console.print(f"[green]Agent created successfully![/green]")
            console.print(f"  ID: {result['id']}")
            console.print(f"  Name: {result['name']}")
            console.print(f"  Status: {result['status']}")

            # Provision services
            if service:
                for svc_str in service:
                    service_id, credentials = parse_service(svc_str)
                    svc_result = client.provision_service(result["id"], service_id, credentials)
                    console.print(
                        f"  Service: {svc_result.get('service_name', service_id)} - {svc_result.get('status', 'provisioned')}"
                    )
        except Exception as e:
            console.print(f"[red]Error creating agent: {e}[/red]")
            raise typer.Exit(1)


@app.command("update")
def update_agent(
    name: str = typer.Argument(..., help="Agent ID or name"),
    role: Optional[str] = typer.Option(None, "--role", "-r", help="Updated role description"),
    tools: Optional[str] = typer.Option(
        None, "--tools", "-t", help="Comma-separated list of allowed tools"
    ),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="LLM model to use"),
    service: Optional[list[str]] = typer.Option(
        None, "--service", help="Service to provision (format: service_id:key=value[,key=value])"
    ),
) -> None:
    """Update an existing agent's configuration."""
    client = get_api_client()

    tools_list = [t.strip() for t in tools.split(",")] if tools else None

    with console.status(f"Updating agent '{name}'..."):
        try:
            result = client.update_agent(
                agent_id=name,
                role=role,
                tools=tools_list,
                model=model,
            )
            console.print(f"[green]Agent '{name}' updated successfully.[/green]")
            if role:
                console.print(f"  Role: {result.get('role', role)}")

            # Provision services
            if service:
                agent_id = result.get("id", name)
                for svc_str in service:
                    service_id, credentials = parse_service(svc_str)
                    svc_result = client.provision_service(agent_id, service_id, credentials)
                    console.print(
                        f"  Service: {svc_result.get('service_name', service_id)} - {svc_result.get('status', 'provisioned')}"
                    )
        except Exception as e:
            console.print(f"[red]Error updating agent: {e}[/red]")
            raise typer.Exit(1)


@app.command("list")
def list_agents(
    status: Optional[str] = typer.Option(None, "--status", "-s", help="Filter by status"),
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """List all agents."""
    client = get_api_client()

    try:
        agents = client.list_agents(status=status)

        if json_output:
            import json

            console.print(json.dumps(agents, indent=2))
            return

        if not agents:
            console.print("[yellow]No agents found.[/yellow]")
            return

        table = Table(title="Agents")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="green")
        table.add_column("Role")
        table.add_column("Status")
        table.add_column("Container")
        table.add_column("Tools")

        for agent in agents:
            status_style = {
                "active": "green",
                "stopped": "yellow",
                "error": "red",
                "created": "blue",
            }.get(agent.get("status", ""), "")

            table.add_row(
                agent.get("id", "")[:8],
                agent.get("name", ""),
                agent.get("role", "")[:30],
                f"[{status_style}]{agent.get('status', '')}[/{status_style}]",
                agent.get("container_id", "-")[:12] if agent.get("container_id") else "-",
                ", ".join(agent.get("tools", [])) or "-",
            )

        console.print(table)

    except Exception as e:
        console.print(f"[red]Error listing agents: {e}[/red]")
        raise typer.Exit(1)


@app.command("show")
def show_agent(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Show details of an agent."""
    client = get_api_client()

    try:
        agent = client.get_agent(agent_id)

        if json_output:
            import json

            console.print(json.dumps(agent, indent=2))
            return

        console.print(f"\n[bold]Agent: {agent['name']}[/bold]\n")
        console.print(f"  ID:           {agent['id']}")
        console.print(f"  Role:         {agent['role']}")
        console.print(f"  Status:       {agent['status']}")
        console.print(f"  Tools:        {', '.join(agent.get('tools', [])) or 'None'}")
        console.print(f"  Model:        {agent.get('model', 'default')}")
        console.print(f"  Container ID: {agent.get('container_id', 'Not running')}")
        console.print(f"  Created:      {agent.get('created_at', 'Unknown')}")

    except Exception as e:
        console.print(f"[red]Error showing agent: {e}[/red]")
        raise typer.Exit(1)


@app.command("delete")
def delete_agent(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    force: bool = typer.Option(False, "--force", "-f", help="Force delete without confirmation"),
) -> None:
    """Delete an agent."""
    client = get_api_client()

    if not force:
        confirm = typer.confirm(f"Are you sure you want to delete agent '{agent_id}'?")
        if not confirm:
            console.print("[yellow]Aborted.[/yellow]")
            raise typer.Exit(0)

    with console.status(f"Deleting agent '{agent_id}'..."):
        try:
            client.delete_agent(agent_id)
            console.print(f"[green]Agent '{agent_id}' deleted successfully.[/green]")
        except Exception as e:
            console.print(f"[red]Error deleting agent: {e}[/red]")
            raise typer.Exit(1)


@app.command("start")
def start_agent(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
) -> None:
    """Start an agent's container."""
    client = get_api_client()

    with console.status(f"Starting agent '{agent_id}'..."):
        try:
            result = client.start_agent(agent_id)
            console.print(f"[green]Agent '{agent_id}' started successfully.[/green]")
            console.print(f"  Container ID: {result.get('container_id', 'Unknown')[:12]}")
        except Exception as e:
            console.print(f"[red]Error starting agent: {e}[/red]")
            raise typer.Exit(1)


@app.command("stop")
def stop_agent(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
) -> None:
    """Stop an agent's container."""
    client = get_api_client()

    with console.status(f"Stopping agent '{agent_id}'..."):
        try:
            client.stop_agent(agent_id)
            console.print(f"[green]Agent '{agent_id}' stopped successfully.[/green]")
        except Exception as e:
            console.print(f"[red]Error stopping agent: {e}[/red]")
            raise typer.Exit(1)


@app.command("restart")
def restart_agent(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
) -> None:
    """Restart an agent's container."""
    client = get_api_client()

    with console.status(f"Restarting agent '{agent_id}'..."):
        try:
            client.restart_agent(agent_id)
            console.print(f"[green]Agent '{agent_id}' restarted successfully.[/green]")
        except Exception as e:
            console.print(f"[red]Error restarting agent: {e}[/red]")
            raise typer.Exit(1)
