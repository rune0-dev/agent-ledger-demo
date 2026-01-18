#!/usr/bin/env python3
"""
Demo script showing the payment ops agent with a mocked LLM.

This demonstrates the agent flow WITHOUT requiring OpenAI API key.
"""

import asyncio
from demos.payment_ops_agent import (
    ticket_db,
    stripe_api,
    email_api,
    accounting,
    _fetch_ticket_details_impl,
    _stripe_refund_impl,
    _send_refund_email_impl,
    _update_accounting_impl,
    print_stats,
)


async def demo_refund_workflow(ticket_id: str):
    """Simulate the agent's refund workflow manually."""
    
    print("=" * 60)
    print("🤖 PAYMENT OPS AGENT - Simulated Refund Workflow")
    print("=" * 60)
    print(f"Ticket ID: {ticket_id}")
    print(f"Workflow ID: refund-{ticket_id}")
    print("=" * 60)
    
    print("\n🔧 [STEP 1] Fetching ticket details...")
    ticket = await _fetch_ticket_details_impl(ticket_id)
    print(f"   Customer: {ticket['customer_name']} ({ticket['customer_email']})")
    print(f"   Amount: ${ticket['amount']:.2f} {ticket['currency'].upper()}")
    print(f"   Reason: {ticket['reason']}")
    
    print("\n🔧 [STEP 2] Issuing Stripe refund...")
    try:
        refund = await _stripe_refund_impl(
            ticket_id,
            ticket['original_charge_id'],
            ticket['amount'],
            ticket['currency']
        )
        print(f"   Refund ID: {refund['refund_id']}")
        print(f"   Status: {refund['status']}")
    except Exception as e:
        print(f"   ⚠️ {e}")
        print(f"   (This is expected for high-value refunds)")
        return
    
    print("\n🔧 [STEP 3] Sending confirmation email...")
    email = await _send_refund_email_impl(
        ticket_id,
        ticket['customer_email'],
        ticket['customer_name'],
        ticket['amount']
    )
    print(f"   Message ID: {email['message_id']}")
    
    print("\n🔧 [STEP 4] Updating accounting ledger...")
    ledger_entry = await _update_accounting_impl(
        ticket_id,
        ticket['amount'],
        refund['refund_id']
    )
    print(f"   Entry ID: {ledger_entry['entry_id']}")
    
    print("\n✅ Refund workflow completed!")
    print_stats()


async def demo_idempotency(ticket_id: str):
    """Demonstrate that running the same workflow twice is idempotent."""
    
    print("\n" + "=" * 60)
    print("🔁 IDEMPOTENCY TEST - Running same workflow twice")
    print("=" * 60)
    
    print("\n📌 FIRST RUN:")
    await demo_refund_workflow(ticket_id)
    
    print("\n\n📌 SECOND RUN (should see cached results, no new API calls):")
    await demo_refund_workflow(ticket_id)


def main():
    """Run the demo."""
    
    print("Available tickets:")
    print("  TICKET-123: $75.00 refund (Alice Johnson)")
    print("  TICKET-456: $120.00 refund (Bob Smith) - requires approval")
    print("  TICKET-789: $5000.00 refund (Charlie Davis) - requires approval")
    
    print("\n" + "=" * 60)
    print("DEMO 1: Simple refund workflow")
    print("=" * 60)
    asyncio.run(demo_refund_workflow("TICKET-123"))
    
    print("\n\n" + "=" * 60)
    print("DEMO 2: Idempotency test (run twice)")
    print("=" * 60)
    asyncio.run(demo_idempotency("TICKET-123"))


if __name__ == "__main__":
    main()
