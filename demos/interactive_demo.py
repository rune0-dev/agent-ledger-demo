#!/usr/bin/env python3
"""
Interactive demo: User controls when to trigger retries and see the ledger in action.
"""

import asyncio
import sys
from pathlib import Path

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_ledger import Effect, EffectLedger, EffectLedgerOptions, MemoryStore, ToolCall
from demos.fake_api import FlakyPaymentAPI, DB_PATH

console = Console()


class InteractiveDemo:
    def __init__(self, mode: str):
        self.mode = mode
        self.api = FlakyPaymentAPI(db_path=DB_PATH, fail_rate=0.8)
        self.ledger = EffectLedger(EffectLedgerOptions(store=MemoryStore()))
        self.logs: list[tuple[str, str]] = []
        self.attempts = 0
        
    def log(self, tag: str, msg: str):
        self.logs.append((tag, msg))
    
    def build_layout(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(self._render_logs(), name="logs", ratio=2),
            Layout(self._render_stats(), name="stats", ratio=1),
        )
        return layout
    
    def _render_logs(self) -> Panel:
        text = Text()
        for i, (tag, msg) in enumerate(self.logs[-15:]):
            if i > 0:
                text.append("\n")
            colors = {
                "AGENT": "cyan",
                "EXECUTE": "blue",
                "REPLAY": "green",
                "TIMEOUT": "yellow",
                "SUCCESS": "green",
            }
            text.append(f"[{tag}] ", style=f"bold {colors.get(tag, 'white')}")
            text.append(msg)
        
        title = "NAIVE MODE" if self.mode == "naive" else "WITH LEDGER"
        return Panel(text, title=title, border_style="blue" if self.mode == "naive" else "green")
    
    def _render_stats(self) -> Panel:
        table = Table.grid(padding=(0, 2))
        table.add_column(style="bold")
        table.add_column()
        
        charges = self.api.get_charge_count()
        charge_style = "bold red" if charges > 1 else "bold green"
        
        table.add_row("Attempts:", str(self.attempts))
        table.add_row("Charges Created:", Text(str(charges), style=charge_style))
        
        return Panel(table, title="Stats")
    
    async def charge_customer(self, amount: int, customer: str):
        self.attempts += 1
        
        if self.mode == "naive":
            self.log("EXECUTE", f"Creating charge for {customer} ${amount/100:.0f}")
            result = self.api.create_charge(amount, customer, idempotency_key=None)
            return result
        else:
            async def handler(effect: Effect):
                self.log("EXECUTE", f"Handler running (creates real charge)")
                result = self.api.create_charge(amount, customer, idempotency_key=effect.idem_key)
                return {"charge_id": result.charge_id, "amount": result.amount}
            
            result = await self.ledger.run(
                ToolCall(
                    workflow_id="demo",
                    tool="charge",
                    args={"amount": amount, "customer_id": customer},
                ),
                handler=handler,
            )
            
            if self.attempts > 1:
                self.log("REPLAY", "Ledger returned cached result (no new charge)")
            
            return result
    
    async def run_interactive(self):
        console.print("\n[bold cyan]═" * 30 + "[/]")
        console.print(f"[bold]INTERACTIVE DEMO - {self.mode.upper()} MODE[/]")
        console.print("[bold cyan]═" * 30 + "[/]\n")
        
        console.print("[dim]Scenario: Agent needs to charge customer $10[/]")
        console.print("[dim]The payment API is flaky and times out after creating the charge![/]\n")
        
        self.api.reset()
        self.log("AGENT", "Task: Charge customer cust_demo $10")
        
        layout = self.build_layout()
        
        with Live(layout, console=console, refresh_per_second=4, screen=False) as live:
            while True:
                live.update(self.build_layout())
                await asyncio.sleep(0.1)
                
                console.print()
                action = Prompt.ask(
                    "[bold]What to do?[/]",
                    choices=["retry", "status", "quit"],
                    default="retry",
                )
                
                if action == "quit":
                    break
                elif action == "status":
                    continue
                elif action == "retry":
                    try:
                        self.log("AGENT", f"Attempt #{self.attempts + 1}: Calling charge_customer...")
                        live.update(self.build_layout())
                        await asyncio.sleep(0.3)
                        
                        await self.charge_customer(1000, "cust_demo")
                        self.log("SUCCESS", "Charge successful!")
                        live.update(self.build_layout())
                        
                    except (TimeoutError, Exception) as e:
                        self.log("TIMEOUT", f"Request timed out (but charge was created!)")
                        live.update(self.build_layout())
                        console.print("\n[yellow]⚠ The API timed out, but the charge was created server-side![/]")
                        console.print("[dim]This is the classic 'retry storm' scenario...[/]\n")
        
        console.print()
        charges = self.api.get_charge_count()
        if charges == 1:
            console.print("[bold green]✓ Result: Exactly 1 charge created![/]")
        else:
            console.print(f"[bold red]✗ Result: {charges} charges created (customer charged {charges}x!)[/]")
        console.print()


async def main():
    console.print("\n[bold]Which mode do you want to try?[/]")
    console.print("  [blue]naive[/]  - No protection (creates duplicate charges)")
    console.print("  [green]ledger[/] - With agent-ledger (deduplicates)\n")
    
    mode = Prompt.ask("Mode", choices=["naive", "ledger"], default="ledger")
    
    demo = InteractiveDemo(mode)
    await demo.run_interactive()


if __name__ == "__main__":
    asyncio.run(main())
