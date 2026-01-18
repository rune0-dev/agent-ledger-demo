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
from functools import partial

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from examples.tools import (
    approve_effect,
    charge_payment,
    create_github_issue,
    deny_effect,
    list_all_effects,
    list_pending_effects,
    send_email,
)

# We need a workflow_id to track idempotency across the conversation
# In production, this would come from the user session or request ID
WORKFLOW_ID = "demo-workflow-001"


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
    return f"Issue created! #{result['issue_number']} - {result['url']}"


@tool
def charge_payment_tool(amount: int, currency: str, customer_id: str) -> str:
    """
    Charge a payment to a customer. REQUIRES APPROVAL for amounts over $100.

    Args:
        amount: Amount in cents (e.g., 1000 = $10.00)
        currency: Currency code (e.g., 'usd')
        customer_id: Customer identifier
    """
    # Require approval for charges over $100
    require_approval = amount > 10000

    if require_approval:
        return (
            f"⚠️ Payment of ${amount / 100:.2f} requires approval. "
            f"Use /approve or /deny commands to proceed."
        )

    result = asyncio.run(
        charge_payment(
            WORKFLOW_ID, amount, currency, customer_id, require_approval=False
        )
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

    graph = create_react_agent(
        model,
        tools=TOOLS,
        checkpointer=memory,
    )

    return graph


# -----------------------------------------------------------------------------
# Interactive CLI
# -----------------------------------------------------------------------------


def print_help():
    """Print available commands."""
    print("""
Commands:
  /help          - Show this help message
  /effects       - List all effects in the ledger
  /pending       - List effects waiting for approval
  /approve <key> - Approve a pending effect
  /deny <key>    - Deny a pending effect
  /reset         - Reset the workflow ID (new conversation)
  /quit          - Exit the agent

Or just type a message to chat with the agent!
""")


def handle_command(cmd: str) -> bool | str:
    """Handle slash commands. Returns True if command was handled."""
    global WORKFLOW_ID

    parts = cmd.strip().split(maxsplit=1)
    command = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else None

    if command == "/help":
        print_help()
        return True

    elif command == "/effects":
        effects = asyncio.run(list_all_effects())
        if not effects:
            print("No effects in ledger.")
        else:
            print("\n📋 Effects in ledger:")
            for e in effects:
                print(
                    f"  [{e['status']:^12}] {e['tool']} (dedup: {e['dedup_count']}) - {e['idem_key']}"
                )
        return True

    elif command == "/pending":
        pending = asyncio.run(list_pending_effects())
        if not pending:
            print("No effects pending approval.")
        else:
            print("\n⏳ Effects pending approval:")
            for e in pending:
                print(f"  {e['tool']}: {e['idem_key'][:32]}...")
        return True

    elif command == "/approve":
        if not arg:
            print("Usage: /approve <idem_key_prefix>")
            # Show pending effects
            pending = asyncio.run(list_pending_effects())
            if pending:
                print("Pending effects:")
                for e in pending:
                    print(f"  {e['idem_key'][:32]}... ({e['tool']})")
            return True

        # Find matching effect
        pending = asyncio.run(list_pending_effects())
        match = next((e for e in pending if e["idem_key"].startswith(arg)), None)
        if match:
            result = asyncio.run(approve_effect(match["idem_key"]))
            print(f"✅ Approved: {match['tool']}" if result else "❌ Failed to approve")
        else:
            print(f"No pending effect found matching: {arg}")
        return True

    elif command == "/deny":
        if not arg:
            print("Usage: /deny <idem_key_prefix>")
            return True

        pending = asyncio.run(list_pending_effects())
        match = next((e for e in pending if e["idem_key"].startswith(arg)), None)
        if match:
            result = asyncio.run(deny_effect(match["idem_key"], "Denied by user"))
            print(f"❌ Denied: {match['tool']}" if result else "❌ Failed to deny")
        else:
            print(f"No pending effect found matching: {arg}")
        return True

    elif command == "/reset":
        import uuid

        WORKFLOW_ID = f"demo-workflow-{uuid.uuid4().hex[:8]}"
        print(f"🔄 New workflow ID: {WORKFLOW_ID}")
        return True

    elif command in ("/quit", "/exit", "/q"):
        return "quit"

    return False


def main():
    """Run the interactive agent."""
    # Check for API key
    if not os.environ.get("OPENAI_API_KEY"):
        print("⚠️  OPENAI_API_KEY not set. Please set it to use the agent.")
        print("   export OPENAI_API_KEY='your-key-here'")
        return

    print("🤖 Effect Ledger Agent Demo")
    print("=" * 40)
    print(f"Workflow ID: {WORKFLOW_ID}")
    print_help()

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
                    break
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
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    main()
