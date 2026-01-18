#!/usr/bin/env python3
"""
Shows the LIMITATION: FakeListLLM doesn't support tool calling (bind_tools).

This is why modern agent frameworks can't use it directly.
"""

from langchain_core.language_models.fake import FakeListLLM
from langchain_core.tools import tool

print("=" * 60)
print("THE LIMITATION: FakeListLLM doesn't support tools")
print("=" * 60)

@tool
def get_weather(city: str) -> str:
    """Get the weather for a city."""
    return f"The weather in {city} is sunny."

fake_llm = FakeListLLM(responses=["I'll check the weather for you."])

print("\nTrying to bind tools to FakeListLLM...\n")

try:
    llm_with_tools = fake_llm.bind_tools([get_weather])
    print("✓ Success! LLM can now call tools.")
except AttributeError as e:
    print(f"✗ Error: {e}")
    print("\nThis is why we can't use FakeListLLM with LangGraph's")
    print("create_react_agent - it requires bind_tools() support.")

print("\n" + "=" * 60)
print("ALTERNATIVE APPROACHES:")
print("=" * 60)
print("1. Use FakeListChatModel (supports tool calling)")
print("2. Create custom mock that implements bind_tools()")
print("3. Use real LLM with OPENAI_API_KEY")
print("4. Script the agent behavior at a higher level (current demos)")
