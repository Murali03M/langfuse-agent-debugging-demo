"""Demo tools. Deterministic stubs so every run is reproducible.
The corpus is made-up demo data about an "AI news" week."""
import time, re

NEWS = {
    "vllm release": [
        {"url": "https://example.com/vllm-0-34", "title": "vLLM 0.34 release notes: KV cache offload, faster prefix caching"},
        {"url": "https://example.com/vllm-bench", "title": "Benchmark: vLLM 0.34 vs 0.33 throughput"},
    ],
    "langfuse": [
        {"url": "https://example.com/langfuse-otel", "title": "Langfuse SDK moves fully onto OpenTelemetry"},
    ],
    "agent eval": [
        {"url": "https://example.com/core-bench", "title": "CORE-Bench: why agent scores jump when you fix the grader"},
    ],
}
PAGES = {
    "https://example.com/vllm-0-34": "vLLM 0.34 adds CPU KV-cache offload. In the release benchmark, cached tokens rose from 433k to 672k on a 24 GB GPU. Prefix caching is now on by default.",
    "https://example.com/vllm-bench": "On Llama-3-8B at batch 64, vLLM 0.34 served 1,910 tok/s vs 1,640 tok/s on 0.33 (+16%).",
    "https://example.com/langfuse-otel": "The Langfuse Python SDK is built on OpenTelemetry. Spans, generations and tool calls nest automatically under one trace.",
    "https://example.com/core-bench": "A frontier model scored 42% on CORE-Bench; after fixing grading bugs, the same runs scored 95%.",
}
NOTES = {
    "vllm": "My note (Oct): vLLM 0.31 is the version we run. KV cache offload not supported yet.",
    "langfuse": "My note: use session_id to group a conversation, tags for filtering.",
}

def web_search(query: str, *, mode: str = "ok") -> dict:
    time.sleep(0.3)
    q = query.lower()
    if mode == "empty":                         # bug: index outage returns [] with status ok
        return {"results": []}
    hits = [r for k, v in NEWS.items() if any(w in q for w in k.split()) for r in v]
    return {"results": hits[:3]}

def fetch_page(url: str, *, mode: str = "ok") -> str:
    if mode == "timeout":
        time.sleep(2.0)
        raise TimeoutError(f"fetch_page timed out after 2.0s: {url}")
    if mode == "slow":
        time.sleep(4.0)
    else:
        time.sleep(0.2)
    body = PAGES.get(url, "404 not found")
    if mode == "full_html":                     # bug: raw HTML page with nav, scripts, comments
        filler = ("<div class='nav'>Home | News | Pricing | Docs | Blog | Careers</div>"
                  "<script>window.analytics=window.analytics||[];</script>"
                  "<p>Related: subscribe to our newsletter for weekly AI updates.</p>\n") * 60
        return f"<html><head><title>{url}</title></head><body>{filler}<article>{body}</article>{filler}</body></html>"
    return body

def calculator(expression: str) -> str:
    if not re.fullmatch(r"[0-9+\-*/(). %]+", expression):
        raise ValueError(f"unsupported expression: {expression}")
    return str(round(eval(expression), 4))

def notes_lookup(topic: str) -> str:
    t = topic.lower()
    for k, v in NOTES.items():
        if k in t:
            return v
    return "no note found"

TOOLS = {"web_search": web_search, "fetch_page": fetch_page,
         "calculator": calculator, "notes_lookup": notes_lookup}
