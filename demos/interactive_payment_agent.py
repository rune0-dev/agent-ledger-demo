"""
Interactive Payment Ops Agent - Test the ledger with real LLM decision-making.

This is a real LangGraph agent you can use to test ledger behavior:
- LLM decides which tools to call (not scripted)
- Mocked external APIs (Stripe, Email, Accounting) with call tracking
- Ledger protection on all side-effecting operations
- Observable proof that duplicate calls are prevented

Usage:
    python demos/interactive_payment_agent.py
"""

from __future__ import annotations

import asyncio
import os

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from agent_ledger import (
    Effect,
    EffectLedger,
    EffectLedgerOptions,
    MemoryStore,
    RunOptions,
    ToolCall,
)


class MockStripeAPI:
    def __init__(self):
        self.call_log = []
    
    def create_refund(self, charge_id: str, amount: float) -> dict:
        self.call_log.append({"charge_id": charge_id, "amount": amount})
        print(f"    💳 [STRIPE API CALLED] Refunding ${amount:.2f} for {charge_id}")
        return {
            "refund_id": f"re_{len(self.call_log)}",
            "charge_id": charge_id,
            "amount": amount,
            "status": "succeeded",
        }
    
    def get_call_count(self) -> int:
        return len(self.call_log)


class MockEmailAPI:
    def __init__(self):
        self.call_log = []
    
    def send_email(self, to: str, subject: str) -> dict:
        self.call_log.append({"to": to, "subject": subject})
        print(f"    📧 [EMAIL API CALLED] Sending to {to}: {subject}")
        return {
            "message_id": f"msg_{len(self.call_log)}",
            "to": to,
            "status": "sent",
        }
    
    def get_call_count(self) -> int:
        return len(self.call_log)


stripe_api = MockStripeAPI()
email_api = MockEmailAPI()

ledger_store = MemoryStore()
ledger = EffectLedger(EffectLedgerOptions(store=ledger_store))


@tool
def refund_payment(ticket_id: str, charge_id: str, amount: float) -> str:
    """
    Issue a refund through Stripe. This is a DANGEROUS operation that must not be duplicated.
    
    Args:
        ticket_id: The support ticket ID
        charge_id: The Stripe charge ID to refund
        amount: Amount to refund in dollars
    """
    
    async def handler(effect: Effect) -> dict:
        return stripe_api.create_refund(charge_id, amount)
    
    result = asyncio.run(ledger.run(
        ToolCall(
            workflow_id=f"refund-{ticket_id}",
            tool="stripe.refund",
            args={"charge_id": charge_id, "amount": amount},
        ),
        handler=handler,
    ))
    
    return f"Refund issued: {result['refund_id']} for ${amount:.2f}"


@tool
def send_confirmation_email(ticket_id: str, customer_email: str, amount: float) -> str:
    """
    Send refund confirmation email to customer.
    
    Args:
        ticket_id: The support ticket ID
        customer_email: Customer's email address
        amount: Refund amount
    """
    
    async def handler(effect: Effect) -> dict:
        return email_api.send_email(customer_email, f"Refund processed: ${amount:.2f}")
    
    result = asyncio.run(ledger.run(
        ToolCall(
            workflow_id=f"refund-{ticket_id}",
            tool="email.send",
            args={"to": customer_email, "subject": f"Refund ${amount:.2f}"},
        ),
        handler=handler,
    ))
    
    return f"Email sent: {result['message_id']}"


def create_agent():
    """Create real LangGraph agent."""
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    memory = MemorySaver()
    
    return create_react_agent(
        model,
        tools=[refund_payment, send_confirmation_email],
        checkpointer=memory,
    )


def print_stats():
    """Show observable API call counts."""
    print("\n" + "=" * 70)
    print("📊 EXTERNAL API CALL COUNTS (Proof of Idempotency)")
    print("=" * 70)
    print(f"  Stripe API calls:  {stripe_api.get_call_count()}")
    print(f"  Email API calls:   {email_api.get_call_count()}")
    print("=" * 70)
    print("\nℹ️  If ledger is working: counts should NOT increase when LLM retries tools")
    print("=" * 70)


def main():
    if not os.environ.get("OPENAI_API_KEY"):
        print("⚠️  Set OPENAI_API_KEY to run this demo")
        return
    
    print("=" * 70)
    print("🤖 INTERACTIVE PAYMENT OPS AGENT")
    print("=" * 70)
    print("\nThis is a REAL LangGraph agent. The LLM decides what to do.")
    print("Mocked APIs track actual calls to prove idempotency.\n")
    print("Commands:")
    print("  /stats  - Show API call counts")
    print("  /quit   - Exit")
    print("=" * 70)
    
    agent = create_agent()
    thread_id = "test-session-1"
    config = {"configurable": {"thread_id": thread_id}}
    
    print("\n💡 Try this:")
    print('   "Process refund for ticket T-123, charge ch_abc, $75 to alice@example.com"')
    print('   Then ask it again to see ledger prevent duplicates!\n')
    
    while True:
        try:
            user_input = input("\n👤 You: ").strip()
            
            if not user_input:
                continue
            
            if user_input == "/quit":
                print("👋 Goodbye!")
                break
            
            if user_input == "/stats":
                print_stats()
                continue
            
            print("\n🤖 Agent:")
            print("-" * 70)
            
            for event in agent.stream(
                {"messages": [("user", user_input)]},
                config=config,
                stream_mode="values",
            ):
                last_msg = event["messages"][-1]
                
                if hasattr(last_msg, "content") and last_msg.content:
                    if last_msg.type == "ai" and (not hasattr(last_msg, "tool_calls") or not last_msg.tool_calls):
                        print(f"\n{last_msg.content}")
            
            print("-" * 70)
            print_stats()
            
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
