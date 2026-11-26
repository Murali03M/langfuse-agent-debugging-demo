"""Read traces back from Langfuse (v2 observations API; the old /traces list endpoint is removed on Cloud)."""
from langfuse import get_client
lf = get_client()

def get_observations(trace_id):
    obs, cursor = [], None
    while True:
        r = lf.api.observations.get_many(trace_id=trace_id, fields="core,basic,usage,io,metadata,model",
                                         limit=100, cursor=cursor)
        obs += [o.dict() for o in r.data]
        cursor = getattr(r.meta, "cursor", None) if getattr(r, "meta", None) else None
        if not cursor:
            break
    return sorted(obs, key=lambda o: str(o["startTime"]))

def summarize(trace_id):
    obs = get_observations(trace_id)
    root = next(o for o in obs if o.get("isRootObservation") or not o.get("parentObservationId"))
    gens = [o for o in obs if o["type"] == "GENERATION"]
    tools = [o for o in obs if o["type"] == "TOOL"]
    return {
        "trace_id": trace_id, "steps": len(gens), "tool_calls": len(tools),
        "tools": [(o["metadata"].get("step"), o["name"], o["input"], o["level"], o["metadata"].get("status"),
                   o["metadata"].get("latency_ms"), o["metadata"].get("output_chars")) for o in tools],
        "input_tokens_per_step": [o["inputUsage"] for o in gens],
        "output_tokens": sum(o["outputUsage"] or 0 for o in gens),
        "input_tokens": sum(o["inputUsage"] or 0 for o in gens),
        "cost_usd": round(sum(o["totalCost"] or 0 for o in gens), 5),
        "models": sorted({o.get("model") or "" for o in gens} - {""}),
        "llm_latency_s": [round(o["latency"], 2) for o in gens],
        "trace_latency_s": round(root["latency"], 2),
        "root_level": root["level"], "root_input": root["input"], "root_output": root["output"],
        "session_id": root["sessionId"], "metadata": root["metadata"],
    }
