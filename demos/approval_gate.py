#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

sys.path.insert(0, str(Path(__file__).parent.parent))


console = Console()


class ApprovalDemo:
    def __init__(self):
        self.pending_actions: list[dict] = []

    def display_approval_request(self, action: dict) -> None:
        console.print()
        console.print(Panel(
            Text.assemble(
                ("APPROVAL REQUIRED\n\n", "bold yellow"),
                ("Action: ", "bold"),
                (f"{action['name']}\n", "cyan"),
                ("Details:\n", "bold"),
                (f"  Amount: ${action['amount']/100:.2f}\n", ""),
                (f"  Recipient: {action['recipient']}\n", ""),
                (f"  Reason: {action['reason']}\n", ""),
            ),
            title="[bold yellow]AGENT PAUSED[/]",
            border_style="yellow",
        ))

    def display_result(self, approved: bool, action: dict, modified: dict | None = None) -> None:
        if approved:
            final = modified or action
            console.print(Panel(
                Text.assemble(
                    ("APPROVED\n\n", "bold green"),
                    ("Executing: ", "bold"),
                    (f"{final['name']}\n", "cyan"),
                    (f"Amount: ${final['amount']/100:.2f}\n", ""),
                ),
                title="[bold green]ACTION EXECUTED[/]",
                border_style="green",
            ))
        else:
            console.print(Panel(
                Text("DENIED - Action was blocked", style="bold red"),
                title="[bold red]ACTION BLOCKED[/]",
                border_style="red",
            ))

    async def run_demo(self) -> None:
        console.print("\n[bold]" + "=" * 60 + "[/]")
        console.print("[bold cyan]APPROVAL GATE DEMO[/]")
        console.print("[bold]" + "=" * 60 + "[/]\n")

        console.print("[dim]Agent is processing a request...[/]")
        await asyncio.sleep(0.5)

        console.print("[blue][AGENT][/] User asked: 'Refund the last 5 orders'")
        await asyncio.sleep(0.3)

        console.print("[blue][AGENT][/] Calculating refund amount...")
        await asyncio.sleep(0.5)

        action = {
            "name": "refund_orders",
            "amount": 50000,
            "recipient": "5 customers",
            "reason": "User requested bulk refund",
        }

        self.display_approval_request(action)

        while True:
            choice = Prompt.ask(
                "[bold]Your decision[/]",
                choices=["y", "n", "e"],
                default="y",
            )

            if choice.lower() == "y":
                self.display_result(approved=True, action=action)
                break
            elif choice.lower() == "n":
                self.display_result(approved=False, action=action)
                break
            elif choice.lower() == "e":
                console.print("\n[bold]Edit the action:[/]")
                new_amount = Prompt.ask(
                    "New amount (cents)",
                    default=str(action["amount"]),
                )
                try:
                    modified = action.copy()
                    modified["amount"] = int(new_amount)
                    console.print(f"\n[dim]Modified amount: ${modified['amount']/100:.2f}[/]")

                    confirm = Prompt.ask(
                        "Approve modified action?",
                        choices=["y", "n"],
                        default="y",
                    )
                    if confirm.lower() == "y":
                        self.display_result(approved=True, action=action, modified=modified)
                        break
                except ValueError:
                    console.print("[red]Invalid amount. Try again.[/]")

        console.print()
        console.print("[bold]Demo complete.[/]")
        console.print("[dim]This shows how agent-ledger pauses dangerous actions for human review.[/]")
        console.print()


def main():
    parser = argparse.ArgumentParser(description="Approval gate demo")
    parser.parse_args()

    demo = ApprovalDemo()
    asyncio.run(demo.run_demo())


if __name__ == "__main__":
    main()
