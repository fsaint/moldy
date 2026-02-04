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


@app.command("scopes")
def list_scopes(
    service_id: str = typer.Argument(..., help="Service ID (e.g., gmail, slack, github)"),
) -> None:
    """List available OAuth scopes for a service.

    Shows all permission scopes that can be requested when authenticating.

    Examples:
        moldy service scopes gmail
        moldy service scopes github
    """
    client = get_api_client()

    try:
        result = client._request("GET", f"/services/{service_id}/scopes")

        console.print(f"\n[bold]Available scopes for {service_id}[/bold]\n")

        table = Table()
        table.add_column("Scope", style="cyan")
        table.add_column("Description")
        table.add_column("Default", justify="center")

        default_scopes = result.get("default_scopes", [])
        for scope in result.get("available_scopes", []):
            is_default = "✓" if scope["name"] in default_scopes else ""
            table.add_row(scope["name"], scope["description"], is_default)

        console.print(table)
        console.print(f"\n[dim]Default scopes: {', '.join(default_scopes)}[/dim]")
        console.print("[dim]Use --scopes to specify custom scopes: moldy service auth gmail my-agent --scopes read,send[/dim]")

    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(1)


@app.command("auth")
def auth_service(
    service_id: str = typer.Argument(..., help="Service ID (e.g., gmail, slack, github)"),
    agent_id: str = typer.Argument(..., help="Agent to provision for"),
    port: int = typer.Option(8765, "--port", "-p", help="Local callback server port"),
    scopes: Optional[str] = typer.Option(
        None,
        "--scopes", "-s",
        help="Comma-separated list of scopes (e.g., 'read,send'). Use 'moldy service scopes <service>' to see available options.",
    ),
) -> None:
    """Authenticate a service for an agent using browser-based OAuth.

    This command performs the complete OAuth flow:
    1. Starts a local callback server
    2. Opens the browser for user authentication
    3. Receives the OAuth callback with authorization code
    4. Exchanges the code for tokens
    5. Stores the tokens securely for the agent

    The credentials are stored encrypted in the Moldy database and will be
    mounted as read-only files when the agent container starts.

    Examples:
        moldy service auth gmail my-agent
        moldy service auth gmail my-agent --scopes read        # Read-only access
        moldy service auth gmail my-agent --scopes read,send   # Read and send
        moldy service auth github code-reviewer --scopes repo_read  # Public repos only
    """
    import http.server
    import secrets
    import socketserver
    import threading
    import urllib.parse
    import webbrowser

    from moldy.core.config import settings

    client = get_api_client()

    # Parse scopes if provided
    scope_list: list[str] | None = None
    if scopes:
        scope_list = [s.strip() for s in scopes.split(",") if s.strip()]

    # Check if service exists and supports OAuth
    try:
        svc_info = client._request("GET", f"/services/{service_id}")
        if svc_info.get("type") != "oauth2":
            console.print(f"[red]Service '{service_id}' does not use OAuth.[/red]")
            console.print("Use 'moldy service add' with --api-key or --token instead.")
            raise typer.Exit(1)

        # Show available scopes if none specified
        available = svc_info.get("available_scopes", [])
        default = svc_info.get("default_scopes", [])

        if scope_list:
            # Validate requested scopes
            invalid = [s for s in scope_list if s not in available and not s.startswith("http")]
            if invalid:
                console.print(f"[yellow]Warning: Unknown scopes: {', '.join(invalid)}[/yellow]")
                console.print(f"[dim]Available: {', '.join(available)}[/dim]")
        else:
            scope_list = default

        console.print(f"[dim]Requesting scopes: {', '.join(scope_list or default)}[/dim]")

    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(1)

    # Generate state token for CSRF protection
    state = secrets.token_urlsafe(32)
    redirect_uri = f"http://localhost:{port}/callback"

    # Variables to capture callback data
    callback_data = {"code": None, "error": None, "received": threading.Event()}

    class OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
        """Handle OAuth callback from browser."""

        def log_message(self, format, *args):
            # Suppress default logging
            pass

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)

            if parsed.path == "/callback":
                query = urllib.parse.parse_qs(parsed.query)

                # Check for errors
                if "error" in query:
                    callback_data["error"] = query["error"][0]
                    self._send_response("Authentication failed. You can close this window.")
                    callback_data["received"].set()
                    return

                # Verify state
                if query.get("state", [None])[0] != state:
                    callback_data["error"] = "Invalid state parameter"
                    self._send_response("Security error: Invalid state. You can close this window.")
                    callback_data["received"].set()
                    return

                # Get authorization code
                if "code" in query:
                    callback_data["code"] = query["code"][0]
                    self._send_response(
                        "Authentication successful! You can close this window and return to the terminal."
                    )
                else:
                    callback_data["error"] = "No authorization code received"
                    self._send_response("No authorization code received. You can close this window.")

                callback_data["received"].set()
            else:
                self.send_error(404, "Not Found")

        def _send_response(self, message: str):
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            html = f"""
            <!DOCTYPE html>
            <html>
            <head><title>Moldy OAuth</title></head>
            <body style="font-family: system-ui; text-align: center; padding: 50px;">
                <h1>Moldy Service Authentication</h1>
                <p>{message}</p>
            </body>
            </html>
            """
            self.wfile.write(html.encode())

    # Start callback server in background thread
    console.print(f"\n[bold]Authenticating {service_id} for agent '{agent_id}'[/bold]\n")

    try:
        server = socketserver.TCPServer(("localhost", port), OAuthCallbackHandler)
        server.timeout = 300  # 5 minute timeout
    except OSError as e:
        console.print(f"[red]Error: Could not start callback server on port {port}: {e}[/red]")
        console.print("Try using a different port with --port")
        raise typer.Exit(1)

    server_thread = threading.Thread(target=server.handle_request, daemon=True)
    server_thread.start()

    # Get OAuth authorization URL
    try:
        oauth_request = {
            "service_id": service_id,
            "redirect_uri": redirect_uri,
            "state": state,
        }
        if scope_list:
            oauth_request["scopes"] = scope_list

        result = client._request(
            "POST",
            "/services/oauth/start",
            json=oauth_request,
        )
        auth_url = result.get("authorization_url")
    except Exception as e:
        server.shutdown()
        console.print(f"[red]Error getting authorization URL: {e}[/red]")
        raise typer.Exit(1)

    # Open browser
    console.print("Opening browser for authentication...")
    console.print(f"[dim]If browser doesn't open, visit: {auth_url}[/dim]\n")

    webbrowser.open(auth_url)

    # Wait for callback
    with console.status("[bold blue]Waiting for authentication...[/bold blue]"):
        callback_data["received"].wait(timeout=300)

    server.server_close()

    if callback_data["error"]:
        console.print(f"\n[red]Authentication failed: {callback_data['error']}[/red]")
        raise typer.Exit(1)

    if not callback_data["code"]:
        console.print("\n[red]Authentication timed out.[/red]")
        raise typer.Exit(1)

    # Exchange code for tokens
    console.print("\n[bold]Exchanging authorization code for tokens...[/bold]")

    try:
        result = client._request(
            "POST",
            "/services/oauth/exchange",
            json={
                "service_id": service_id,
                "code": callback_data["code"],
                "redirect_uri": redirect_uri,
            },
        )

        # Store tokens for the agent
        credentials = {
            "access_token": result.get("access_token"),
            "refresh_token": result.get("refresh_token"),
            "token_type": result.get("token_type", "Bearer"),
            "expires_in": result.get("expires_in"),
        }

        # Store granted scopes so we know what permissions the token has
        if scope_list:
            credentials["scopes"] = scope_list
        if result.get("scope"):
            # Some providers return the granted scopes
            credentials["granted_scope"] = result.get("scope")

        # Remove None values
        credentials = {k: v for k, v in credentials.items() if v is not None}

        # Provision the service
        provision_result = client._request(
            "POST",
            f"/agents/{agent_id}/services",
            json={
                "service_id": service_id,
                "credentials": credentials,
            },
        )

        console.print(f"\n[green]✓ Successfully authenticated {service_id} for '{agent_id}'[/green]")
        console.print(f"  Status: {provision_result.get('status')}")
        if scope_list:
            console.print(f"  Scopes: {', '.join(scope_list)}")
        console.print("\n[dim]Credentials are stored securely and will be mounted when the agent starts.[/dim]")

    except Exception as e:
        console.print(f"\n[red]Error: {e}[/red]")
        raise typer.Exit(1)


@app.command("refresh")
def refresh_tokens(
    agent_id: str = typer.Argument(..., help="Agent ID or name"),
    service_id: Optional[str] = typer.Option(None, "--service", "-s", help="Specific service to refresh"),
) -> None:
    """Refresh OAuth tokens for an agent's services.

    This refreshes expired or soon-to-expire OAuth tokens using stored refresh tokens.
    If no service is specified, all OAuth services for the agent are refreshed.

    Examples:
        moldy service refresh my-agent
        moldy service refresh my-agent --service gmail
    """
    client = get_api_client()

    try:
        if service_id:
            # Refresh specific service
            result = client._request(
                "POST",
                f"/agents/{agent_id}/services/{service_id}/refresh",
            )
            if result.get("refreshed"):
                console.print(f"[green]✓ Refreshed tokens for {service_id}[/green]")
            else:
                console.print(f"[yellow]No refresh needed for {service_id}[/yellow]")
        else:
            # Refresh all services
            result = client._request(
                "POST",
                f"/agents/{agent_id}/services/refresh",
            )
            refreshed = result.get("refreshed", [])
            failed = result.get("failed", [])

            if refreshed:
                console.print(f"[green]✓ Refreshed: {', '.join(refreshed)}[/green]")
            if failed:
                console.print(f"[red]✗ Failed: {', '.join(failed)}[/red]")
            if not refreshed and not failed:
                console.print("[yellow]No services needed refresh[/yellow]")

    except Exception as e:
        console.print(f"[red]Error refreshing tokens: {e}[/red]")
        raise typer.Exit(1)
