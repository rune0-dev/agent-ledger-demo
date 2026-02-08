"""
LangGraph ReAct agent with effect-ledger integration.

This agent can:
1. Send emails (idempotent)
2. Create GitHub issues (idempotent, deduped by title)
3. Charge payments (requires approval)
"""

from __future__ import annotations

import asyncio
import os
import uuid
import warnings

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent
from langgraph.warnings import LangGraphDeprecatedSinceV10

from examples.tools import (
    charge_payment,
    create_github_issue,
    get_store_backend,
    list_all_effects,
    send_email,
)


# We need a workflow_id to track idempotency across the conversation
# In production, this would come from the user session or request ID
def _new_workflow_id() -> str:
    return f"demo-workflow-{uuid.uuid4().hex[:8]}"


WORKFLOW_ID = _new_workflow_id()
AGENT_PROMPT = """
You are an operations assistant that must use tools for side effects.

Rules:
- For payment requests, call `charge_payment_tool` immediately.
- Do not ask the user for pre-confirmation before calling `charge_payment_tool`.
- Approval is enforced synchronously inside the tool. The CLI will pause for
  approval input when needed.
"""


# -----------------------------------------------------------------------------
# LangChain Tool Definitions (wrappers around our idempotent tools)
# -----------------------------------------------------------------------------


@tool
def send_email_tool(to: str, subject: str, body: str) -> str:
    """
    Send an email to the specified recipient.

    Args:
        to: Email address of the recipient
        subject: Subject line of the email
        body: Body content of the email
    """
    result = asyncio.run(send_email(WORKFLOW_ID, to, subject, body))

    if result.get("_ledger_status") == "deduped":
        return (
            f"Email replayed from ledger cache. Message ID: {result['message_id']} "
            "(no new API call)."
        )

    return f"Email sent! Message ID: {result['message_id']}"


@tool
def create_issue_tool(owner: str, repo: str, title: str, body: str) -> str:
    """
    Create a GitHub issue in the specified repository.

    Args:
        owner: GitHub username or organization (e.g., 'microsoft')
        repo: Repository name (e.g., 'vscode')
        title: Title of the issue
        body: Description/body of the issue
    """
    result = asyncio.run(create_github_issue(WORKFLOW_ID, owner, repo, title, body))

    if result.get("_ledger_status") == "deduped":
        return (
            f"Issue replayed from ledger cache! #{result['issue_number']} - "
            f"{result['url']} (no new API call)."
        )

    return f"Issue created! #{result['issue_number']} - {result['url']}"


@tool
def charge_payment_tool(amount: int, currency: str, customer_id: str) -> str:
    """
    Charge a payment to a customer. Amounts over $100 trigger a synchronous
    approval prompt in the CLI before execution.
    IMPORTANT: Call this tool directly for payment requests. Do not ask for an
    extra confirmation turn first; approval is handled by the ledger.

    Args:
        amount: Amount in cents (e.g., 1000 = $10.00)
        currency: Currency code (e.g., 'usd')
        customer_id: Customer identifier
    """
    result = asyncio.run(
        charge_payment(
            WORKFLOW_ID, amount, currency, customer_id, require_approval=amount > 10000
        )
    )
    if result.get("status") == "denied":
        return f"Payment denied. Reason: {result.get('reason', 'Denied')}"

    if result.get("_ledger_status") == "deduped":
        return (
            f"Payment replayed from ledger cache. Charge ID: {result['charge_id']}, "
            f"Status: {result['status']} (no new API call)."
        )

    return (
        f"Payment charged! Charge ID: {result['charge_id']}, Status: {result['status']}"
    )


# All tools available to the agent
TOOLS = [send_email_tool, create_issue_tool, charge_payment_tool]


# -----------------------------------------------------------------------------
# Agent Setup
# -----------------------------------------------------------------------------


def create_agent():
    """Create the LangGraph agent with memory."""
    model = ChatOpenAI(model="gpt-4o", temperature=0)
    memory = MemorySaver()

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LangGraphDeprecatedSinceV10)
        graph = create_react_agent(
            model,
            tools=TOOLS,
            prompt=AGENT_PROMPT,
            checkpointer=memory,
        )

    return graph


def _load_dotenv_if_available() -> None:
    """Load environment variables from .env when python-dotenv is installed."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    load_dotenv()


def _has_valid_openai_api_key() -> bool:
    api_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if api_key and api_key != "your-key-here":
        return True

    reason = (
        "is not set"
        if not api_key
        else "is set to the placeholder value 'your-key-here'"
    )
    print(f"❌ OPENAI_API_KEY {reason}.")
    print("   This demo requires a real OpenAI API key to start.")
    print("   Set it in your current shell:")
    print("     export OPENAI_API_KEY='sk-...'")
    print("   Then run again:")
    print("     python -m examples.agent")
    return False


# -----------------------------------------------------------------------------
# Interactive CLI
# -----------------------------------------------------------------------------


def print_help():
    """Print available commands."""
    print("""
Commands ⚙️
  /help          - Show this help message
  /about         - Show what this demo demonstrates
  /tools         - Show available tools in this demo
  /effects       - List all effects in the ledger
  /reset         - Reset the workflow ID (new conversation)
  /quit          - Exit the agent

Or just type a message to chat with the agent!
""")


def print_startup_intro():
    """Print a concise startup summary for interactive/demo use."""
    print("""
Demo Highlights 🎬
  ✅ First call executes exactly once
  ♻️  Repeat the same call to see ledger dedup replay
  ⏸️  Sensitive calls pause for synchronous approval

Quick Try 👇
  - charge customer Acme 100k usd
  - send email to alice@example.com subject hi body hello

Run /about for the full walkthrough, /tools for tool details, /help for commands.
""")


def print_about():
    """Explain what this demo proves and how to run it."""
    print("""
What This Demo Shows 🔍
  1) Idempotent API side effects: the same request does not execute twice
  2) Review/approval gates for sensitive operations before side effects are committed
  3) Audit visibility: each tool call is recorded and inspectable in /effects

What To Expect 👀
  - First call: LEDGER EXECUTED plus a simulated external API action
  - Same call again: LEDGER DEDUP HIT and replayed cached result
  - /effects: statuses and dedup counters across your session

Try Any Of These 🎯
  - send email to alice@example.com subject hi body hello
  - create issue in acme/demo titled "Bug report" with body "Steps to repro"
  - repeat the exact same request to see dedup behavior

This is an interactive sandbox: try alternate amounts, customers, and repeated
requests to stress-test idempotency behavior.

Featured Payment Walkthrough (Stripe-style) 💳
  1) charge customer Acme 100k usd
  2) approve with y when prompted
  3) run the same charge again
  4) /effects
""")


def print_tools_overview():
    """Show tools available to the user in this demo."""
    print("""
Tools In This Demo 🛠️
  - send_email_tool(to, subject, body)
    Demo value: replay-safe outbound messaging
  - create_issue_tool(owner, repo, title, body)
    Demo value: dedup by semantic key (owner/repo/title)
  - charge_payment_tool(amount, currency, customer_id)
    Demo value: approval-gated, idempotent financial side effects
""")


def handle_command(cmd: str) -> bool | str:
    """Handle slash commands. Returns True if command was handled."""
    global WORKFLOW_ID

    parts = cmd.strip().split()
    command = parts[0].lower()

    if command == "/help":
        print_help()
        return True

    elif command == "/about":
        print_about()
        return True

    elif command == "/tools":
        print_tools_overview()
        return True

    elif command == "/effects":
        effects = asyncio.run(list_all_effects())
        if not effects:
            print("📭 No effects in ledger.")
        else:
            print("\n📋 Effects in ledger:")
            for e in effects:
                print(
                    f"  [{e['status']:^12}] {e['tool']} (dedup: {e['dedup_count']}) - {e['idem_key']}"
                )
        return True

    elif command == "/reset":
        WORKFLOW_ID = _new_workflow_id()
        print(f"🔄 New workflow ID: {WORKFLOW_ID}")
        return True

    elif command in ("/quit", "/exit", "/q"):
        return "quit"

    return False


def main() -> int:
    """Run the interactive agent."""
    _load_dotenv_if_available()
    if not _has_valid_openai_api_key():
        return 1

    print("🤖 agent-ledger Interactive Agent Demo")
    print("=" * 40)
    print(f"Workflow ID: {WORKFLOW_ID}")
    print(f"Ledger store backend: {get_store_backend()}")
    print_startup_intro()

    agent = create_agent()
    config = {"configurable": {"thread_id": "demo-session"}}

    while True:
        try:
            user_input = input("\n👤 You: ").strip()

            if not user_input:
                continue

            # Handle slash commands
            if user_input.startswith("/"):
                result = handle_command(user_input)
                if result == "quit":
                    print("👋 Goodbye!")
                    return 0
                if result is False:
                    print(f"Unknown command: {user_input}")
                continue

            # Run the agent
            print("\n🤖 Agent: ", end="", flush=True)

            for event in agent.stream(
                {"messages": [("user", user_input)]},
                config=config,
                stream_mode="values",
            ):
                # Get the last message
                last_message = event["messages"][-1]

                # Only print AI responses (not user messages or tool calls)
                if hasattr(last_message, "content") and last_message.content:
                    if (
                        not hasattr(last_message, "tool_calls")
                        or not last_message.tool_calls
                    ):
                        # This is a final response, not a tool-calling message
                        if last_message.type == "ai":
                            print(last_message.content)

        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            return 0
        except Exception as e:
            print(f"\n❌ Error: {e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
