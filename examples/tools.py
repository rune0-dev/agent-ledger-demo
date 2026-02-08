"""
Tool definitions wrapped with effect-ledger for idempotency.

Each tool uses ledger.run() to ensure:
1. Duplicate calls return cached results (no side effects repeated)
2. Audit trail of all tool executions
3. Approval flow for sensitive operations
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Callable, Coroutine

from agent_ledger import (
    Effect,
    EffectDeniedError,
    EffectLedger,
    EffectLedgerOptions,
    EffectStatus,
    LedgerHooks,
    MemoryStore,
    ToolCall,
)


def _create_memory_store() -> tuple[Any, str]:
    return MemoryStore(), "memory"


def _create_postgres_store() -> tuple[Any, str]:
    conninfo = os.environ.get("EFFECT_LEDGER_POSTGRES_DSN") or os.environ.get(
        "DATABASE_URL"
    )
    if not conninfo:
        raise RuntimeError(
            "Postgres store selected but no DSN found. Set "
            "EFFECT_LEDGER_POSTGRES_DSN or DATABASE_URL."
        )

    try:
        from agent_ledger.stores.postgres import PostgresStore, SCHEMA_SQL
        from psycopg_pool import AsyncConnectionPool
    except ImportError as exc:
        raise RuntimeError(
            "Postgres store requires optional dependencies. Install with:\n"
            "  pip install -e '.[postgres]'"
        ) from exc

    async def _setup_store() -> Any:
        pool = AsyncConnectionPool(conninfo=conninfo, open=False)
        await pool.open()

        try:
            async with pool.connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT EXISTS ("
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = 'effects'"
                        ")"
                    )
                    table_exists = bool((await cur.fetchone())[0])
                    required = {
                        "id",
                        "idem_key",
                        "workflow_id",
                        "call_id",
                        "tool",
                        "status",
                        "args_canonical",
                        "resource_id_canonical",
                        "result",
                        "error",
                        "dedup_count",
                        "created_at",
                        "updated_at",
                        "completed_at",
                    }

                    if table_exists:
                        await cur.execute(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = %s",
                            ("effects",),
                        )
                        rows = await cur.fetchall()
                        existing = {row[0] for row in rows}
                        missing = sorted(required - existing)
                        if missing:
                            raise RuntimeError(
                                "Existing 'effects' table is incompatible with "
                                "agent-ledger schema. Missing columns: "
                                f"{', '.join(missing)}. "
                                "Use a clean database, or drop/migrate the "
                                "existing table."
                            )

                await conn.execute(SCHEMA_SQL)

                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = %s",
                        ("effects",),
                    )
                    rows = await cur.fetchall()

            existing = {row[0] for row in rows}
            missing = sorted(required - existing)
            if missing:
                await pool.close()
                raise RuntimeError(
                    "Existing 'effects' table is incompatible with agent-ledger "
                    "schema. Missing columns: "
                    f"{', '.join(missing)}. "
                    "Use a clean database, or drop/migrate the existing table."
                )

            return PostgresStore(pool=pool)
        except Exception:
            await pool.close()
            raise

    try:
        store = asyncio.run(_setup_store())
    except RuntimeError as exc:
        if "running event loop" in str(exc):
            raise RuntimeError(
                "Unable to initialize Postgres store while an event loop is already "
                "running. Import this module before starting the loop, or use "
                "EFFECT_LEDGER_STORE=memory."
            ) from exc
        raise

    return store, "postgres"


def _build_store() -> tuple[Any, str]:
    backend = os.environ.get("EFFECT_LEDGER_STORE", "memory").strip().lower()
    if backend in {"", "memory"}:
        return _create_memory_store()
    if backend == "postgres":
        return _create_postgres_store()
    raise RuntimeError(
        f"Unsupported EFFECT_LEDGER_STORE='{backend}'. "
        "Use 'memory' or 'postgres'."
    )


# Global ledger instance (in production, inject this)
_store, _store_backend = _build_store()
_ledger = EffectLedger(EffectLedgerOptions(store=_store))


def get_ledger() -> EffectLedger:
    """Get the global ledger instance."""
    return _ledger


def get_store() -> Any:
    """Get the global store instance (for inspection)."""
    return _store


def get_store_backend() -> str:
    """Get the configured store backend."""
    return _store_backend


async def _run_with_cli_visibility(
    call: ToolCall,
    handler: Callable[[Effect], Coroutine[Any, Any, dict]],
    hooks: LedgerHooks | None = None,
) -> dict:
    """Run a tool call and print whether it executed or replayed from ledger."""
    executed = False

    async def wrapped_handler(effect: Effect) -> dict:
        nonlocal executed
        executed = True
        return await handler(effect)

    result = await _ledger.run(
        call,
        handler=wrapped_handler,
        hooks=hooks,
    )

    marker = "✅ [LEDGER EXECUTED]" if executed else "♻️ [LEDGER DEDUP HIT]"
    idem_key = _ledger.idem_key(call)[:16]
    action = "executed side effect" if executed else "replayed cached result"
    print(f"\n  {marker} {call.tool} ({idem_key}...) -> {action}")

    if isinstance(result, dict):
        result["_ledger_status"] = "executed" if executed else "deduped"

    return result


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

    return await _run_with_cli_visibility(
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

    return await _run_with_cli_visibility(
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

    call = ToolCall(
        workflow_id=workflow_id,
        tool="stripe.charges.create",
        args={"amount": amount, "currency": currency, "customer_id": customer_id},
    )

    hooks = None
    if require_approval:

        async def on_approval_required_callback(effect: Effect) -> None:
            prefix = effect.idem_key[:16]
            persisted = await _ledger.find_by_idem_key(effect.idem_key)
            persisted_status = persisted.status.value if persisted else "missing"
            print(
                "\n"
                f"  ⏸️ [APPROVAL REQUIRED] Charge ${amount / 100:.2f} "
                f"{currency.upper()} for {customer_id}"
            )
            print(
                f"     🧾 [LEDGER EFFECT CREATED] {prefix}... status={persisted_status}"
            )
            while True:
                decision = input("     Approve payment now? [y/n]: ").strip().lower()
                if decision in {"y", "yes"}:
                    approved = await _ledger.approve(effect.idem_key)
                    print("     ✅ Approved" if approved else "     ❌ Approval failed")
                    return

                if decision in {"n", "no"}:
                    denied = await _ledger.deny(
                        effect.idem_key, "Denied in CLI approval prompt"
                    )

                    print("     ❌ Denied" if denied else "     ❌ Deny failed")
                    return

                print("     Please enter 'y' or 'n'.")

        hooks = LedgerHooks(
            requires_approval=lambda _: True,
            on_approval_required=on_approval_required_callback,
        )

    try:
        return await _run_with_cli_visibility(
            call,
            handler=handler,
            hooks=hooks,
        )

    except EffectDeniedError as exc:
        print(f"  ❌ [LEDGER DENIED] stripe.charges.create ({exc.idem_key[:16]}...)")
        return {
            "status": "denied",
            "idem_key": exc.idem_key,
            "reason": exc.reason or "Denied",
        }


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
