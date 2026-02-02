"""Authentication CLI commands."""

from pathlib import Path

import typer
from rich.console import Console

app = typer.Typer(help="Authentication commands")
console = Console()

# Token storage location
TOKEN_FILE = Path.home() / ".moldy" / "token"


def save_token(token: str) -> None:
    """Save token to file."""
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(token)
    TOKEN_FILE.chmod(0o600)


def load_token() -> str | None:
    """Load token from file."""
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    return None


def clear_token() -> None:
    """Clear stored token."""
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()


@app.command("login")
def login(
    username: str = typer.Option(None, "--username", "-u", help="Username"),
    password: str = typer.Option(None, "--password", "-p", help="Password"),
    api_url: str = typer.Option(
        "http://localhost:8080", "--api-url", help="API URL"
    ),
) -> None:
    """Authenticate and store token."""
    if not username:
        username = typer.prompt("Username")
    if not password:
        password = typer.prompt("Password", hide_input=True)

    with console.status("Authenticating..."):
        try:
            import httpx

            response = httpx.post(
                f"{api_url}/auth/token",
                data={"username": username, "password": password},
            )
            response.raise_for_status()
            data = response.json()

            save_token(data["access_token"])
            console.print("[green]Successfully authenticated![/green]")
            console.print(f"Token expires in: {data.get('expires_in', 'unknown')} seconds")

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                console.print("[red]Invalid username or password.[/red]")
            else:
                console.print(f"[red]Authentication failed: {e}[/red]")
            raise typer.Exit(1)
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            raise typer.Exit(1)


@app.command("logout")
def logout() -> None:
    """Clear stored authentication token."""
    clear_token()
    console.print("[green]Logged out successfully.[/green]")


@app.command("status")
def auth_status() -> None:
    """Check authentication status."""
    token = load_token()

    if not token:
        console.print("[yellow]Not authenticated. Run 'moldy auth login' to authenticate.[/yellow]")
        return

    # Decode token to check expiration
    try:
        from moldy.core.security import decode_token
        from datetime import datetime, timezone

        token_data = decode_token(token)
        now = datetime.now(timezone.utc)

        if token_data.exp < now:
            console.print("[red]Token has expired. Run 'moldy auth login' to re-authenticate.[/red]")
        else:
            remaining = token_data.exp - now
            console.print(f"[green]Authenticated as: {token_data.sub}[/green]")
            console.print(f"Token expires in: {remaining}")
    except Exception as e:
        console.print(f"[red]Invalid token: {e}[/red]")
        console.print("Run 'moldy auth login' to re-authenticate.")


@app.command("token")
def show_token() -> None:
    """Display current token (for debugging)."""
    token = load_token()
    if token:
        # Show truncated token for security
        console.print(f"Token: {token[:20]}...{token[-10:]}")
    else:
        console.print("[yellow]No token stored.[/yellow]")
