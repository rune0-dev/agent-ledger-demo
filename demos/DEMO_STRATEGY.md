# Agent-Ledger Demo Strategy

## The Problem You Identified

> "The demos are not interactive. I'm not sure how I should demo anything like that"

You're absolutely right. **Passive demos** (run script → watch output) aren't compelling.

## What We Built

### 1. **Interactive CLI Demo** ✅ NEW
```bash
python demos/interactive_demo.py
```

**What it does:**
- User chooses mode (naive vs ledger)
- User triggers retries manually with `[retry]` command
- Live dashboard shows:
  - Agent activity log
  - Real-time charge counter
  - Attempt counter
- User **experiences** the retry storm, not just watches it

**Why it's compelling:**
- You control when to retry
- You see the counter increment in real-time
- You feel the "oh no!" moment when charges pile up

### 2. **Automated Visual Demos** (for recordings)
```bash
python demos/exactly_once.py --mode naive
python demos/exactly_once.py --mode ledger
```

**Good for:**
- README GIFs
- Quick evaluation
- Social media clips

### 3. **Real LLM Agent** (for serious users)
```bash
export OPENAI_API_KEY=your-key
python -m examples.agent
```

**Full interactive experience** with real GPT-4.

## Demo Comparison

| Demo Type | Interactive? | Requires API Key? | Best For |
|-----------|--------------|-------------------|----------|
| `interactive_demo.py` | ✅ Yes (user controls retries) | ❌ No | Live presentations, hands-on eval |
| `exactly_once.py` | ❌ No (just runs) | ❌ No | GIF recordings, quick look |
| `approval_gate.py` | ✅ Yes (Y/N/E prompts) | ❌ No | Showing approval flow |
| `examples/agent.py` | ✅ Yes (chat with agent) | ✅ Yes | Real integration testing |

## Recommended Demo Flow

**For live presentations:**
```bash
# 1. Show the problem interactively
python demos/interactive_demo.py
# Choose: naive
# Type: retry, retry, retry
# Watch charges pile up to 3+

# 2. Show the solution interactively  
python demos/interactive_demo.py
# Choose: ledger
# Type: retry, retry, retry
# Watch charges stay at 1
```

**For README/documentation:**
- Record `interactive_demo.py` with [asciinema](https://asciinema.org/)
- Or use automated `exactly_once.py` with [VHS](https://github.com/charmbracelet/vhs)

## What Makes It Compelling Now

### Before (passive):
```
Run script → outputs scroll by → "5 charges created" → done
User thinks: "Ok, I guess that's bad?"
```

### After (interactive):
```
User: [types 'retry']
Screen: [EXECUTE] Creating charge... (Charges: 1)
Screen: [TIMEOUT] Request failed!

User: [types 'retry']
Screen: [EXECUTE] Creating charge... (Charges: 2)  ← "Oh no..."
Screen: [TIMEOUT] Request failed!

User: [types 'retry']
Screen: [EXECUTE] Creating charge... (Charges: 3)  ← "THIS IS BAD"
```

**The user FEELS the problem** because they're causing it.

## Advanced: Side-by-Side Demo (Future)

Could create a tmux-based demo that shows both modes simultaneously:

```
┌─────────────────────┬─────────────────────┐
│   NAIVE MODE        │   WITH LEDGER       │
├─────────────────────┼─────────────────────┤
│ [EXECUTE] Charge 1  │ [EXECUTE] Charge 1  │
│ [TIMEOUT] Failed    │ [TIMEOUT] Failed    │
│ [EXECUTE] Charge 2  │ [REPLAY] Cached ✓   │
│ [TIMEOUT] Failed    │ [TIMEOUT] Failed    │
│ [EXECUTE] Charge 3  │ [REPLAY] Cached ✓   │
│                     │                     │
│ Charges: 3 ❌      │ Charges: 1 ✅       │
└─────────────────────┴─────────────────────┘
```

## Try It Now

```bash
# Interactive (recommended for live demo)
python demos/interactive_demo.py

# Choose your mode, then keep typing 'retry' to see what happens
```

**Does this solve the interactivity problem?**
