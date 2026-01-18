# Payment Ops Agent Demo

Real LangGraph agent demonstrating exactly-once tool execution in a payment refund workflow.

## What This Demonstrates

✅ **Real LLM decision-making** - LangGraph ReAct agent autonomously chooses which tools to call  
✅ **Idempotent side-effects** - Stripe refunds, emails, and accounting updates protected by ledger  
✅ **Approval gates** - High-value refunds require manual approval  
✅ **Observable proof** - Side-effect counters show duplicate prevention  

## Quick Start (Simulated)

Run without OpenAI API key to see the workflow:

```bash
python -m demos.test_payment_ops
```

Output shows:
- First run: All API calls executed
- Second run: **Same results, but side-effect counts stay at 1** (idempotent!)

## Run with Real LLM

To see the actual LangGraph agent make autonomous decisions:

```bash
export OPENAI_API_KEY='your-key-here'
python demos/payment_ops_agent.py refund TICKET-123
```

You'll see:
- LLM reasoning about what tools to call
- Tool execution with ledger protection
- Observable side-effect counts proving idempotency

### Available Test Tickets

```
TICKET-123  →  $75 refund (no approval needed)
TICKET-456  →  $120 refund (requires approval)
TICKET-789  →  $5,000 refund (requires approval)
```

## Example Output

```
🤖 PAYMENT OPS AGENT - Refund Workflow
============================================================
Ticket ID: TICKET-123
Workflow ID: refund-TICKET-123

🤖 AGENT EXECUTION:
------------------------------------------------------------

🔧 [TOOL CALL] fetch_ticket_details
   Args: {'ticket_id': 'TICKET-123'}

  🔍 [TICKET DB] Fetching TICKET-123

🔧 [TOOL CALL] issue_stripe_refund
   Args: {'ticket_id': 'TICKET-123', 'charge_id': 'ch_abc123', 'amount': 75.0}

  💳 [STRIPE API] Refunded USD $75.00 for charge ch_abc123

🔧 [TOOL CALL] send_refund_confirmation_email
   Args: {'ticket_id': 'TICKET-123', 'customer_email': 'alice@example.com', ...}

  📧 [EMAIL API] Sent to alice@example.com: Refund Processed - $75.00

🔧 [TOOL CALL] update_accounting_ledger
   Args: {'ticket_id': 'TICKET-123', 'amount': 75.0, 'refund_id': 're_16612'}

  📊 [ACCOUNTING] Created refund entry: $75.00 (ref: re_16612)

============================================================
📊 SIDE-EFFECT COUNTS (Observable Proof of Idempotency)
============================================================
  Stripe refunds issued:     1
  Emails sent:               1
  Accounting entries:        1
============================================================
```

Run the same command again → counts stay at 1!

## How It Works

### Tool Wrapping Pattern

```python
async def _stripe_refund_impl(ticket_id, charge_id, amount, currency):
    async def handler(effect: Effect) -> dict:
        return stripe_api.create_refund(charge_id, amount, currency)

    return await ledger.run(
        ToolCall(
            workflow_id=f"refund-{ticket_id}",
            tool="stripe.refunds.create",
            args={"charge_id": charge_id, "amount": amount},
        ),
        handler=handler,
        run_options=RunOptions(requires_approval=amount > 100.0),
    )
```

The ledger ensures:
1. Same `workflow_id` + `tool` + `args` = cached result (no duplicate API call)
2. Approval required for high-value operations
3. Audit trail of all executions

### LangGraph Integration

```python
agent = create_react_agent(
    ChatOpenAI(model="gpt-4o"),
    tools=[fetch_ticket_details, issue_stripe_refund, ...],
    checkpointer=MemorySaver(),  # TODO: Replace with SqliteSaver for crash recovery
)
```

The agent autonomously:
1. Fetches ticket details
2. Decides whether to proceed based on amount
3. Issues refund (ledger-protected)
4. Sends email (ledger-protected)
5. Updates accounting (ledger-protected)

## Next Steps

- [ ] Replace `MemorySaver` with `SqliteSaver` for crash recovery
- [ ] Replace `MemoryStore` with persistent ledger store
- [ ] Add failure injection (`--crash-at`, `--timeout`)
- [ ] Add approval CLI (`/approve`, `/deny`)
- [ ] Compare with/without ledger to show duplicate charges
