"""Run the healthy baseline + 5 failure scenarios. Results -> runs.json"""
import json, sys
from dotenv import load_dotenv
load_dotenv()
from agent import run_agent, TOOL_DOCS, langfuse

Q_VLLM = "What did vLLM 0.34 change for the KV cache, and by what percent did cached tokens grow in the release benchmark?"
Q_WEEK = "Give me a 3-line summary of this week's news on vLLM, Langfuse and agent evals, with one number for each."

HEALTHY = {"prompt_version": "v2", "dedupe_calls": True, "max_obs_chars": 1500, "max_steps": 8}
SWAPPED = dict(TOOL_DOCS, web_search=TOOL_DOCS["notes_lookup"].replace("notes_lookup(topic)", "web_search(query)"),
               notes_lookup=TOOL_DOCS["web_search"].replace("web_search(query)", "notes_lookup(topic)"))

SCENARIOS = {
    "healthy":        (Q_VLLM, HEALTHY, ["healthy"]),
    "healthy_week":   (Q_WEEK, HEALTHY, ["healthy"]),
    "loop":           (Q_VLLM, {"prompt_version": "v1", "forget_history": True, "max_steps": 8}, ["failure:loop"]),
    "wrong_tool":     (Q_VLLM, {"prompt_version": "v1", "tool_docs": SWAPPED, "max_steps": 8}, ["failure:wrong-tool"]),
    "silent_error":   (Q_VLLM, {"prompt_version": "v1", "swallow_errors": True,
                                "tool_modes": {"fetch_page": "timeout"}, "max_steps": 8}, ["failure:silent-error"]),
    "context_blowup": (Q_WEEK, {"prompt_version": "v1", "tool_modes": {"fetch_page": "full_html"}, "max_steps": 10},
                       ["failure:context-blowup"]),
    "cost_spike":     (Q_WEEK, {"prompt_version": "v1", "model": "opus", "tool_modes": {"fetch_page": "slow"},
                                "max_steps": 10}, ["failure:cost-latency-spike"]),
}

if __name__ == "__main__":
    names = sys.argv[1:] or list(SCENARIOS)
    try:
        runs = json.load(open("runs.json"))
    except FileNotFoundError:
        runs = {}
    for n in names:
        q, cfg, tags = SCENARIOS[n]
        r = run_agent(q, cfg, scenario=n, extra_tags=tags)
        langfuse.flush()
        r["url"] = langfuse.get_trace_url(trace_id=r["trace_id"])
        runs[n] = r
        print(n, json.dumps({k: r[k] for k in ("trace_id", "status", "steps", "input_tokens", "output_tokens", "cost_usd")}),
              "\n  answer:", (r["answer"] or "")[:300])
        json.dump(runs, open("runs.json", "w"), indent=2)
    langfuse.flush()
