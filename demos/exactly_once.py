#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

sys.path.insert(0, str(Path(__file__).parent.parent))

from demos.payment_agent import PaymentAgent


console = Console()


def create_status_tag(status: str) -> Text:
    colors = {
        "AGENT": "bold cyan",
        "EXECUTED": "bold blue",
        "RETRY": "bold red",
        "REPLAY": "bold green",
        "TIMEOUT": "bold yellow",
        "CRASH": "bold magenta",
        "SUCCESS": "bold green",
    }
    return Text(f"[{status}]", style=colors.get(status, "white"))


class DemoRunner:
    def __init__(self, mode: str, retries: int, crash_after: int | None):
        self.mode = mode
        self.retries = retries
        self.crash_after = crash_after
        self.agent = PaymentAgent()
        self.logs: list[Text] = []
        self.attempt_count = 0
        self.execution_count = 0

    def log(self, status: str, message: str) -> None:
        tag = create_status_tag(status)
        line = Text()
        line.append(tag)
        line.append(f" {message}")
        self.logs.append(line)

    def build_log_panel(self) -> Panel:
        text = Text()
        for i, line in enumerate(self.logs[-15:]):
            if i > 0:
                text.append("\n")
            text.append(line)
        title = f"{'NAIVE' if self.mode == 'naive' else 'WITH LEDGER'} MODE"
        return Panel(text, title=title, border_style="blue" if self.mode == "naive" else "green")

    def build_counter_panel(self) -> Panel:
        count = self.agent.get_charge_count()
        style = "bold red" if count > 1 else "bold green"
        text = Text(f"CHARGES CREATED: {count}", style=style)
        return Panel(text, title="Side Effects", height=5)

    def build_layout(self) -> Layout:
        layout = Layout()
        layout.split_row(
            Layout(self.build_log_panel(), name="logs", ratio=3),
            Layout(self.build_counter_panel(), name="counter", ratio=1),
        )
        return layout

    async def run_demo(self, live: Live) -> None:
        amount = 1000
        customer = "cust_demo"

        self.log("AGENT", f"Charging customer {customer} ${amount/100:.0f}...")
        live.update(self.build_layout())
        await asyncio.sleep(0.3)

        try:
            if self.mode == "naive":
                await self._run_naive(amount, customer, live)
            else:
                await self._run_with_ledger(amount, customer, live)
        except Exception as e:
            self.log("RETRY", f"Failed after {self.retries} attempts: {e}")
            live.update(self.build_layout())

    async def _run_naive(self, amount: int, customer: str, live: Live) -> None:
        for attempt in range(1, self.retries + 1):
            self.attempt_count = attempt
            try:
                self.log("EXECUTED", f"Attempt {attempt}: create_charge(${amount/100:.0f}, {customer})")
                live.update(self.build_layout())
                await asyncio.sleep(0.2)

                self.agent.api.create_charge(amount, customer, idempotency_key=None)

                self.log("SUCCESS", f"Charge created successfully")
                live.update(self.build_layout())
                return

            except TimeoutError:
                self.log("TIMEOUT", f"Connection lost (charge went through on server!)")
                live.update(self.build_layout())
                await asyncio.sleep(0.2)

                if attempt < self.retries:
                    self.log("RETRY", f"Retrying... ({attempt + 1}/{self.retries})")
                    live.update(self.build_layout())
                    await asyncio.sleep(0.2)

    async def _run_with_ledger(self, amount: int, customer: str, live: Live) -> None:
        from agent_ledger import (
            Effect,
            EffectLedger,
            EffectLedgerOptions,
            MemoryStore,
            ToolCall,
        )

        store = MemoryStore()
        ledger = EffectLedger(EffectLedgerOptions(store=store))
        executed_handler = False

        async def charge_handler(effect: Effect) -> dict:
            nonlocal executed_handler
            if not executed_handler:
                executed_handler = True
                self.execution_count += 1
            result = self.agent.api.create_charge(amount, customer, idempotency_key="demo_order")
            return {"charge_id": result.charge_id, "amount": result.amount}

        for attempt in range(1, self.retries + 1):
            self.attempt_count = attempt
            try:
                if attempt == 1:
                    self.log("EXECUTED", f"Attempt {attempt}: create_charge(${amount/100:.0f}, {customer})")
                else:
                    self.log("REPLAY", f"Attempt {attempt}: Returning cached result...")

                live.update(self.build_layout())
                await asyncio.sleep(0.2)

                if self.crash_after and attempt == self.crash_after:
                    self.log("CRASH", "Simulating agent crash NOW...")
                    live.update(self.build_layout())
                    await asyncio.sleep(0.5)
                    console.print("\n[bold magenta]CRASH! Process terminated.[/]")
                    console.print("[dim]Run again to see recovery...[/]")
                    os._exit(1)

                result = await ledger.run(
                    ToolCall(
                        workflow_id="demo",
                        tool="stripe.charges.create",
                        args={"amount": amount, "customer_id": customer},
                    ),
                    handler=charge_handler,
                )

                self.log("SUCCESS", f"Charge ID: {result.get('charge_id', 'N/A')}")
                live.update(self.build_layout())
                return

            except TimeoutError:
                self.log("TIMEOUT", f"Connection lost")
                live.update(self.build_layout())
                await asyncio.sleep(0.2)

                if attempt < self.retries:
                    self.log("RETRY", f"Retrying... ({attempt + 1}/{self.retries})")
                    live.update(self.build_layout())
                    await asyncio.sleep(0.2)

    async def run(self) -> None:
        console.print(f"\n[bold]{'=' * 60}[/]")
        console.print(f"[bold cyan]EXACTLY-ONCE DEMO[/] - Mode: [bold]{self.mode.upper()}[/]")
        console.print(f"[bold]{'=' * 60}[/]\n")

        self.agent.reset_state()
        await asyncio.sleep(0.3)

        with Live(self.build_layout(), console=console, refresh_per_second=10) as live:
            await self.run_demo(live)
            await asyncio.sleep(1)

        console.print()
        count = self.agent.get_charge_count()
        if count == 1:
            console.print("[bold green]✓ Result: Exactly 1 charge created.[/]")
        else:
            console.print(f"[bold red]✗ Result: {count} charges created! (DUPLICATE SIDE EFFECTS)[/]")
        console.print()


def main():
    parser = argparse.ArgumentParser(description="Exactly-once execution demo")
    parser.add_argument(
        "--mode",
        choices=["naive", "ledger"],
        default="ledger",
        help="Run mode: naive (no protection) or ledger (with agent-ledger)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=5,
        help="Number of retry attempts (default: 5)",
    )
    parser.add_argument(
        "--crash-after",
        type=int,
        default=None,
        help="Simulate crash after N attempts (ledger mode only)",
    )

    args = parser.parse_args()

    if args.crash_after and args.mode == "naive":
        console.print("[yellow]Warning: --crash-after only works with --mode ledger[/]")

    runner = DemoRunner(
        mode=args.mode,
        retries=args.retries,
        crash_after=args.crash_after,
    )

    asyncio.run(runner.run())


if __name__ == "__main__":
    main()
