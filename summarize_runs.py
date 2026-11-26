"""Pull every run in runs.json (your runs) or results.json (the reference runs) back from Langfuse and print the numbers used in findings.md."""
import json, os
from dotenv import load_dotenv
load_dotenv(".env")
from trace_tools import summarize
runs = json.load(open("runs.json" if os.path.exists("runs.json") else "results.json")); out = {}
for k, r in runs.items():
    s = summarize(r["trace_id"]); s["url"] = r.get("url", ""); s["answer"] = r.get("answer"); out[k] = s
    print(k, s["url"]); print("  steps", s["steps"], "tools", s["tool_calls"], "in", s["input_tokens"], "out", s["output_tokens"],
          "cost", s["cost_usd"], "trace_lat", s["trace_latency_s"], "root", s["root_level"], "models", s["models"])
    print("  in/step", s["input_tokens_per_step"]); print("  llm_lat", s["llm_latency_s"])
    for t in s["tools"]: print("   ", t)
json.dump(out, open("trace_summaries.json", "w"), indent=2, default=str)
