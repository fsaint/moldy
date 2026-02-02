"""Service provisioning CLI commands."""

import json
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Manage external service integrations")
console = Console()


def get_api_client():
    """Get configured API client."""
    from moldy.cli.api_client import APIClient
    return APIClient()


@app.command("list")
def list_services(
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """List all available services that can be provisioned."""
    client = get_api_client()

    try:
        services = client._request("GET", "/services")

        if json_output:
            console.print(json.dumps(services, indent=2))
            return

        table = Table(title="Available Services")
        table.add_column("ID", style="cyan")
        table.add_column("", width=2)
        table.add_column("Name")
        table.add_column("Type")
        table.add_column("Description")

        for svc in services:
            table.add_row(
                svc["id"],
                svc.get("icon", ""),
                svc["name"],
                svc["type"],
                svc.get("description", "")[:40],
            )

        console.print(table)

    except Exception as e:
        console.print(f"[red]Error listing services: {e}[/red]")
        raise typer.Exit(1)


@app.command("show")
def show_agent_services(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Show services provisioned for an agent."""
    client = get_api_client()

    try:
        services = client._request("GET", f"/agents/{agent_id}/services")

        if json_output:
            console.print(json.dumps(services, indent=2))
            return

        if not services:
            console.print(f"[yellow]No services provisioned for agent '{agent_id}'[/yellow]")
            return

        table = Table(title=f"Services for {agent_id}")
        table.add_column("", width=2)
        table.add_column("Service")
        table.add_column("Status")
        table.add_column("Provisioned")

        for svc in services:
            status_style = {
                "connected": "green",
                "pending": "yellow",
                "expired": "red",
                "revoked": "dim",
                "error": "red",
            }.get(svc.get("status", ""), "")

            table.add_row(
                svc.get("service_icon", ""),
                svc["service_name"],
                f"[{status_style}]{svc['status']}[/{status_style}]",
                svc.get("created_at", "")[:10] if svc.get("created_at") else "-",
            )

        console.print(table)

    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(1)


@app.command("add")
def provision_service(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    service_id: str = typer.Argument(..., help="Service ID (e.g., gmail, slack)"),
    api_key: Optional[str] = typer.Option(None, "--api-key", "-k", help="API key for the service"),
    token: Optional[str] = typer.Option(None, "--token", "-t", help="Access token"),
    credentials_file: Optional[str] = typer.Option(None, "--credentials", "-c", help="Path to credentials JSON file"),
) -> None:
    """Provision a service for an agent.

    Examples:
        moldy service add my-agent telegram --api-key "123456:ABC..."
        moldy service add my-agent gmail --credentials oauth_tokens.json
    """
    client = get_api_client()

    # Build credentials
    credentials = {}

    if credentials_file:
        try:
            with open(credentials_file) as f:
                credentials = json.load(f)
        except Exception as e:
            console.print(f"[red]Error reading credentials file: {e}[/red]")
            raise typer.Exit(1)
    elif api_key:
        credentials = {"api_key": api_key}
    elif token:
        credentials = {"access_token": token}
    else:
        # Prompt for credentials
        console.print(f"\n[bold]Provisioning {service_id} for {agent_id}[/bold]")

        # Get service info
        try:
            svc_info = client._request("GET", f"/services/{service_id}")
            svc_type = svc_info.get("type", "api_key")
        except Exception:
            svc_type = "api_key"

        if svc_type == "api_key":
            api_key = typer.prompt("API Key", hide_input=True)
            credentials = {"api_key": api_key}
        elif svc_type == "oauth2":
            console.print("[yellow]OAuth services require tokens. Options:[/yellow]")
            console.print("  1. Use --credentials with a JSON file containing tokens")
            console.print("  2. Use 'moldy service oauth' to start OAuth flow")
            raise typer.Exit(1)
        else:
            # Generic credential prompt
            cred_json = typer.prompt("Credentials (JSON)")
            try:
                credentials = json.loads(cred_json)
            except json.JSONDecodeError:
                console.print("[red]Invalid JSON[/red]")
                raise typer.Exit(1)

    # Provision the service
    with console.status(f"Provisioning {service_id}..."):
        try:
            result = client._request(
                "POST",
                f"/agents/{agent_id}/services",
                json={
                    "service_id": service_id,
                    "credentials": credentials,
                },
            )
            console.print(f"[green]✓ Service '{service_id}' provisioned for '{agent_id}'[/green]")
            console.print(f"  Status: {result.get('status')}")

        except Exception as e:
            console.print(f"[red]Error provisioning service: {e}[/red]")
            raise typer.Exit(1)


@app.command("remove")
def revoke_service(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    service_id: str = typer.Argument(..., help="Service ID to remove"),
    force: bool = typer.Option(False, "--force", "-f", help="Skip confirmation"),
) -> None:
    """Remove a service from an agent."""
    if not force:
        confirm = typer.confirm(f"Remove '{service_id}' from agent '{agent_id}'?")
        if not confirm:
            console.print("[yellow]Aborted[/yellow]")
            raise typer.Exit(0)

    client = get_api_client()

    try:
        client._request("DELETE", f"/agents/{agent_id}/services/{service_id}")
        console.print(f"[green]✓ Service '{service_id}' removed from '{agent_id}'[/green]")

    except Exception as e:
        console.print(f"[red]Error removing service: {e}[/red]")
        raise typer.Exit(1)


@app.command("oauth")
def start_oauth(
    service_id: str = typer.Argument(..., help="Service ID (e.g., gmail, google_drive)"),
    agent_id: str = typer.Option(..., "--agent", "-a", help="Agent to provision for"),
) -> None:
    """Start OAuth flow for a service.

    This will open a browser for authentication.
    After completing auth, the service will be provisioned for the agent.
    """
    from moldy.core.config import settings

    client = get_api_client()
    redirect_uri = f"http://localhost:{settings.api_port}/services/oauth/callback"

    try:
        result = client._request(
            "POST",
            "/services/oauth/start",
            json={
                "service_id": service_id,
                "redirect_uri": redirect_uri,
            },
        )

        auth_url = result.get("authorization_url")
        state = result.get("state")

        console.print(f"\n[bold]OAuth Authorization Required[/bold]")
        console.print(f"\nOpen this URL in your browser to authorize:")
        console.print(f"\n[cyan]{auth_url}[/cyan]\n")

        # Try to open browser
        import webbrowser
        if typer.confirm("Open in browser?", default=True):
            webbrowser.open(auth_url)

        console.print("\n[yellow]After authorizing, you'll receive tokens.[/yellow]")
        console.print("Save them to a JSON file and run:")
        console.print(f"  moldy service add {agent_id} {service_id} --credentials tokens.json")

    except Exception as e:
        console.print(f"[red]Error starting OAuth: {e}[/red]")
        raise typer.Exit(1)
