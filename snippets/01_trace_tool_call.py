# Log every tool call as its own Langfuse "tool" observation
from langfuse import get_client
langfuse = get_client()

def run_tool(name, args, step):
    with langfuse.start_as_current_observation(as_type="tool", name=f"tool:{name}", input=args) as span:
        t0 = time.time()
        try:
            out, level, err = TOOLS[name](**args), "DEFAULT", None
        except Exception as ex:
            out, level, err = f"ERROR: {ex}", "ERROR", str(ex)   # never return "" on failure
        span.update(output=str(out)[:2000], level=level, status_message=err,
                    metadata={"step": step, "latency_ms": int((time.time() - t0) * 1000),
                              "output_chars": len(str(out))})
        return out
