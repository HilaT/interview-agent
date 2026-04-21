I'm building a personal CLI agent in Python to track my job interview process and help me decide what to practice next. I want to build it step by step — please don't write the whole thing at once. Let's go stage by stage, and wait for me to confirm each step works before moving on.

## Goal
A CLI agent powered by the Anthropic API (Claude) with tool use. I feed it interview schedules, practice outcomes, and post-interview performance. It reasons over this data to suggest what I should practice next, prioritized.

## Core principle
Tools are for data I/O only (reading from and writing to SQLite). The LLM does all the reasoning — no priority algorithms or heuristics in Python code. When I ask "what should I practice?", the agent should fetch the relevant context via tools and let Claude reason over it.

## Scope — v1 only
- No web search
- No automated practice problem fetching (I'll find problems myself on Hello Interview / LeetCode)
- No calendar integration
- No inference about what topics a company will test — I provide that manually when logging
- CLI only, no web UI
- SQLite local storage

## Schema (already designed)

```sql
CREATE TABLE interviews (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    round TEXT NOT NULL,
    date TEXT NOT NULL,
    expected_topics TEXT,       -- comma-separated, I provide
    status TEXT DEFAULT 'upcoming',   -- 'upcoming', 'done'
    outcome TEXT,               -- 'passed', 'failed', 'pending', 'withdrawn'
    notes TEXT
);

CREATE TABLE interview_topics (
    id INTEGER PRIMARY KEY,
    interview_id INTEGER REFERENCES interviews(id),
    topic_name TEXT,
    performance TEXT,           -- 'strong', 'ok', 'struggled', 'failed'
    notes TEXT
);

CREATE TABLE topics (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    category TEXT,              -- 'algorithms', 'system_design', 'java', etc.
    confidence INTEGER DEFAULT 3,  -- 1–5
    last_practiced TEXT,
    notes TEXT
);

CREATE TABLE practice_log (
    id INTEGER PRIMARY KEY,
    topic_name TEXT,
    date TEXT,
    outcome TEXT,               -- 'solid', 'ok', 'struggled'
    problem_ref TEXT,           -- e.g. 'LC 76', optional
    notes TEXT
);
```

## Six tools to expose to Claude

1. `log_interview(company, round, date, expected_topics, notes)` — create upcoming interview
2. `log_interview_outcome(interview_id, outcome, topic_performances, notes)` — mark done, record per-topic performance
3. `log_practice(topic, outcome, problem_ref, notes)` — record practice session; update topic confidence + last_practiced (auto-create topic row if it doesn't exist)
4. `get_upcoming_interviews()` — return all upcoming, sorted by date
5. `get_interview_history()` — return past interviews with per-topic performance
6. `get_practice_history(topic=None, days_back=None)` — optional filters

Note: there's no `suggest_what_to_practice` tool. When I ask for suggestions, Claude should call the `get_*` tools to gather context, then reason in natural language.

## Stack
- Python 3
- `anthropic` SDK (latest) — use model `claude-sonnet-4-5`
- `sqlite3` (stdlib)
- Standard agent loop: send messages → handle tool_use blocks → append tool_results → loop until stop_reason == "end_turn"
- Conversation history persists across turns within a session

## System prompt for the agent
Keep it focused on reasoning quality. Something like:

> "You are a job interview prep assistant. When the user asks what to practice, use the tools to gather: upcoming interviews and their expected topics, recent practice history, and per-topic performance in past interviews. Then reason over this to produce a prioritized plan. Weigh: (1) topics in upcoming interviews, weighted by how soon, (2) topics where the user recently struggled in practice or interviews, (3) topics not practiced recently (decay). Be specific — recommend sub-variants when history suggests it (e.g. 'variable-size sliding window' not just 'sliding window'). Explain your reasoning. Skip topics at confidence 5 practiced in the last 2 weeks unless directly tested soon."

## Build plan — step by step

**Step 1: Setup + schema**
- Create `db.py` with `init_db()` and a `get_conn()` helper
- I'll run it and confirm tables exist

**Step 2: Tool functions (pure Python, no LLM yet)**
- Create `tools.py` with six functions matching the tools above
- Each returns a dict or string suitable for passing back as tool_result content
- Add a quick `if __name__ == "__main__"` test block so I can verify each function works without the LLM

**Step 3: Tool schemas + agent loop**
- Create `agent.py` with:
  - JSON schema definitions for all six tools (Anthropic tool-use format)
  - A dispatcher mapping tool name → Python function
  - The main `while` loop handling tool_use blocks correctly (append assistant message before tool_results, handle multiple tool calls per response)

**Step 4: CLI wrapper + system prompt**
- Read user input in a loop
- Maintain `messages` list across turns
- Print Claude's text responses cleanly
- Handle Ctrl+C gracefully

**Step 5: Seed my current state**
- Simple helper script or CLI command to add my active topics with honest confidence ratings (sliding_window, lru_cache, hybrid_cloud, pub_sub, distributed_locks, trie, two_pointer, bitmask, etc.)

## Start with Step 1 only
Write `db.py` and the setup instructions (venv, install, env var). Wait for me to confirm it runs before moving to step 2. Don't write steps 2–5 yet.

One thing I care about: explain briefly *why* for any non-obvious choice (e.g. why `row_factory = sqlite3.Row`, why a particular schema decision). I want to learn the patterns, not just get working code.
