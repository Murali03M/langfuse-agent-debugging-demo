"""Replay a failed trace: load it from Langfuse, re-run the same input with a fix, link the two."""
import json, os, sys
from dotenv import load_dotenv
load_dotenv()
from trace_tools import get_observations, lf
from agent import run_agent

FIXES = {"forget_history": False, "dedupe_calls": True, "swallow_errors": False,
         "max_obs_chars": 1500, "prompt_version": "v2"}

def replay(trace_id):
    obs = get_observations(trace_id)
    root = next(o for o in obs if not o.get("parentObservationId"))
    question = json.loads(root["input"])["question"]            # 1. same input
    meta = root["metadata"]
    cfg = meta["config"] if isinstance(meta["config"], dict) else json.loads(meta["config"])
    fixed = {**cfg, **FIXES, "agent_version": "news-agent-1.1"}  # 2. same config + the fix
    return run_agent(question, fixed, scenario=f"replay-{meta['scenario']}",
                     session_id=root["sessionId"],               # 3. same session = side by side in UI
                     extra_tags=["replay"], extra_meta={"replay_of": trace_id})

if __name__ == "__main__":
    src = sys.argv[1]
    r = replay(src)
    lf.flush()
    r["url"] = lf.get_trace_url(trace_id=r["trace_id"]); r["replay_of"] = src
    print(json.dumps(r, indent=2))
    runs = json.load(open("runs.json")) if os.path.exists("runs.json") else {}; runs[f"replay_{r['session_id'].split('-')[1]}"] = r
    json.dump(runs, open("runs.json", "w"), indent=2)
