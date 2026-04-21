"""
Agent loop: tool schemas, dispatcher, and the main conversation loop.
"""

import json
import os
import anthropic
from tools import (
    log_interview,
    log_interview_outcome,
    log_practice,
    get_upcoming_interviews,
    get_interview_history,
    get_practice_history,
)

# ---------------------------------------------------------------------------
# Tool schemas (Anthropic tool-use format)
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "log_interview",
        "description": "Create a new upcoming interview record.",
        "input_schema": {
            "type": "object",
            "properties": {
                "company":          {"type": "string", "description": "Company name"},
                "round":            {"type": "string", "description": "e.g. 'Phone Screen', 'Onsite 1'"},
                "date":             {"type": "string", "description": "ISO date, e.g. '2026-05-01'"},
                "expected_topics":  {"type": "string", "description": "Comma-separated topics the user expects to be tested on"},
                "notes":            {"type": "string", "description": "Any extra context"},
            },
            "required": ["company", "round", "date"],
        },
    },
    {
        "name": "log_interview_outcome",
        "description": "Mark an interview as done and record per-topic performance.",
        "input_schema": {
            "type": "object",
            "properties": {
                "interview_id": {"type": "integer", "description": "ID returned when the interview was created"},
                "outcome":      {"type": "string", "enum": ["passed", "failed", "pending", "withdrawn"]},
                "topic_performances": {
                    "type": "array",
                    "description": "Per-topic performance breakdown",
                    "items": {
                        "type": "object",
                        "properties": {
                            "topic_name":   {"type": "string"},
                            "performance":  {"type": "string", "enum": ["strong", "ok", "struggled", "failed"]},
                            "notes":        {"type": "string"},
                        },
                        "required": ["topic_name", "performance"],
                    },
                },
                "notes": {"type": "string"},
            },
            "required": ["interview_id", "outcome", "topic_performances"],
        },
    },
    {
        "name": "log_practice",
        "description": "Record a practice session. Auto-creates the topic row if needed and updates confidence.",
        "input_schema": {
            "type": "object",
            "properties": {
                "topic":       {"type": "string", "description": "Topic name, e.g. 'sliding_window'"},
                "outcome":     {"type": "string", "enum": ["solid", "ok", "struggled"]},
                "problem_ref": {"type": "string", "description": "Optional problem reference, e.g. 'LC 76'"},
                "notes":       {"type": "string"},
            },
            "required": ["topic", "outcome"],
        },
    },
    {
        "name": "get_upcoming_interviews",
        "description": "Return all upcoming interviews sorted by date (soonest first).",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "get_interview_history",
        "description": "Return past interviews with per-topic performance nested in each record.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "get_practice_history",
        "description": (
            "Return practice log entries with topic confidence metadata. "
            "Both filters are optional."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "topic":     {"type": "string", "description": "Filter to a single topic"},
                "days_back": {"type": "integer", "description": "Only return entries from the last N days"},
            },
            "required": [],
        },
    },
]

# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

def dispatch(tool_name: str, tool_input: dict):
    """Call the right Python function and return a JSON-serialisable result."""
    if tool_name == "log_interview":
        return log_interview(**tool_input)
    elif tool_name == "log_interview_outcome":
        return log_interview_outcome(**tool_input)
    elif tool_name == "log_practice":
        return log_practice(**tool_input)
    elif tool_name == "get_upcoming_interviews":
        return get_upcoming_interviews()
    elif tool_name == "get_interview_history":
        return get_interview_history()
    elif tool_name == "get_practice_history":
        return get_practice_history(**tool_input)
    else:
        return {"error": f"Unknown tool: {tool_name}"}

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a job interview prep assistant. When the user asks what to practice, \
use the tools to gather: upcoming interviews and their expected topics, recent \
practice history, and per-topic performance in past interviews. Then reason \
over this to produce a prioritized plan.

Weigh:
1. Topics in upcoming interviews, weighted by how soon the interview is.
2. Topics where the user recently struggled in practice or interviews.
3. Topics not practiced recently (confidence decays with time).

Be specific — recommend sub-variants when history suggests it \
(e.g. 'variable-size sliding window' not just 'sliding window'). \
Explain your reasoning. Skip topics at confidence 5 practiced in the \
last 2 weeks unless directly tested soon.
"""

# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

def run():
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    messages = []  # persists across turns within the session

    print("Interview Agent ready. Type your message (Ctrl+C to quit).\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye.")
            break

        if not user_input:
            continue

        messages.append({"role": "user", "content": user_input})

        # Inner loop: keep going until Claude stops calling tools
        while True:
            response = client.messages.create(
                model="claude-sonnet-4-5",
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=messages,
            )

            # Append the full assistant message before handling tool calls.
            # This is required by the API: tool_result must follow the
            # assistant message that contained the tool_use block.
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                # Print any text blocks
                for block in response.content:
                    if hasattr(block, "text"):
                        print(f"\nAgent: {block.text}\n")
                break

            if response.stop_reason == "tool_use":
                # Handle every tool call in this response (there can be several)
                tool_results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue

                    print(f"  [tool] {block.name}({json.dumps(block.input)})")
                    result = dispatch(block.name, block.input)

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result),
                    })

                # Append all results as a single user turn.
                # Guard: if somehow no tool_use blocks were found, don't send
                # an empty content list — that causes a 400 from the API.
                if not tool_results:
                    break
                messages.append({"role": "user", "content": tool_results})
                # Loop back → Claude sees the results and either calls more tools
                # or produces a final answer.
                continue

            # Unexpected stop reason
            print(f"[warn] Unexpected stop_reason: {response.stop_reason}")
            break


if __name__ == "__main__":
    run()
