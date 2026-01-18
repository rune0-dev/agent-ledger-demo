# Effect Ledger Examples

Example LangGraph agents demonstrating [effect-ledger](https://github.com/rune0/effect-ledger-py) for idempotent tool calls.

## What This Demonstrates

1. **Idempotent Tool Calls** - Same request = same result, no duplicate side effects
2. **Audit Trail** - Every tool execution is recorded
3. **Approval Workflows** - Sensitive operations (payments) require human approval

## Quick Start

```bash
# Clone and install
git clone https://github.com/rune0/effect-ledger-examples
cd effect-ledger-examples
pip install -e .

# Set your OpenAI API key
export OPENAI_API_KEY='your-key-here'

# Run the agent
python -m examples.agent
```

## Example Session

```
🤖 Effect Ledger Agent Demo
========================================
Workflow ID: demo-workflow-001

Commands:
  /help          - Show this help message
  /effects       - List all effects in the ledger
  /pending       - List effects waiting for approval
  /approve <key> - Approve a pending effect
  /deny <key>    - Deny a pending effect
  /quit          - Exit the agent

👤 You: Send an email to alice@example.com about the meeting tomorrow

🤖 Agent:   📧 [EMAIL API] Sending to alice@example.com: Meeting Tomorrow
Email sent! Message ID: msg_1234

👤 You: Send the same email again

🤖 Agent: Email sent! Message ID: msg_1234
(Note: No actual API call - returned cached result!)

👤 You: /effects

📋 Effects in ledger:
  [  succeeded  ] email.send (dedup: 1) - a1b2c3d4...
```

## Tools Available

| Tool | Description | Idempotency |
|------|-------------|-------------|
| `send_email` | Send an email | By (to, subject, body) |
| `create_issue` | Create GitHub issue | By (owner, repo, title) only |
| `charge_payment` | Charge payment | By (amount, customer_id). **Requires approval** for >$100 |

## How It Works

```python
from effect_ledger import EffectLedger, ToolCall, MemoryStore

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
# Request requires approval
result = await ledger.run(
    ToolCall(...),
    handler=charge_payment,
    run_options=RunOptions(requires_approval=True),
)

# Elsewhere (admin panel, CLI):
await ledger.approve(idem_key)  # → executes the handler
# or
await ledger.deny(idem_key, reason="Not authorized")
```

## Project Structure

```
effect-ledger-examples/
├── pyproject.toml
├── README.md
└── examples/
    ├── __init__.py
    ├── tools.py      # Idempotent tool wrappers
    └── agent.py      # LangGraph agent + CLI
```

## License

MIT
