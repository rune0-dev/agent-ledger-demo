"""
Tool definitions wrapped with effect-ledger for idempotency.

Each tool uses ledger.run() to ensure:
1. Duplicate calls return cached results (no side effects repeated)
2. Audit trail of all tool executions
3. Approval flow for sensitive operations
"""

from __future__ import annotations

from agent_ledger import (
    Effect,
    EffectLedger,
    EffectLedgerOptions,
    EffectStatus,
    MemoryStore,
    RunOptions,
    ToolCall,
)

# Global ledger instance (in production, inject this)
_store = MemoryStore()
_ledger = EffectLedger(EffectLedgerOptions(store=_store))


def get_ledger() -> EffectLedger:
    """Get the global ledger instance."""
    return _ledger


def get_store() -> MemoryStore:
    """Get the global store instance (for inspection)."""
    return _store


# -----------------------------------------------------------------------------
# Tool Implementations (the actual side effects)
# -----------------------------------------------------------------------------


async def _send_email_impl(to: str, subject: str, body: str) -> dict:
    """Simulate sending an email."""
    print(f"  📧 [EMAIL API] Sending to {to}: {subject}")
    # In reality: await email_client.send(to, subject, body)
    return {
        "message_id": f"msg_{hash((to, subject)) % 10000}",
        "to": to,
        "subject": subject,
        "status": "sent",
    }


async def _create_github_issue_impl(
    owner: str, repo: str, title: str, body: str
) -> dict:
    """Simulate creating a GitHub issue."""
    print(f"  🐙 [GITHUB API] Creating issue in {owner}/{repo}: {title}")
    # In reality: await github_client.create_issue(owner, repo, title, body)
    return {
        "issue_number": hash((owner, repo, title)) % 1000,
        "owner": owner,
        "repo": repo,
        "title": title,
        "url": f"https://github.com/{owner}/{repo}/issues/{hash((owner, repo, title)) % 1000}",
    }


async def _charge_payment_impl(amount: int, currency: str, customer_id: str) -> dict:
    """Simulate charging a payment."""
    print(f"  💳 [STRIPE API] Charging {customer_id}: {amount} {currency}")
    # In reality: await stripe.charges.create(amount=amount, currency=currency, customer=customer_id)
    return {
        "charge_id": f"ch_{hash((amount, customer_id)) % 100000}",
        "amount": amount,
        "currency": currency,
        "customer_id": customer_id,
        "status": "succeeded",
    }


# -----------------------------------------------------------------------------
# Idempotent Tool Wrappers (what the agent calls)
# -----------------------------------------------------------------------------


async def send_email(workflow_id: str, to: str, subject: str, body: str) -> dict:
    """
    Send an email with idempotency.

    Same (workflow_id, to, subject, body) = same result, no duplicate email.
    """

    async def handler(effect: Effect) -> dict:
        return await _send_email_impl(to, subject, body)

    return await _ledger.run(
        ToolCall(
            workflow_id=workflow_id,
            tool="email.send",
            args={"to": to, "subject": subject, "body": body},
        ),
        handler=handler,
    )


async def create_github_issue(
    workflow_id: str, owner: str, repo: str, title: str, body: str
) -> dict:
    """
    Create a GitHub issue with idempotency.

    Uses idempotency_keys to dedupe by (owner, repo, title) only,
    so updating the body won't create a duplicate issue.
    """

    async def handler(effect: Effect) -> dict:
        return await _create_github_issue_impl(owner, repo, title, body)

    return await _ledger.run(
        ToolCall(
            workflow_id=workflow_id,
            tool="github.issues.create",
            args={"owner": owner, "repo": repo, "title": title, "body": body},
            idempotency_keys=[
                "owner",
                "repo",
                "title",
            ],  # Body changes don't create new issue
        ),
        handler=handler,
    )


async def charge_payment(
    workflow_id: str,
    amount: int,
    currency: str,
    customer_id: str,
    require_approval: bool = True,
) -> dict:
    """
    Charge a payment with idempotency and optional approval.

    When require_approval=True, the effect will pause in REQUIRES_APPROVAL
    status until explicitly approved via the ledger.
    """

    async def handler(effect: Effect) -> dict:
        return await _charge_payment_impl(amount, currency, customer_id)

    return await _ledger.run(
        ToolCall(
            workflow_id=workflow_id,
            tool="stripe.charges.create",
            args={"amount": amount, "currency": currency, "customer_id": customer_id},
        ),
        handler=handler,
        run_options=RunOptions(requires_approval=require_approval),
    )


# -----------------------------------------------------------------------------
# Approval helpers
# -----------------------------------------------------------------------------


async def approve_effect(idem_key: str) -> bool:
    """Approve a pending effect."""
    return await _ledger.approve(idem_key)


async def deny_effect(idem_key: str, reason: str | None = None) -> bool:
    """Deny a pending effect."""
    return await _ledger.deny(idem_key, reason)


async def list_pending_effects() -> list:
    """List all effects waiting for approval."""
    effects = await _store.list_effects()
    return [
        {
            "idem_key": e.idem_key,
            "tool": e.tool,
            "args": e.args_canonical,
            "status": e.status.value,
        }
        for e in effects
        if e.status == EffectStatus.REQUIRES_APPROVAL
    ]


async def list_all_effects() -> list:
    """List all effects in the ledger."""
    effects = await _store.list_effects()
    return [
        {
            "idem_key": e.idem_key[:16] + "...",
            "tool": e.tool,
            "status": e.status.value,
            "dedup_count": e.dedup_count,
        }
        for e in effects
    ]
