"""Start command implementation."""

import subprocess
import sys
import time
from pathlib import Path

import typer
from rich.console import Console

console = Console()


def start_system(detach: bool = False) -> None:
    """Start the Moldy system."""
    # Check for docker-compose file
    compose_file = Path.cwd() / "docker-compose.yml"
    if not compose_file.exists():
        console.print("[red]docker-compose.yml not found in current directory.[/red]")
        console.print("Run 'moldy init' first or change to the moldy project directory.")
        raise typer.Exit(1)

    console.print("[bold]Starting Moldy system...[/bold]\n")

    # Build images first
    with console.status("Building Docker images..."):
        result = subprocess.run(
            ["docker", "compose", "build"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            console.print(f"[red]Failed to build images:[/red]\n{result.stderr}")
            raise typer.Exit(1)

    console.print("[green]✓[/green] Docker images built")

    # Start services
    cmd = ["docker", "compose", "up"]
    if detach:
        cmd.append("-d")

    with console.status("Starting services..."):
        if detach:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                console.print(f"[red]Failed to start services:[/red]\n{result.stderr}")
                raise typer.Exit(1)
        else:
            # Run in foreground - print URL before starting
            console.print("[green]✓[/green] Starting services (press Ctrl+C to stop)")
            console.print("\n[bold]Web UI:[/bold] [link=http://localhost:8080/ui/chat]http://localhost:8080/ui/chat[/link]\n")
            try:
                process = subprocess.Popen(cmd, stdout=sys.stdout, stderr=sys.stderr)
                process.wait()
            except KeyboardInterrupt:
                console.print("\n[yellow]Stopping services...[/yellow]")
                subprocess.run(["docker", "compose", "stop"], capture_output=True)
            return

    console.print("[green]✓[/green] Services started")

    # Wait for health checks
    console.print("\nWaiting for services to be ready...")
    time.sleep(3)

    # Check health
    try:
        import httpx

        response = httpx.get("http://localhost:8080/health", timeout=10)
        if response.status_code == 200:
            console.print("[green]✓[/green] API is healthy")
        else:
            console.print("[yellow]![/yellow] API returned non-200 status")
    except Exception:
        console.print("[yellow]![/yellow] API not yet responding (may still be starting)")

    console.print("\n[bold green]Moldy system started![/bold green]")
    console.print("\n[bold]Web UI:[/bold] [link=http://localhost:8080/ui/chat]http://localhost:8080/ui/chat[/link]")
    console.print("[dim]API Docs: http://localhost:8080/docs[/dim]")
    console.print("\nUse 'moldy status' to check component status")
    console.print("Use 'moldy stop' to stop the system")
