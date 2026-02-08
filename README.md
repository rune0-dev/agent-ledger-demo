# agent-ledger Interactive Demo

This repository is the official interactive demo for [agent-ledger](https://github.com/rune0-dev/agent-ledger).
Use it to feel the core behavior in a real CLI loop: approval-gated execution, replay-safe retries, and inspectable effect receipts.

If you want the library docs and production integration guide, start in the main repo:
[rune0-dev/agent-ledger](https://github.com/rune0-dev/agent-ledger).

<p align="center">
  <img src="assets/agent-demo.gif" alt="agent-ledger interactive demo" width="540">
</p>

## Try It in 2 Minutes (Recommended)

Requires Python 3.10+ and an OpenAI API key.

```bash
git clone https://github.com/rune0-dev/agent-ledger-demo
cd agent-ledger-demo

python3 -m venv .venv
source .venv/bin/activate

python -m pip install -e .
export OPENAI_API_KEY='sk-...'

agent
```

Try this first:

- `charge customer Acme 100k usd` (approval gate + effect creation)
- Approve with `y` when prompted
- Repeat the exact same request (dedup replay, no duplicate charge)
- `/effects` (inspect recorded effects and dedup count)

## What This Demonstrates

1. **Idempotent Tool Calls** - Same request = same result, no duplicate side effects
2. **Approval Workflows** - Sensitive operations (payments) pause until approved
3. **Audit Trail** - Every side effect is recorded and queryable

## Alternative: Existing Python Environment

```bash
# Clone and install (without creating a virtual environment)
git clone https://github.com/rune0-dev/agent-ledger-demo
cd agent-ledger-demo
python -m pip install -e .

# Set your OpenAI API key (required)
export OPENAI_API_KEY='sk-...'

# Run the agent
agent
```

### Optional: Use Postgres Store

By default, the demo uses in-memory storage. To switch to Postgres:

```bash
# Install optional Postgres dependencies
python -m pip install -e ".[postgres]"

# Select backend and provide DSN
export EFFECT_LEDGER_STORE=postgres
export EFFECT_LEDGER_POSTGRES_DSN='postgresql://localhost:5432/mydb'

agent
```

`EFFECT_LEDGER_POSTGRES_DSN` can be replaced with `DATABASE_URL`.

## Example Session

```
🤖 agent-ledger Interactive Agent Demo
========================================
Workflow ID: demo-workflow-001

Commands:
  /help          - Show this help message
  /effects       - List all effects in the ledger
  /reset         - Reset the workflow ID (new conversation)
  /quit          - Exit the agent

👤 You: charge customer Acme 100k usd

🤖 Agent:   ⏸️ [APPROVAL REQUIRED] Charge $100000.00 USD for Acme
     🧾 [LEDGER EFFECT CREATED] a5a0cb9ee815fbd3... status=requires_approval
     Approve payment now? [y/n]: y
     ✅ Approved
  💳 [STRIPE API] Charging Acme: 10000000 usd
  ✅ [LEDGER EXECUTED] stripe.charges.create (a5a0cb9ee815fbd3...) -> executed side effect

👤 You: charge customer Acme 100k usd

🤖 Agent:   ♻️ [LEDGER DEDUP HIT] stripe.charges.create (a5a0cb9ee815fbd3...) -> replayed cached result

👤 You: /effects

📋 Effects in ledger:
  [ succeeded  ] stripe.charges.create (dedup: 1) - a5a0cb9ee815fbd3...
```

## Tools Available

| Tool | Description | Idempotency |
|------|-------------|-------------|
| `send_email` | Send an email | By (to, subject, body) |
| `create_issue` | Create GitHub issue | By (owner, repo, title) only |
| `charge_payment` | Charge payment | By (amount, customer_id). **Requires approval** for >$100 |

## How It Works

```python
from agent_ledger import EffectLedger, EffectLedgerOptions, MemoryStore, ToolCall

ledger = EffectLedger(EffectLedgerOptions(store=MemoryStore()))

# Wrap your tool call
result = await ledger.run(
    ToolCall(
        workflow_id="order-123",
        tool="email.send",
        args={"to": "alice@example.com", "subject": "Hello"},
    ),
    handler=lambda effect: send_email_api(...)
)

# Second call with same args → returns cached result, no API call
result2 = await ledger.run(...)  # Same args
assert result == result2  # ✅ Idempotent!
```

## Approval Flow

For sensitive operations:

```python
from agent_ledger import LedgerHooks

# Request requires approval
result = await ledger.run(
    ToolCall(...),
    handler=charge_payment,
    hooks=LedgerHooks(requires_approval=lambda call: True),
)

# Elsewhere (admin panel, CLI):
await ledger.approve(idem_key)  # → executes the handler
# or
await ledger.deny(idem_key, reason="Not authorized")
```

## Project Structure

```
agent-ledger-demo/
├── pyproject.toml
├── README.md
└── examples/
    ├── __init__.py
    ├── tools.py      # Idempotent tool wrappers
    └── agent.py      # LangGraph agent + CLI
```

## License

MIT
