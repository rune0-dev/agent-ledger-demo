#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

from langchain_core.language_models.fake import FakeListLLM
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_ledger import Effect, EffectLedger, EffectLedgerOptions, MemoryStore, ToolCall
from demos.fake_api import FlakyPaymentAPI, DB_PATH

console = Console()
api = FlakyPaymentAPI(db_path=DB_PATH, fail_rate=0.8)
ledger_store = MemoryStore()
ledger = EffectLedger(EffectLedgerOptions(store=ledger_store))

logs: list[tuple[str, str]] = []


def log_event(tag: str, message: str) -> None:
    logs.append((tag, message))


@tool
def charge_customer_naive(amount: int, customer_id: str) -> str:
    """Charge a customer (without ledger protection)."""
    log_event("TOOL", f"charge_customer({amount}, {customer_id})")
    max_retries = 5
    
    for attempt in range(1, max_retries + 1):
        try:
            result = api.create_charge(amount, customer_id, idempotency_key=None)
            log_event("SUCCESS", f"Charge created: {result.charge_id}")
            return f"Charged ${amount/100:.2f}. ID: {result.charge_id}"
        except TimeoutError:
            log_event("TIMEOUT", f"Attempt {attempt} failed (charge created server-side!)")
            if attempt < max_retries:
                log_event("RETRY", f"Retrying... ({attempt + 1}/{max_retries})")
                time.sleep(0.1)
            else:
                raise
    
    return "Failed after retries"


@tool
async def charge_customer_safe(amount: int, customer_id: str) -> str:
    """Charge a customer with agent-ledger idempotency protection."""
    log_event("TOOL", f"charge_customer_safe({amount}, {customer_id})")
    max_retries = 5
    
    async def handler(effect: Effect) -> dict:
        log_event("EXECUTE", "Running handler (creates actual charge)")
        result = api.create_charge(amount, customer_id, idempotency_key=effect.idem_key)
        return {"charge_id": result.charge_id, "amount": result.amount}
    
    for attempt in range(1, max_retries + 1):
        try:
            result = await ledger.run(
                ToolCall(
                    workflow_id="demo",
                    tool="charge",
                    args={"amount": amount, "customer_id": customer_id},
                ),
                handler=handler,
            )
            log_event("SUCCESS", f"Charge ID: {result['charge_id']}")
            return f"Charged ${result['amount']/100:.2f}. ID: {result['charge_id']}"
        except TimeoutError:
            log_event("TIMEOUT", f"Attempt {attempt} failed")
            if attempt < max_retries:
                log_event("REPLAY", "Ledger will replay cached result on retry")
                time.sleep(0.1)
            else:
                raise
    
    return "Failed after retries"


def create_agent(mode: str):
    if mode == "naive":
        tools = [charge_customer_naive]
    else:
        tools = [charge_customer_safe]
    
    mock_responses = [
        "I'll charge the customer $10 now.",
    ]
    
    use_real = os.environ.get("OPENAI_API_KEY") and os.environ.get("USE_REAL_LLM") == "1"
    
    if use_real:
        from langchain_openai import ChatOpenAI
        model = ChatOpenAI(model="gpt-4", temperature=0)
    else:
        model = FakeListLLM(responses=mock_responses)
    
    return create_react_agent(model, tools)


def render_logs() -> Panel:
    text = Text()
    for i, (tag, msg) in enumerate(logs[-20:]):
        if i > 0:
            text.append("\n")
        
        style_map = {
            "AGENT": "bold cyan",
            "TOOL": "bold blue",
            "EXECUTE": "bold blue",
            "SUCCESS": "bold green",
            "TIMEOUT": "bold yellow",
            "RETRY": "bold red",
            "REPLAY": "bold green",
        }
        
        text.append(f"[{tag}]", style=style_map.get(tag, "white"))
        text.append(f" {msg}")
    
    return Panel(text, title="Agent Activity", border_style="cyan")


def render_counter() -> Panel:
    count = api.get_charge_count()
    style = "bold red" if count > 1 else "bold green"
    text = Text(f"CHARGES: {count}", style=style)
    return Panel(text, title="Side Effects")


async def run_demo(mode: str):
    global logs
    logs = []
    
    console.print(f"\n[bold]{'=' * 60}[/]")
    console.print(f"[bold cyan]AGENT DEMO[/] - Mode: [bold]{mode.upper()}[/]")
    console.print(f"[bold]{'=' * 60}[/]\n")
    
    api.reset()
    agent = create_agent(mode)
    
    layout = Layout()
    layout.split_row(
        Layout(render_logs(), ratio=3),
        Layout(render_counter(), ratio=1),
    )
    
    with Live(layout, console=console, refresh_per_second=4) as live:
        log_event("AGENT", "User request: Charge customer cust_demo $10")
        live.update(layout)
        await asyncio.sleep(0.5)
        
        for event in agent.stream(
            {"messages": [("user", "Charge customer cust_demo $10.00")]},
            stream_mode="values",
        ):
            layout["left"].update(render_logs())
            layout["right"].update(render_counter())
            live.update(layout)
            await asyncio.sleep(0.2)
        
        await asyncio.sleep(1)
        layout["left"].update(render_logs())
        layout["right"].update(render_counter())
        live.update(layout)
    
    console.print()
    count = api.get_charge_count()
    if count == 1:
        console.print("[bold green]✓ Exactly 1 charge created[/]")
    else:
        console.print(f"[bold red]✗ {count} charges created (DUPLICATES!)[/]")
    console.print()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["naive", "ledger"], default="ledger")
    args = parser.parse_args()
    
    asyncio.run(run_demo(args.mode))


if __name__ == "__main__":
    main()
