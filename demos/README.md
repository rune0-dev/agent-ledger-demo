# agent-ledger Demos

Visual demonstrations of agent-ledger's core features.

## Prerequisites

```bash
pip install rich agent-ledger langchain-core langgraph
```

## Demo Philosophy

These demos use **simulated agent behavior** to ensure:
- ✅ Deterministic output (same every time)
- ✅ No API keys required
- ✅ Fast execution (under 2 minutes)
- ✅ Perfect for terminal recordings

The **retry logic, tool execution, and ledger integration** are 100% real. Only the "agent thinking" is scripted.

For a **full LLM-powered agent**, see `/examples/agent.py` (requires `OPENAI_API_KEY`).

## Demo 1: Exactly-Once Execution (The Retry Storm)

Shows what happens when an AI agent retries a payment through a flaky network.

### Without Protection (Naive Mode)

```bash
python demos/exactly_once.py --mode naive --retries 5
```

**What you'll see**: Agent retries → 5 charges created. Customer pays 5x.

### With agent-ledger

```bash
python demos/exactly_once.py --mode ledger --retries 5
```

**What you'll see**: Same retries → 1 charge created. Ledger deduplicates.

### Crash Recovery

```bash
# Crash mid-execution
python demos/exactly_once.py --mode ledger --crash-after 1

# Resume - instant replay, no duplicate
python demos/exactly_once.py --mode ledger
```

<!-- GIF: exactly_once_demo.gif -->

## Demo 2: Approval Gates

Shows human-in-the-loop for dangerous actions.

```bash
python demos/approval_gate.py
```

**What you'll see**:
1. Agent wants to refund $500
2. Execution pauses → `[Y]es / [N]o / [E]dit`
3. Human approves, modifies, or denies

<!-- GIF: approval_gate_demo.gif -->

## Recording Demos

Use [VHS](https://github.com/charmbracelet/vhs) for scripted terminal recordings:

```bash
# Install VHS
brew install vhs  # or: go install github.com/charmbracelet/vhs@latest

# Record
vhs demos/exactly_once.tape
```
