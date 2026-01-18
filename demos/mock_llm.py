from __future__ import annotations

from typing import Any, Iterator, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableConfig


class MockChatModel(BaseChatModel):
    script: list[dict[str, Any]]
    current_step: int = 0

    @property
    def _llm_type(self) -> str:
        return "mock"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.current_step >= len(self.script):
            response = AIMessage(content="Task complete.")
        else:
            step = self.script[self.current_step]
            self.current_step += 1

            if "tool_calls" in step:
                response = AIMessage(
                    content=step.get("content", ""),
                    tool_calls=step["tool_calls"],
                )
            else:
                response = AIMessage(content=step["content"])

        return ChatResult(generations=[ChatGeneration(message=response)])

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"script_length": len(self.script)}


def create_retry_storm_script() -> list[dict[str, Any]]:
    return [
        {
            "content": "I'll charge the customer $10 now.",
            "tool_calls": [
                {
                    "name": "charge_customer",
                    "args": {"amount": 1000, "customer_id": "cust_demo"},
                    "id": "call_1",
                }
            ],
        },
    ]


def create_approval_script() -> list[dict[str, Any]]:
    return [
        {
            "content": "I need to refund 5 orders totaling $500.",
            "tool_calls": [
                {
                    "name": "refund_orders",
                    "args": {"amount": 50000, "order_count": 5},
                    "id": "call_1",
                }
            ],
        },
    ]
