"""Stop command implementation."""

import subprocess
from pathlib import Path

import typer
from rich.console import Console

console = Console()


def stop_system() -> None:
    """Stop the Moldy system gracefully."""
    compose_file = Path.cwd() / "docker-compose.yml"
    if not compose_file.exists():
        console.print("[red]docker-compose.yml not found in current directory.[/red]")
        raise typer.Exit(1)

    console.print("[bold]Stopping Moldy system...[/bold]\n")

    with console.status("Stopping services..."):
        result = subprocess.run(
            ["docker", "compose", "stop"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            console.print(f"[red]Failed to stop services:[/red]\n{result.stderr}")
            raise typer.Exit(1)

    console.print("[green]✓[/green] Services stopped")

    # Optionally remove containers
    remove = typer.confirm("Remove containers?", default=False)
    if remove:
        with console.status("Removing containers..."):
            result = subprocess.run(
                ["docker", "compose", "down"],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                console.print(f"[red]Failed to remove containers:[/red]\n{result.stderr}")
                raise typer.Exit(1)
        console.print("[green]✓[/green] Containers removed")

    console.print("\n[bold green]Moldy system stopped.[/bold green]")
