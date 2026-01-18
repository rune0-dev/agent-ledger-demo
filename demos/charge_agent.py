#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass, field
from http.server import HTTPServer, BaseHTTPRequestHandler

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.live import Live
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


console = Console(width=50)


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
class Demo:
    use_ledger: bool
    log: list[str] = field(default_factory=list)
    stripe: MockStripe = field(default_factory=MockStripe)
    api_calls: int = 0
    _ledger: EffectLedger | None = None
    _agent: object = None
    _live: Live | None = None
    
    def _get_ledger(self) -> EffectLedger:
        if self._ledger is None:
            self._ledger = EffectLedger(EffectLedgerOptions(store=MemoryStore()))
        return self._ledger
    
    def _refresh(self):
        if self._live:
            self._live.update(self.render())
    
    async def charge(self, customer: str, amount: int) -> dict:
        h = effect_hash(customer, amount)
        
        if not self.use_ledger:
            self.log.append(f"[dim]         effect: {h}[/]")
            self._refresh()
            self.log.append("[yellow]         POST /v1/charges[/]")
            self._refresh()
            self.api_calls += 1
            r = self.stripe.charge(customer, amount)
            self.log.append(f"[green]         ⚡ STRIPE → {r['id']}[/]")
            self._refresh()
            return r
        
        self.log.append(f"[dim]         effect: {h}[/]")
        self._refresh()
        
        ledger = self._get_ledger()
        before = len(self.stripe.charges)
        
        async def handler(effect: Effect) -> dict:
            self.log.append("[yellow]         POST /v1/charges[/]")
            self._refresh()
            self.api_calls += 1
            r = self.stripe.charge(customer, amount)
            self.log.append(f"[green]         ⚡ STRIPE → {r['id']}[/]")
            self._refresh()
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
            self._refresh()
            self.log.append(f"[cyan]         → returning {result['id']}[/]")
            self._refresh()
        
        return result
    
    def _create_agent(self):
        demo = self
        
        @tool
        def charge(customer: str, amount: int) -> str:
            """Charge a customer. Args: customer (customer ID), amount (cents)"""
            demo.log.append(f"[bold magenta]TOOL:[/] charge(customer=\"{customer}\", amount={amount})")
            demo._refresh()
            r = asyncio.run(demo.charge(customer, amount))
            return f"Charged ${amount/100:.2f} to {customer}. ID: {r['id']}"
        
        self._agent = create_react_agent(
            ChatOpenAI(model="gpt-4o-mini", temperature=0),
            tools=[charge],
        )
    
    def chat(self, message: str) -> str:
        if not self._agent:
            self._create_agent()
        
        self.log.append(f"[bold cyan]USER:[/] {message}")
        self._refresh()
        self.log.append("[yellow]THINKING...[/]")
        self._refresh()
        
        result = None
        for event in self._agent.stream(
            {"messages": [("user", message)]},
            stream_mode="values",
        ):
            msg = event["messages"][-1]
            if hasattr(msg, "content") and msg.content and msg.type == "ai":
                if not getattr(msg, "tool_calls", None):
                    result = msg.content
        
        self.log.append("[dim]DONE[/]")
        self.log.append("")
        self._refresh()
        return result or ""
    
    def render(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=5),
            Layout(name="log"),
            Layout(name="stats", size=6),
        )
        
        mode = "🔒 LEDGER" if self.use_ledger else "⚠️  NO LEDGER"
        style = "green" if self.use_ledger else "red"
        header_text = Text()
        header_text.append("🤖 payment-agent\n", style="bold")
        header_text.append(mode, style=f"bold {style}")
        layout["header"].update(Panel(header_text, style=style))
        
        visible_lines = self.log[-15:] if len(self.log) > 15 else self.log
        log_text = Text()
        for line in visible_lines:
            log_text.append_text(Text.from_markup(line + "\n"))
        layout["log"].update(Panel(log_text, title="Log", border_style="dim"))
        
        t = Table(show_header=False, box=None, padding=(0, 1))
        t.add_column(width=12)
        t.add_column(style="bold")
        t.add_row("API Calls", str(self.api_calls))
        t.add_row("Charges", str(len(self.stripe.charges)))
        t.add_row("Total", f"${self.stripe.total()/100:.2f}")
        
        unique_customers = len(set(c["customer"] for c in self.stripe.charges))
        if not self.use_ledger and len(self.stripe.charges) > unique_customers:
            duplicates = len(self.stripe.charges) - unique_customers
            loss = sum(c["amount"] for c in self.stripe.charges) - sum(
                next(c["amount"] for c in self.stripe.charges if c["customer"] == cust)
                for cust in set(c["customer"] for c in self.stripe.charges)
            )
            t.add_row("[red]⚠️ DUPLICATES[/]", f"[red bold]{duplicates}[/]")
            t.add_row("[red]💸 LOSS[/]", f"[red bold]${loss/100:.2f}[/]")
        
        layout["stats"].update(Panel(t, border_style="blue"))
        return layout


def run_interactive(demo: Demo):
    demo.log.append("[dim]Type: charge customer-1 $50[/]")
    demo.log.append("")
    
    with Live(demo.render(), console=console, refresh_per_second=10) as live:
        demo._live = live
        while True:
            try:
                live.stop()
                msg = console.input("[bold]>[/] ").strip()
                if not msg:
                    msg = "charge customer-1 $99"
                live.start()
                demo.chat(msg)
                live.update(demo.render())
            except (KeyboardInterrupt, EOFError):
                break


def run_server(demo: Demo, port: int):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args): pass
        
        def do_POST(self):
            if self.path != "/chat":
                self.send_error(404)
                return
            
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode() if length else "{}"
            data = json.loads(body) if body else {}
            message = data.get("message") or data.get("msg") or "charge customer-1 $99"
            
            demo.chat(message)
            
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "ok": True,
                "api_calls": demo.api_calls,
                "charges": len(demo.stripe.charges),
                "total": demo.stripe.total(),
            }).encode())
    
    demo.log.append(f"[dim]POST /chat {{\"message\": \"...\"}}[/]")
    demo.log.append(f"[dim]Listening :{port}[/]")
    demo.log.append("")
    server = HTTPServer(("", port), Handler)
    
    with Live(demo.render(), console=console, refresh_per_second=10) as live:
        demo._live = live
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def run_scenario(demo: Demo, delay: float):
    scenarios = [
        "charge customer-1 $50",
        "charge customer-2 $75",
        "charge customer-1 $50",
    ]
    
    demo.log.append("[dim]Running scenario...[/]")
    demo.log.append("")
    
    with Live(demo.render(), console=console, refresh_per_second=10) as live:
        demo._live = live
        time.sleep(delay)
        
        for msg in scenarios:
            demo.chat(msg)
            live.update(demo.render())
            time.sleep(delay)
        
        time.sleep(delay * 2)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ledger", action="store_true")
    group.add_argument("--no-ledger", action="store_true")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--scenario", action="store_true")
    parser.add_argument("--delay", type=float, default=2.0)
    args = parser.parse_args()
    
    if not os.environ.get("OPENAI_API_KEY"):
        print("Set OPENAI_API_KEY")
        sys.exit(1)
    
    demo = Demo(use_ledger=args.ledger)
    
    if args.scenario:
        run_scenario(demo, args.delay)
    elif args.serve:
        run_server(demo, args.port)
    else:
        run_interactive(demo)


if __name__ == "__main__":
    main()
