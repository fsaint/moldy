"""Doctor command - diagnostic checks."""

import shutil
import subprocess
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

console = Console()


def run_diagnostics() -> None:
    """Run diagnostic checks on the system."""
    console.print("\n[bold]Moldy System Diagnostics[/bold]\n")

    checks: list[tuple[str, bool, str]] = []

    # Check Python version
    import sys

    py_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 11)
    checks.append(("Python 3.11+", py_ok, py_version))

    # Check Docker
    docker_path = shutil.which("docker")
    if docker_path:
        result = subprocess.run(["docker", "--version"], capture_output=True, text=True)
        docker_version = result.stdout.strip() if result.returncode == 0 else "Unknown"
        docker_ok = result.returncode == 0
    else:
        docker_version = "Not found"
        docker_ok = False
    checks.append(("Docker", docker_ok, docker_version))

    # Check Docker daemon
    if docker_ok:
        result = subprocess.run(["docker", "info"], capture_output=True, text=True)
        daemon_ok = result.returncode == 0
        daemon_msg = "Running" if daemon_ok else "Not running"
    else:
        daemon_ok = False
        daemon_msg = "Docker not available"
    checks.append(("Docker daemon", daemon_ok, daemon_msg))

    # Check docker-compose
    compose_path = shutil.which("docker-compose") or shutil.which("docker")
    if compose_path:
        # Try docker compose (v2) first
        result = subprocess.run(
            ["docker", "compose", "version"], capture_output=True, text=True
        )
        if result.returncode == 0:
            compose_version = result.stdout.strip()
            compose_ok = True
        else:
            # Try docker-compose (v1)
            result = subprocess.run(
                ["docker-compose", "--version"], capture_output=True, text=True
            )
            compose_version = result.stdout.strip() if result.returncode == 0 else "Not found"
            compose_ok = result.returncode == 0
    else:
        compose_version = "Not found"
        compose_ok = False
    checks.append(("Docker Compose", compose_ok, compose_version))

    # Check configuration file
    env_file = Path.cwd() / ".env"
    env_ok = env_file.exists()
    env_msg = "Found" if env_ok else "Not found (run 'moldy init')"
    checks.append(("Configuration (.env)", env_ok, env_msg))

    # Check data directory
    data_dir = Path.cwd() / "data"
    data_ok = data_dir.exists()
    data_msg = "Found" if data_ok else "Not found (run 'moldy init')"
    checks.append(("Data directory", data_ok, data_msg))

    # Check Redis connectivity (if running)
    try:
        import redis
        from moldy.core.config import settings

        r = redis.from_url(settings.redis_url, socket_connect_timeout=2)
        r.ping()
        redis_ok = True
        redis_msg = "Connected"
    except Exception as e:
        redis_ok = False
        redis_msg = f"Not available ({type(e).__name__})"
    checks.append(("Redis", redis_ok, redis_msg))

    # Check API connectivity (if running)
    try:
        import httpx
        from moldy.core.config import settings

        response = httpx.get(
            f"http://{settings.api_host}:{settings.api_port}/health",
            timeout=2,
        )
        api_ok = response.status_code == 200
        api_msg = "Healthy" if api_ok else f"Status {response.status_code}"
    except Exception:
        api_ok = False
        api_msg = "Not running"
    checks.append(("API Server", api_ok, api_msg))

    # Check LLM API keys
    from moldy.core.config import settings

    anthropic_ok = bool(settings.anthropic_api_key)
    openai_ok = bool(settings.openai_api_key)
    llm_ok = anthropic_ok or openai_ok
    llm_msg = []
    if anthropic_ok:
        llm_msg.append("Anthropic")
    if openai_ok:
        llm_msg.append("OpenAI")
    if not llm_msg:
        llm_msg.append("None configured")
    checks.append(("LLM API Keys", llm_ok, ", ".join(llm_msg)))

    # Display results
    table = Table()
    table.add_column("Check", style="cyan")
    table.add_column("Status")
    table.add_column("Details")

    all_required_ok = True
    required_checks = {"Python 3.11+", "Docker", "Docker daemon", "Docker Compose"}

    for name, ok, details in checks:
        status = "[green]✓[/green]" if ok else "[red]✗[/red]"
        if not ok and name in required_checks:
            all_required_ok = False
        table.add_row(name, status, details)

    console.print(table)

    # Summary
    console.print()
    if all_required_ok:
        console.print("[green]All required checks passed![/green]")
        if not env_ok:
            console.print("[yellow]Tip: Run 'moldy init' to create configuration files.[/yellow]")
    else:
        console.print("[red]Some required checks failed.[/red]")
        console.print("Please install missing dependencies and try again.")
        raise typer.Exit(1)
