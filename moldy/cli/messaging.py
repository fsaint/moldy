"""Messaging CLI commands."""

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

console = Console()


def get_api_client():
    """Get configured API client."""
    from moldy.cli.api_client import APIClient

    return APIClient()


def send_message(agent_id: str, text: str) -> None:
    """Send a message to an agent and display response."""
    client = get_api_client()

    with console.status(f"Sending message to '{agent_id}'..."):
        try:
            result = client.send_message(agent_id, text)

            console.print(f"\n[dim]Agent: {agent_id}[/dim]")
            console.print(Panel(Markdown(result.get("response", "")), title="Response"))

            # Show tool usage if any
            if result.get("tool_calls"):
                console.print("\n[dim]Tools used:[/dim]")
                for tool in result["tool_calls"]:
                    console.print(f"  - {tool['name']}")

        except Exception as e:
            console.print(f"[red]Error sending message: {e}[/red]")
            raise typer.Exit(1)


def interactive_chat(agent_id: str) -> None:
    """Start an interactive chat session with an agent."""
    client = get_api_client()

    # Verify agent exists and is running
    try:
        agent = client.get_agent(agent_id)
        if agent.get("status") != "active":
            console.print(f"[yellow]Warning: Agent '{agent_id}' is not running (status: {agent.get('status')})[/yellow]")
            if not typer.confirm("Continue anyway?"):
                raise typer.Exit(0)
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(1)

    console.print(f"\n[bold]Interactive chat with {agent_id}[/bold]")
    console.print("[dim]Type 'exit' or 'quit' to end the session[/dim]")
    console.print("[dim]Type '/clear' to clear the screen[/dim]\n")

    while True:
        try:
            user_input = console.input("[bold blue]You>[/bold blue] ").strip()

            if not user_input:
                continue

            if user_input.lower() in ("exit", "quit", "/exit", "/quit"):
                console.print("[dim]Ending chat session.[/dim]")
                break

            if user_input.lower() == "/clear":
                console.clear()
                continue

            with console.status("Thinking..."):
                result = client.send_message(agent_id, user_input)

            response = result.get("response", "")
            console.print(f"\n[bold green]Agent>[/bold green] ", end="")
            console.print(Markdown(response))
            console.print()

            # Show tool usage if any
            if result.get("tool_calls"):
                console.print("[dim]Tools used: " + ", ".join(t["name"] for t in result["tool_calls"]) + "[/dim]\n")

        except KeyboardInterrupt:
            console.print("\n[dim]Interrupted. Type 'exit' to quit.[/dim]")
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
