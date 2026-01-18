from __future__ import annotations

import time
from typing import Any

from agent_ledger import (
    Effect,
    EffectLedger,
    EffectLedgerOptions,
    MemoryStore,
    ToolCall,
)

from demos.fake_api import FlakyPaymentAPI, DB_PATH


class PaymentAgent:
    def __init__(self):
        self.api = FlakyPaymentAPI(db_path=DB_PATH, fail_rate=0.8)

    def reset_state(self) -> None:
        self.api.reset()

    def get_charge_count(self) -> int:
        return self.api.get_charge_count()

    async def charge_customer_naive(
        self,
        amount: int,
        customer_id: str,
        max_retries: int = 5,
    ) -> dict[str, Any]:
        for attempt in range(1, max_retries + 1):
            try:
                result = self.api.create_charge(
                    amount=amount,
                    customer_id=customer_id,
                    idempotency_key=None,
                )
                return {
                    "charge_id": result.charge_id,
                    "amount": result.amount,
                    "customer_id": result.customer_id,
                }
            except TimeoutError:
                if attempt >= max_retries:
                    raise
                continue

        raise RuntimeError("Max retries exceeded")

    async def charge_customer_with_ledger(
        self,
        amount: int,
        customer_id: str,
        workflow_id: str = "demo",
        max_retries: int = 5,
    ) -> dict[str, Any]:
        store = MemoryStore()
        ledger = EffectLedger(EffectLedgerOptions(store=store))

        idem_key = f"order_{int(time.time())}"

        async def charge_handler(effect: Effect) -> dict:
            result = self.api.create_charge(
                amount=amount,
                customer_id=customer_id,
                idempotency_key=idem_key,
            )
            return {
                "charge_id": result.charge_id,
                "amount": result.amount,
                "customer_id": result.customer_id,
            }

        for attempt in range(1, max_retries + 1):
            try:
                result = await ledger.run(
                    ToolCall(
                        workflow_id=workflow_id,
                        tool="stripe.charges.create",
                        args={"amount": amount, "customer_id": customer_id},
                    ),
                    handler=charge_handler,
                )
                return result
            except TimeoutError:
                if attempt >= max_retries:
                    raise
                continue

        raise RuntimeError("Max retries exceeded")
