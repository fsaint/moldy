"""Logs command implementation."""

import typer
from rich.console import Console

console = Console()


def show_logs(
    component: str | None = None,
    follow: bool = False,
    tail: int = 100,
) -> None:
    """Show logs for a component."""
    import subprocess
    import sys

    if component is None:
        # Show available components
        console.print("[bold]Available components:[/bold]")
        console.print("  - orchestrator")
        console.print("  - security")
        console.print("  - redis")
        console.print("  - <agent-name>")
        return

    # Map component names to container names
    container_map = {
        "orchestrator": "moldy-orchestrator",
        "security": "moldy-security-agent",
        "redis": "moldy-redis",
    }

    container_name = container_map.get(component)

    if container_name is None:
        # Assume it's an agent name
        container_name = f"moldy-agent-{component}"

    # Build docker logs command
    cmd = ["docker", "logs"]
    if follow:
        cmd.append("-f")
    cmd.extend(["--tail", str(tail), container_name])

    try:
        if follow:
            # For follow mode, stream output
            process = subprocess.Popen(
                cmd,
                stdout=sys.stdout,
                stderr=sys.stderr,
            )
            try:
                process.wait()
            except KeyboardInterrupt:
                process.terminate()
        else:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                console.print(f"[red]Error: {result.stderr}[/red]")
                raise typer.Exit(1)
            console.print(result.stdout)
            if result.stderr:
                console.print(result.stderr, style="dim")
    except FileNotFoundError:
        console.print("[red]Docker not found. Make sure Docker is installed and in your PATH.[/red]")
        raise typer.Exit(1)
