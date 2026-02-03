#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import time
import warnings
from dataclasses import dataclass, field

warnings.filterwarnings("ignore", category=DeprecationWarning)

from rich.console import Console, Group
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.live import Live
from rich.columns import Columns
from rich.layout import Layout

from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langchain_core.tools import tool

from agent_ledger import (
    Effect,
    EffectLedger,
    EffectLedgerOptions,
    MemoryStore,
    ToolCall,
)


def effect_hash(customer: str, amount: int) -> str:
    key = f"charge:{customer}:{amount}"
    return hashlib.sha256(key.encode()).hexdigest()[:12]


@dataclass
class MockStripe:
    charges: list[dict] = field(default_factory=list)
    _counter: int = 0
    
    def charge(self, customer: str, amount: int) -> dict:
        self._counter += 1
        c = {"id": f"ch_{self._counter:04d}", "customer": customer, "amount": amount}
        self.charges.append(c)
        return c
    
    def total(self) -> int:
        return sum(c["amount"] for c in self.charges)


@dataclass  
class Agent:
    name: str
    use_ledger: bool
    log: list[str] = field(default_factory=list)
    stripe: MockStripe = field(default_factory=MockStripe)
    api_calls: int = 0
    _ledger: EffectLedger | None = None
    _agent: object = None
    
    def _get_ledger(self) -> EffectLedger:
        if self._ledger is None:
            self._ledger = EffectLedger(EffectLedgerOptions(store=MemoryStore()))
        return self._ledger
    
    async def _charge(self, customer: str, amount: int) -> dict:
        h = effect_hash(customer, amount)
        
        if not self.use_ledger:
            self.log.append(f"[dim]         effect: {h}[/]")
            self.log.append("[yellow]         POST /v1/charges[/]")
            self.api_calls += 1
            r = self.stripe.charge(customer, amount)
            self.log.append(f"[green]         ⚡ STRIPE → {r['id']}[/]")
            return r
        
        self.log.append(f"[dim]         effect: {h}[/]")
        ledger = self._get_ledger()
        before = len(self.stripe.charges)
        
        async def handler(effect: Effect) -> dict:
            self.log.append("[yellow]         POST /v1/charges[/]")
            self.api_calls += 1
            r = self.stripe.charge(customer, amount)
            self.log.append(f"[green]         ⚡ STRIPE → {r['id']}[/]")
            return r
        
        result = await ledger.run(
            ToolCall(
                workflow_id=f"{customer}:{amount}",
                tool="stripe.charge",
                args={"customer": customer, "amount": amount}
            ),
            handler=handler,
        )
        
        if len(self.stripe.charges) == before:
            self.log.append(f"[cyan]         🔒 FOUND IN LEDGER[/]")
            self.log.append(f"[cyan]         → returning {result['id']}[/]")
        
        return result
    
    def _create_agent(self):
        agent_self = self
        
        @tool
        def charge(customer: str, amount: int) -> str:
            """Charge a customer. Args: customer (customer ID), amount (cents)"""
            agent_self.log.append(f"[bold magenta]TOOL:[/] charge(\"{customer}\", {amount})")
            r = asyncio.run(agent_self._charge(customer, amount))
            return f"Charged ${amount/100:.2f} to {customer}. ID: {r['id']}"
        
        self._agent = create_react_agent(
            ChatOpenAI(model="gpt-4o-mini", temperature=0),
            tools=[charge],
        )
    
    def chat(self, message: str):
        if not self._agent:
            self._create_agent()
        
        self.log.append(f"[bold cyan]USER:[/] {message}")
        self.log.append("[yellow]THINKING...[/]")
        
        for event in self._agent.stream(
            {"messages": [("user", message)]},
            stream_mode="values",
        ):
            pass
        
        self.log.append("[dim]DONE[/]")
        self.log.append("")
    
    def render(self) -> Panel:
        mode = "🔒 LEDGER" if self.use_ledger else "⚠️  NO LEDGER"
        style = "green" if self.use_ledger else "red"
        
        content = Text()
        content.append(f"{mode}\n\n", style=f"bold {style}")
        
        visible = self.log[-12:] if len(self.log) > 12 else self.log
        for line in visible:
            content.append_text(Text.from_markup(line + "\n"))
        
        content.append("\n")
        content.append(f"API Calls: {self.api_calls}  ", style="bold")
        content.append(f"Charges: {len(self.stripe.charges)}  ", style="bold")
        content.append(f"Total: ${self.stripe.total()/100:.2f}", style="bold")
        
        unique = len(set(c["customer"] for c in self.stripe.charges))
        if not self.use_ledger and len(self.stripe.charges) > unique:
            dups = len(self.stripe.charges) - unique
            content.append(f"\n⚠️ {dups} DUPLICATE(S)!", style="bold red")
        
        return Panel(content, title=self.name, border_style=style, width=55)


def main():
    if not os.environ.get("OPENAI_API_KEY"):
        print("Set OPENAI_API_KEY")
        sys.exit(1)
    
    console = Console(width=115)
    
    left = Agent(name="Without Ledger", use_ledger=False)
    right = Agent(name="With Ledger", use_ledger=True)
    
    scenarios = [
        "charge customer-1 $50",
        "charge customer-2 $75",
        "charge customer-1 $50",
    ]
    
    def render():
        return Columns([left.render(), right.render()], equal=True, expand=True)
    
    with Live(render(), console=console, refresh_per_second=10) as live:
        time.sleep(1)
        
        for msg in scenarios:
            left.chat(msg)
            live.update(render())
            time.sleep(0.5)
            
            right.chat(msg)
            live.update(render())
            time.sleep(1.5)
        
        time.sleep(3)


if __name__ == "__main__":
    main()
