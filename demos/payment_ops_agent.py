"""
Payment Operations Agent - Real LangGraph workflow with LLM decision-making.

This demonstrates exactly-once semantics in a real payment refund workflow:
1. LLM autonomously decides which tools to call
2. Side-effecting tools wrapped in ledger.run()
3. Approval gates for high-value refunds
4. Observable LLM reasoning and tool execution

Usage:
    python demos/payment_ops_agent.py refund TICKET-123
    python demos/payment_ops_agent.py refund TICKET-456 --crash-at stripe_refund
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from agent_ledger import (
    Effect,
    EffectLedger,
    EffectLedgerOptions,
    EffectStatus,
    MemoryStore,
    RunOptions,
    ToolCall,
)

# -----------------------------------------------------------------------------
# Mock External Services (with observable state)
# -----------------------------------------------------------------------------


class TicketDatabase:
    """Mock ticket database."""

    def __init__(self):
        self.tickets = {
            "TICKET-123": {
                "ticket_id": "TICKET-123",
                "customer_email": "alice@example.com",
                "customer_name": "Alice Johnson",
                "original_charge_id": "ch_abc123",
                "amount": 75.00,
                "currency": "usd",
                "reason": "Product defect",
            },
            "TICKET-456": {
                "ticket_id": "TICKET-456",
                "customer_email": "bob@example.com",
                "customer_name": "Bob Smith",
                "original_charge_id": "ch_def456",
                "amount": 120.00,
                "currency": "usd",
                "reason": "Did not receive product",
            },
            "TICKET-789": {
                "ticket_id": "TICKET-789",
                "customer_email": "charlie@example.com",
                "customer_name": "Charlie Davis",
                "original_charge_id": "ch_ghi789",
                "amount": 5000.00,
                "currency": "usd",
                "reason": "Billing error",
            },
        }

    def get_ticket(self, ticket_id: str) -> dict | None:
        return self.tickets.get(ticket_id)


class StripeAPI:
    """Mock Stripe API with observable call tracking."""

    def __init__(self):
        self.refunds_issued = []  # Track all refund calls

    def create_refund(self, charge_id: str, amount: float, currency: str) -> dict:
        refund = {
            "refund_id": f"re_{hash((charge_id, amount)) % 100000}",
            "charge_id": charge_id,
            "amount": amount,
            "currency": currency,
            "status": "succeeded",
        }
        self.refunds_issued.append(refund)
        print(f"  💳 [STRIPE API] Refunded {currency.upper()} ${amount:.2f} for charge {charge_id}")
        return refund

    def get_refund_count(self) -> int:
        """Get total number of refunds issued (for proving idempotency)."""
        return len(self.refunds_issued)


class EmailAPI:
    """Mock email API with observable call tracking."""

    def __init__(self):
        self.emails_sent = []  # Track all email calls

    def send_email(self, to: str, subject: str, body: str) -> dict:
        email = {
            "message_id": f"msg_{hash((to, subject)) % 10000}",
            "to": to,
            "subject": subject,
            "status": "sent",
        }
        self.emails_sent.append(email)
        print(f"  📧 [EMAIL API] Sent to {to}: {subject}")
        return email

    def get_email_count(self) -> int:
        """Get total number of emails sent (for proving idempotency)."""
        return len(self.emails_sent)


class AccountingSystem:
    """Mock accounting system with observable call tracking."""

    def __init__(self):
        self.ledger_entries = []  # Track all accounting entries

    def create_entry(self, entry_type: str, amount: float, reference: str) -> dict:
        entry = {
            "entry_id": f"ledger_{len(self.ledger_entries) + 1}",
            "type": entry_type,
            "amount": amount,
            "reference": reference,
        }
        self.ledger_entries.append(entry)
        print(f"  📊 [ACCOUNTING] Created {entry_type} entry: ${amount:.2f} (ref: {reference})")
        return entry

    def get_entry_count(self) -> int:
        """Get total number of ledger entries (for proving idempotency)."""
        return len(self.ledger_entries)


# -----------------------------------------------------------------------------
# Global State (in-memory for now, will be SQLite later)
# -----------------------------------------------------------------------------

ticket_db = TicketDatabase()
stripe_api = StripeAPI()
email_api = EmailAPI()
accounting = AccountingSystem()

_store = MemoryStore()
_ledger = EffectLedger(EffectLedgerOptions(store=_store))


# -----------------------------------------------------------------------------
# Ledger-Wrapped Tool Implementations
# -----------------------------------------------------------------------------


async def _fetch_ticket_details_impl(ticket_id: str) -> dict:
    """Fetch ticket details from database (read-only, no ledger needed)."""
    print(f"  🔍 [TICKET DB] Fetching {ticket_id}")
    ticket = ticket_db.get_ticket(ticket_id)
    if not ticket:
        raise ValueError(f"Ticket {ticket_id} not found")
    return ticket


async def _stripe_refund_impl(ticket_id: str, charge_id: str, amount: float, currency: str) -> dict:
    """Issue refund via Stripe (side-effect, needs ledger protection)."""

    async def handler(effect: Effect) -> dict:
        return stripe_api.create_refund(charge_id, amount, currency)

    # Require approval for refunds over $100
    require_approval = amount > 100.0

    return await _ledger.run(
        ToolCall(
            workflow_id=f"refund-{ticket_id}",
            tool="stripe.refunds.create",
            args={"charge_id": charge_id, "amount": amount, "currency": currency},
        ),
        handler=handler,
        run_options=RunOptions(requires_approval=require_approval),
    )


async def _send_refund_email_impl(ticket_id: str, customer_email: str, customer_name: str, amount: float) -> dict:
    """Send refund confirmation email (side-effect, needs ledger protection)."""

    async def handler(effect: Effect) -> dict:
        subject = f"Refund Processed - ${amount:.2f}"
        body = f"Dear {customer_name},\n\nYour refund of ${amount:.2f} has been processed.\n\nThank you."
        return email_api.send_email(customer_email, subject, body)

    return await _ledger.run(
        ToolCall(
            workflow_id=f"refund-{ticket_id}",
            tool="email.send",
            args={"to": customer_email, "subject": f"Refund - ${amount:.2f}"},
        ),
        handler=handler,
    )


async def _update_accounting_impl(ticket_id: str, amount: float, refund_id: str) -> dict:
    """Update accounting ledger (side-effect, needs ledger protection)."""

    async def handler(effect: Effect) -> dict:
        return accounting.create_entry("refund", amount, refund_id)

    return await _ledger.run(
        ToolCall(
            workflow_id=f"refund-{ticket_id}",
            tool="accounting.create_entry",
            args={"type": "refund", "amount": amount, "reference": refund_id},
        ),
        handler=handler,
    )


# -----------------------------------------------------------------------------
# LangChain Tool Wrappers (what the LLM sees)
# -----------------------------------------------------------------------------


@tool
def fetch_ticket_details(ticket_id: str) -> str:
    """
    Fetch details about a refund ticket.
    
    Args:
        ticket_id: The ticket identifier (e.g., TICKET-123)
    
    Returns:
        JSON string with ticket details including customer info, amount, and reason
    """
    result = asyncio.run(_fetch_ticket_details_impl(ticket_id))
    return str(result)


@tool
def issue_stripe_refund(ticket_id: str, charge_id: str, amount: float, currency: str = "usd") -> str:
    """
    Issue a refund through Stripe.
    
    ⚠️ IMPORTANT: Refunds over $100 require approval before processing.
    
    Args:
        ticket_id: The ticket identifier (for workflow tracking)
        charge_id: The original Stripe charge ID to refund
        amount: Amount to refund in dollars (e.g., 75.00)
        currency: Currency code (default: usd)
    
    Returns:
        JSON string with refund details or approval requirement notice
    """
    try:
        result = asyncio.run(_stripe_refund_impl(ticket_id, charge_id, amount, currency))
        return str(result)
    except Exception as e:
        if "requires_approval" in str(e).lower() or "approval" in str(e).lower():
            return f"⚠️ Refund of ${amount:.2f} requires manual approval. Please wait for approval before proceeding."
        raise


@tool
def send_refund_confirmation_email(ticket_id: str, customer_email: str, customer_name: str, amount: float) -> str:
    """
    Send refund confirmation email to customer.
    
    Args:
        ticket_id: The ticket identifier (for workflow tracking)
        customer_email: Customer's email address
        customer_name: Customer's name
        amount: Refund amount to mention in email
    
    Returns:
        JSON string with email send confirmation
    """
    result = asyncio.run(_send_refund_email_impl(ticket_id, customer_email, customer_name, amount))
    return str(result)


@tool
def update_accounting_ledger(ticket_id: str, amount: float, refund_id: str) -> str:
    """
    Update the accounting ledger with the refund transaction.
    
    Args:
        ticket_id: The ticket identifier (for workflow tracking)
        amount: Refund amount
        refund_id: The Stripe refund ID for reference
    
    Returns:
        JSON string with accounting entry confirmation
    """
    result = asyncio.run(_update_accounting_impl(ticket_id, amount, refund_id))
    return str(result)


# All tools available to the agent
TOOLS = [
    fetch_ticket_details,
    issue_stripe_refund,
    send_refund_confirmation_email,
    update_accounting_ledger,
]


# -----------------------------------------------------------------------------
# Agent Setup
# -----------------------------------------------------------------------------


def create_payment_ops_agent():
    """Create the LangGraph payment ops agent with LLM decision-making."""
    model = ChatOpenAI(model="gpt-4o", temperature=0)
    memory = MemorySaver()

    agent = create_react_agent(
        model,
        tools=TOOLS,
        checkpointer=memory,
    )

    return agent


# -----------------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------------


def print_stats():
    """Print observable side-effect counts."""
    print("\n" + "=" * 60)
    print("📊 SIDE-EFFECT COUNTS (Observable Proof of Idempotency)")
    print("=" * 60)
    print(f"  Stripe refunds issued:     {stripe_api.get_refund_count()}")
    print(f"  Emails sent:               {email_api.get_email_count()}")
    print(f"  Accounting entries:        {accounting.get_entry_count()}")
    print("=" * 60)


async def list_pending_approvals():
    """List effects waiting for approval."""
    effects = await _store.list_effects()
    pending = [e for e in effects if e.status == EffectStatus.REQUIRES_APPROVAL]
    
    if not pending:
        print("\n✅ No pending approvals")
        return
    
    print("\n⏳ PENDING APPROVALS:")
    print("=" * 60)
    for e in pending:
        print(f"  Tool: {e.tool}")
        print(f"  Args: {e.args_canonical}")
        print(f"  Key:  {e.idem_key[:32]}...")
        print("-" * 60)


async def approve_all_pending():
    """Approve all pending effects."""
    effects = await _store.list_effects()
    pending = [e for e in effects if e.status == EffectStatus.REQUIRES_APPROVAL]
    
    for e in pending:
        print(f"✅ Approving: {e.tool}")
        await _ledger.approve(e.idem_key)


def main():
    """Run the payment ops agent."""
    if not os.environ.get("OPENAI_API_KEY"):
        print("⚠️  OPENAI_API_KEY not set. Please set it to use the agent.")
        print("   export OPENAI_API_KEY='your-key-here'")
        return

    if len(sys.argv) < 3:
        print("Usage: python payment_ops_agent.py refund TICKET-ID")
        print("\nExample:")
        print("  python payment_ops_agent.py refund TICKET-123")
        print("  python payment_ops_agent.py refund TICKET-456")
        print("  python payment_ops_agent.py refund TICKET-789  # High-value, needs approval")
        return

    command = sys.argv[1]
    ticket_id = sys.argv[2]

    if command != "refund":
        print(f"Unknown command: {command}")
        print("Available commands: refund")
        return

    print("\n" + "=" * 60)
    print("🤖 PAYMENT OPS AGENT - Refund Workflow")
    print("=" * 60)
    print(f"Ticket ID: {ticket_id}")
    print(f"Workflow ID: refund-{ticket_id}")
    print("=" * 60)

    # Create agent
    agent = create_payment_ops_agent()
    config = {"configurable": {"thread_id": ticket_id}}

    # Run agent with task
    user_message = f"Process a full refund for ticket {ticket_id}. Fetch the ticket details, issue the Stripe refund, send a confirmation email to the customer, and update the accounting ledger."

    print(f"\n📝 TASK: {user_message}\n")
    print("🤖 AGENT EXECUTION:")
    print("-" * 60)

    try:
        # Stream agent execution
        for event in agent.stream(
            {"messages": [("user", user_message)]},
            config=config,
            stream_mode="values",
        ):
            last_message = event["messages"][-1]
            
            # Print tool calls
            if hasattr(last_message, "tool_calls") and last_message.tool_calls:
                for tool_call in last_message.tool_calls:
                    print(f"\n🔧 [TOOL CALL] {tool_call['name']}")
                    print(f"   Args: {tool_call['args']}")
            
            # Print AI responses
            if hasattr(last_message, "content") and last_message.content:
                if last_message.type == "ai" and (not hasattr(last_message, "tool_calls") or not last_message.tool_calls):
                    print(f"\n💬 [AGENT]: {last_message.content}")

        print("\n" + "-" * 60)
        
        # Check for pending approvals
        asyncio.run(list_pending_approvals())
        
        # Print stats
        print_stats()

    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
        print_stats()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        print_stats()


if __name__ == "__main__":
    main()
