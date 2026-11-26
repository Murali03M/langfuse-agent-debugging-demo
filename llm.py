"""Tiny LLM wrapper around the Claude Code CLI (`claude -p`).

Demo choice: no API key exists on this box, so we call the CLI with tools
disabled and a custom system prompt. Usage and cost come straight from the
CLI's JSON output, so token and cost numbers in Langfuse are real.
"""
import json, subprocess, time

def complete(system: str, prompt: str, model: str = "haiku") -> dict:
    t0 = time.time()
    out = subprocess.run(
        ["claude", "-p", "--model", model, "--system-prompt", system,
         "--tools", "", "--strict-mcp-config", "--no-session-persistence",
         "--setting-sources", "", "--output-format", "json"],
        input=prompt, capture_output=True, text=True, timeout=180, cwd="/tmp")
    d = json.loads(out.stdout)
    u = d["usage"]
    model_name = next(iter(d.get("modelUsage", {model: 0})))
    return {
        "text": d["result"],
        "model": model_name,
        "latency_s": round(time.time() - t0, 2),
        "usage": {
            "input": u["input_tokens"] + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
            "output": u["output_tokens"],
            "cache_read_input_tokens": u.get("cache_read_input_tokens", 0),
        },
        "cost_usd": d.get("total_cost_usd", 0.0),
    }
