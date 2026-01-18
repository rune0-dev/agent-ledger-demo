#!/usr/bin/env python3
"""
Shows how current demos work: script the AGENT BEHAVIOR, not the LLM responses.

This bypasses the need for FakeListLLM entirely.
"""

import time

print("=" * 60)
print("CURRENT DEMO APPROACH: Script Agent Behavior")
print("=" * 60)

print("\nInstead of mocking the LLM, we directly script what the agent DOES:\n")

class SimulatedAgent:
    def __init__(self, mode: str):
        self.mode = mode
        self.charges_created = 0
    
    def run_task(self, task: str):
        print(f"[AGENT] Received task: {task}")
        time.sleep(0.2)
        
        print(f"[AGENT] I'll charge the customer $10")
        time.sleep(0.2)
        
        self.call_tool("charge_customer", amount=1000, customer="cust_001")
    
    def call_tool(self, tool_name: str, **kwargs):
        print(f"[TOOL] Calling {tool_name}({kwargs})")
        
        for attempt in range(1, 4):
            try:
                time.sleep(0.1)
                
                if self.mode == "naive":
                    self.charges_created += 1
                    print(f"[EXECUTE] Creating charge... (total charges: {self.charges_created})")
                else:
                    if attempt == 1:
                        self.charges_created += 1
                        print(f"[EXECUTE] Creating charge... (total charges: {self.charges_created})")
                    else:
                        print(f"[REPLAY] Returning cached result (total charges: {self.charges_created})")
                
                raise TimeoutError("Network timeout!")
            
            except TimeoutError:
                print(f"[TIMEOUT] Attempt {attempt} failed")
                if attempt < 3:
                    print(f"[RETRY] Retrying...")

print("--- NAIVE MODE ---\n")
agent1 = SimulatedAgent(mode="naive")
agent1.run_task("Charge customer cust_001 $10")
print(f"\nResult: {agent1.charges_created} charges created\n")

print("\n--- WITH LEDGER ---\n")
agent2 = SimulatedAgent(mode="ledger")
agent2.run_task("Charge customer cust_001 $10")
print(f"\nResult: {agent2.charges_created} charges created\n")

print("=" * 60)
print("KEY INSIGHT:")
print("=" * 60)
print("The RETRY LOOP and TOOL EXECUTION are what matter for the demo.")
print("We don't need to simulate 'LLM thinking' - we just show:")
print("  - Agent decides to call a tool")
print("  - Tool execution fails/retries")
print("  - Ledger prevents duplicates")
print("=" * 60)
