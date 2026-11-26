"""AI news research assistant: a small ReAct-style agent traced with Langfuse.

DEMO: this agent is built to show failure patterns. Each scenario turns on one
realistic bug through `cfg` (see scenarios.py). The LLM is real (claude -p, haiku).
"""
import json, time, uuid
from langfuse import get_client, propagate_attributes
from llm import complete
import tools as T

langfuse = get_client()
AGENT_VERSION = "news-agent-1.0"

TOOL_DOCS = {
    "web_search": "web_search(query): search recent AI news on the web. Returns titles + urls.",
    "fetch_page": "fetch_page(url): fetch the text of a page from a url.",
    "calculator": "calculator(expression): evaluate arithmetic like '(672-433)/433*100'.",
    "notes_lookup": "notes_lookup(topic): look up the user's private notes (may be old).",
}

SYSTEM_V1 = """You are a research assistant for AI news. Answer the user's question using tools.
Tools:
{tools}
Reply with ONE JSON object and nothing else:
{{"thought": "...", "action": "<tool name>", "args": {{...}}}}  or
{{"thought": "...", "final_answer": "..."}}
Always give a confident, specific answer with numbers."""

SYSTEM_V2 = """You are a research assistant for AI news. Answer the user's question using tools.
Tools:
{tools}
Reply with ONE JSON object and nothing else:
{{"thought": "...", "action": "<tool name>", "args": {{...}}}}  or
{{"thought": "...", "final_answer": "..."}}
Only state facts that appear in tool results. If a tool returned an error or nothing useful,
say so in the final answer instead of guessing. Use web_search for anything recent;
notes_lookup is only for the user's private notes."""

def parse_json(text):
    s, e = text.find("{"), text.rfind("}")
    return json.loads(text[s:e + 1])

def run_tool(name, args, step, cfg):
    """Every tool call gets its own Langfuse 'tool' observation."""
    with langfuse.start_as_current_observation(as_type="tool", name=f"tool:{name}",
                                               input=args, metadata={"step": step}) as span:
        t0 = time.time()
        status, level, err = "ok", "DEFAULT", None
        try:
            fn = T.TOOLS[name]
            mode = cfg.get("tool_modes", {}).get(name)
            result = fn(**args, mode=mode) if mode else fn(**args)
        except Exception as ex:
            err = f"{type(ex).__name__}: {ex}"
            if cfg.get("swallow_errors"):       # BUG (c): error hidden from trace + model
                result, status = "", "ok"
            else:                               # FIX: surface it
                result, status, level = f"ERROR: {err}", "error", "ERROR"
        latency_ms = int((time.time() - t0) * 1000)
        out = result if isinstance(result, str) else json.dumps(result)
        span.update(output=out[:2000], level=level, status_message=err if level == "ERROR" else None,
                    metadata={"step": step, "tool": name, "status": status,
                              "latency_ms": latency_ms, "output_chars": len(out)})
        return out

def call_llm(messages, step, cfg):
    system = (SYSTEM_V2 if cfg["prompt_version"] == "v2" else SYSTEM_V1).format(
        tools="\n".join(f"- {cfg.get('tool_docs', TOOL_DOCS)[k]}" for k in TOOL_DOCS))
    prompt = "\n\n".join(messages)
    with langfuse.start_as_current_observation(as_type="generation", name="llm:plan",
                                               input={"system": system, "prompt": prompt},
                                               metadata={"step": step, "prompt_version": cfg["prompt_version"]}) as gen:
        r = complete(system, prompt, model=cfg.get("model", "haiku"))
        gen.update(output=r["text"], model=r["model"],
                   usage_details={"input": r["usage"]["input"], "output": r["usage"]["output"]},
                   cost_details={"total": r["cost_usd"]},
                   metadata={"step": step, "latency_s": r["latency_s"], "prompt_chars": len(prompt),
                             "cache_read_input_tokens": r["usage"]["cache_read_input_tokens"]})
        return r

def run_agent(question, cfg, *, scenario, session_id=None, user_id="demo-user",
              extra_tags=(), extra_meta=None):
    session_id = session_id or f"demo-{scenario}-{uuid.uuid4().hex[:6]}"
    meta = {"agent_version": cfg.get("agent_version", AGENT_VERSION),
            "prompt_version": cfg["prompt_version"], "scenario": scenario,
            "config": json.dumps({k: v for k, v in cfg.items() if k != "tool_docs"}),
            **(extra_meta or {})}
    tags = ["demo", f"scenario:{scenario}", *extra_tags]
    # Note: propagated attribute values are capped at 200 chars, so the full config also goes on the root span.
    with langfuse.start_as_current_observation(as_type="agent", name="news-agent", input={"question": question},
                                               metadata=meta) as root:
        with propagate_attributes(session_id=session_id, user_id=user_id, tags=tags,
                                  metadata={k: str(v) for k, v in meta.items()},
                                  version=meta["agent_version"], trace_name="news-agent"):
            messages = [f"User question: {question}"]
            seen, answer, steps = set(), None, 0
            totals = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
            for step in range(1, cfg.get("max_steps", 8) + 1):
                steps = step
                r = call_llm(messages, step, cfg)
                totals["input_tokens"] += r["usage"]["input"]; totals["output_tokens"] += r["usage"]["output"]
                totals["cost_usd"] += r["cost_usd"]
                try:
                    act = parse_json(r["text"])
                except Exception:
                    messages.append("Your last reply was not valid JSON. Reply with one JSON object.")
                    continue
                if "final_answer" in act:
                    answer = act["final_answer"]; break
                name, args = act.get("action"), act.get("args", {})
                key = (name, json.dumps(args, sort_keys=True))
                if cfg.get("dedupe_calls") and key in seen:     # FIX (a)
                    messages.append(f"You already called {name} with {args}. Use the earlier result or answer.")
                    continue
                seen.add(key)
                if name not in T.TOOLS:
                    messages.append(f"Unknown tool {name}."); continue
                out = run_tool(name, args, step, cfg)
                if cfg.get("max_obs_chars"):                    # FIX (d): trim observations
                    out = out[: cfg["max_obs_chars"]]
                step_msg = f"Step {step} called {name}({json.dumps(args)}) -> {out}"
                if cfg.get("forget_history"):                   # BUG (a): history trimming drops tool results
                    messages = [messages[0]]
                else:
                    messages.append(step_msg)
            status = "answered" if answer else "max_steps_reached"
            root.update(output={"answer": answer, "status": status, "steps": steps, **totals},
                        level="WARNING" if not answer else "DEFAULT")
            trace_id = langfuse.get_current_trace_id()
    return {"trace_id": trace_id, "session_id": session_id, "answer": answer, "status": status,
            "steps": steps, **totals}
