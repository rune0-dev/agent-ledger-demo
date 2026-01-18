#!/usr/bin/env python3
"""
Example showing what a LangGraph-based demo with mocked LLM would look like.

This demonstrates the STRUCTURE without running it (to show the pattern).
"""

from langchain_core.language_models.fake import FakeListLLM
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from agent_ledger import EffectLedger, EffectLedgerOptions, MemoryStore, ToolCall, Effect
from demos.fake_api import FlakyPaymentAPI


api = FlakyPaymentAPI()


@tool
def charge_customer(amount: int, customer_id: str) -> str:
    """Charge a customer's payment method."""
    # WITHOUT agent-ledger (naive - creates duplicates on retry)
    result = api.create_charge(amount, customer_id, idempotency_key=None)
    return f"Charged ${amount/100:.2f}. Charge ID: {result.charge_id}"


@tool  
async def charge_customer_safe(amount: int, customer_id: str) -> str:
    """Charge a customer with agent-ledger protection."""
    ledger = EffectLedger(EffectLedgerOptions(store=MemoryStore()))
    
    async def handler(effect: Effect) -> dict:
        result = api.create_charge(amount, customer_id, idempotency_key=effect.idem_key)
        return {"charge_id": result.charge_id, "amount": result.amount}
    
    result = await ledger.run(
        ToolCall(
            workflow_id="demo",
            tool="charge",
            args={"amount": amount, "customer_id": customer_id},
        ),
        handler=handler,
    )
    return f"Charged ${result['amount']/100:.2f}. Charge ID: {result['charge_id']}"


# ==============================================================================
# THE KEY PART: Mock LLM with scripted responses
# ==============================================================================

mock_llm = FakeListLLM(responses=[
    # First, the LLM "decides" to charge the customer
    "I'll charge the customer $10 now using the charge_customer tool.",
    
    # After tool execution (which might fail/retry internally), LLM sees the result
    "The payment was processed successfully. Task complete.",
])


# ==============================================================================
# Create the agent - SAME structure as real LLM, just swap the model
# ==============================================================================

def create_demo_agent(use_safe_tool: bool = False):
    """
    This is what the actual demo would use.
    
    Args:
        use_safe_tool: If True, uses charge_customer_safe (with ledger)
                      If False, uses charge_customer (naive, creates duplicates)
    """
    tools = [charge_customer_safe] if use_safe_tool else [charge_customer]
    
    # Real mode: ChatOpenAI(model="gpt-4")
    # Mock mode: FakeListLLM(responses=[...])
    agent = create_react_agent(mock_llm, tools)
    
    return agent


# ==============================================================================
# What the visual demo would show:
# ==============================================================================
"""
TERMINAL OUTPUT (mock mode):

┌─────────────────────────────────────────┐
│ DEMO: Retry Storm (NAIVE mode)         │
├─────────────────────────────────────────┤
│ [AGENT] I'll charge the customer...    │
│ [TOOL]  charge_customer(1000, cust_001)│
│ [TIMEOUT] Connection lost!             │  ← Flaky API fails after creating charge
│ [RETRY] Attempting again... (2/5)      │
│ [TOOL]  charge_customer(1000, cust_001)│  ← Creates DUPLICATE charge
│ [TIMEOUT] Connection lost!             │
│ [RETRY] Attempting again... (3/5)      │
│ [TOOL]  charge_customer(1000, cust_001)│  ← Creates ANOTHER duplicate
│ [SUCCESS] Charge ID: ch_001234         │
│                                         │
│ RESULT: 3 charges created ❌           │
└─────────────────────────────────────────┘

vs.

┌─────────────────────────────────────────┐
│ DEMO: Retry Storm (WITH LEDGER)        │
├─────────────────────────────────────────┤
│ [AGENT] I'll charge the customer...    │
│ [TOOL]  charge_customer_safe(1000, ..) │
│ [LEDGER] Executing with key=abc123...  │
│ [TIMEOUT] Connection lost!             │
│ [RETRY] Attempting again... (2/5)      │
│ [LEDGER] Replaying cached result ♻️    │  ← Ledger returns cached result
│ [SUCCESS] Charge ID: ch_001234         │
│                                         │
│ RESULT: 1 charge created ✅            │
└─────────────────────────────────────────┘
"""


if __name__ == "__main__":
    print("This is a STRUCTURE EXAMPLE showing how the demo would work.")
    print("The mock LLM provides scripted responses, but the agent framework")
    print("and tool execution (including retries) are 100% real.")
