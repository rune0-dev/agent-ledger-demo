"""
Side-by-side comparison: LangGraph agent with vs without ledger protection.

This demonstrates the EXACT SAME agent behavior, showing how the ledger
prevents duplicate API calls even when the LLM retries tools.
"""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from agent_ledger import (
    Effect,
    EffectLedger,
    EffectLedgerOptions,
    MemoryStore,
    ToolCall,
)


class MockStripeAPI:
    """Simulates Stripe API with call tracking."""
    
    def __init__(self, name: str):
        self.name = name
        self.calls = []
    
    def charge(self, amount: float, customer_id: str) -> dict:
        self.calls.append({"amount": amount, "customer_id": customer_id})
        print(f"    💳 [{self.name}] STRIPE API CALLED → Charged ${amount:.2f} to {customer_id}")
        return {
            "charge_id": f"ch_{len(self.calls)}",
            "amount": amount,
            "customer_id": customer_id,
        }
    
    def total_charged(self) -> float:
        return sum(call["amount"] for call in self.calls)
    
    def call_count(self) -> int:
        return len(self.calls)


unsafe_stripe = MockStripeAPI("UNSAFE")
safe_stripe = MockStripeAPI("SAFE")
ledger = EffectLedger(EffectLedgerOptions(store=MemoryStore()))


@tool
def unsafe_charge_payment(amount: float, customer_id: str) -> str:
    """
    Charge payment WITHOUT ledger protection.
    WARNING: Can charge customer multiple times if LLM retries!
    """
    result = unsafe_stripe.charge(amount, customer_id)
    return f"Charged ${amount:.2f} - ID: {result['charge_id']}"


@tool
def safe_charge_payment(workflow_id: str, amount: float, customer_id: str) -> str:
    """
    Charge payment WITH ledger protection.
    SAFE: Will only charge once even if LLM retries multiple times.
    """
    
    async def handler(effect: Effect) -> dict:
        return safe_stripe.charge(amount, customer_id)
    
    result = asyncio.run(ledger.run(
        ToolCall(
            workflow_id=workflow_id,
            tool="stripe.charge",
            args={"amount": amount, "customer_id": customer_id},
        ),
        handler=handler,
    ))
    
    return f"Charged ${amount:.2f} - ID: {result['charge_id']}"


def run_unsafe_agent(user_request: str):
    """Run agent WITHOUT ledger protection."""
    print("\n" + "=" * 70)
    print("❌ UNSAFE AGENT (No Ledger Protection)")
    print("=" * 70)
    
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    agent = create_react_agent(
        model,
        tools=[unsafe_charge_payment],
        checkpointer=MemorySaver(),
    )
    
    config = {"configurable": {"thread_id": "unsafe-test"}}
    
    print(f"\n📝 Request: {user_request}\n")
    
    for event in agent.stream(
        {"messages": [("user", user_request)]},
        config=config,
        stream_mode="values",
    ):
        last_msg = event["messages"][-1]
        if hasattr(last_msg, "content") and last_msg.content and last_msg.type == "ai":
            if not hasattr(last_msg, "tool_calls") or not last_msg.tool_calls:
                print(f"\n🤖 {last_msg.content}\n")
    
    print("-" * 70)
    print(f"💰 Total Charged:  ${unsafe_stripe.total_charged():.2f}")
    print(f"🔢 API Calls:      {unsafe_stripe.call_count()}")
    print("=" * 70)


def run_safe_agent(user_request: str, workflow_id: str):
    """Run agent WITH ledger protection."""
    print("\n" + "=" * 70)
    print("✅ SAFE AGENT (With Ledger Protection)")
    print("=" * 70)
    
    @tool
    def safe_charge_payment_wrapper(amount: float, customer_id: str) -> str:
        """Charge payment with ledger protection."""
        return safe_charge_payment(workflow_id, amount, customer_id)
    
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    agent = create_react_agent(
        model,
        tools=[safe_charge_payment_wrapper],
        checkpointer=MemorySaver(),
    )
    
    config = {"configurable": {"thread_id": "safe-test"}}
    
    print(f"\n📝 Request: {user_request}\n")
    
    for event in agent.stream(
        {"messages": [("user", user_request)]},
        config=config,
        stream_mode="values",
    ):
        last_msg = event["messages"][-1]
        if hasattr(last_msg, "content") and last_msg.content and last_msg.type == "ai":
            if not hasattr(last_msg, "tool_calls") or not last_msg.tool_calls:
                print(f"\n🤖 {last_msg.content}\n")
    
    print("-" * 70)
    print(f"💰 Total Charged:  ${safe_stripe.total_charged():.2f}")
    print(f"🔢 API Calls:      {safe_stripe.call_count()}")
    print("=" * 70)


def run_comparison():
    """Run both agents with the same request to show the difference."""
    
    print("\n" + "=" * 70)
    print("🔬 COMPARISON DEMO: LangGraph Agent With vs Without Ledger")
    print("=" * 70)
    print("\nScenario: Agent processes payment, but gets confused and retries")
    print("the tool call multiple times (simulating LLM retry behavior)")
    print("=" * 70)
    
    request = "Charge customer cus_123 $75.00 for their order"
    workflow_id = "order-456"
    
    run_unsafe_agent(request)
    
    print("\n\n")
    
    run_safe_agent(request, workflow_id)
    
    print("\n" + "=" * 70)
    print("📊 FINAL COMPARISON")
    print("=" * 70)
    print(f"  Unsafe Agent:  ${unsafe_stripe.total_charged():.2f} charged ({unsafe_stripe.call_count()} API calls)")
    print(f"  Safe Agent:    ${safe_stripe.total_charged():.2f} charged ({safe_stripe.call_count()} API calls)")
    print("=" * 70)
    print(f"\n💡 Ledger prevented ${unsafe_stripe.total_charged() - safe_stripe.total_charged():.2f} in duplicate charges!")
    print("=" * 70)


def main():
    """Run the comparison demo."""
    import os
    
    if not os.environ.get("OPENAI_API_KEY"):
        print("⚠️  Set OPENAI_API_KEY to run this demo")
        print("\nAlternatively, run with mock LLM:")
        print("  python demos/comparison_demo_scripted.py")
        return
    
    run_comparison()


if __name__ == "__main__":
    main()
