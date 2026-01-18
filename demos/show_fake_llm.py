#!/usr/bin/env python3
"""
Demonstrates how FakeListLLM works - this is LangChain's built-in mock for testing/demos.
"""

from langchain_core.language_models.fake import FakeListLLM
from langchain_core.messages import HumanMessage

print("=" * 60)
print("HOW FakeListLLM WORKS - Simple Example")
print("=" * 60)

responses = [
    "First response: I will analyze this problem.",
    "Second response: Based on my analysis, the answer is 42.",
    "Third response: Let me explain why...",
]

fake_llm = FakeListLLM(responses=responses)

print("\nWe created a FakeListLLM with 3 pre-scripted responses.")
print("When you 'invoke' it, it returns the next response from the list.\n")

for i in range(3):
    user_message = f"User question #{i+1}"
    print(f"User: {user_message}")
    
    response = fake_llm.invoke([HumanMessage(content=user_message)])
    print(f"LLM:  {response}")
    print()

print("=" * 60)
print("The LLM doesn't actually 'think' - it just returns")
print("the pre-scripted responses in order, regardless of input.")
print("=" * 60)
