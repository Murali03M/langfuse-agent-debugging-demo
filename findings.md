# Findings: debugging a demo agent from Langfuse traces

**Demo disclosure:** these traces come from a small demo agent built to show failure patterns. The LLM calls are real (Claude Haiku through the `claude -p` CLI, plus Opus for the cost scenario), so the token, cost and latency numbers are real. The tools are deterministic stubs over made-up "AI news" data, and each failure is caused by one harness or tool bug that we switched on deliberately.

Backend: Langfuse Cloud. All runs: 2026-11-26, about 9:10–9:30 PM IST. Trace ids below are from the author's project; your own runs will get new ids.
Filter in the UI by tag `demo`, or by `failure:*` / `healthy` / `replay`.

## Summary table

| Scenario | Trace | Steps (LLM calls) | Tool calls | Input tokens | Cost (USD) | Latency | Outcome |
|---|---|---|---|---|---|---|---|
| Healthy (vLLM question) | `f12175db354ac9815d422ebbf5df09e8` | 4 | 3 | 4,195 | 0.00135 | 15.8 s | Correct: +55.2% |
| Healthy (weekly summary) | `986f8f8604ef940a5119512564a1ecdb` | 6 | 5 | 7,015 | 0.00269 | 26.6 s | Correct, 3 numbers |
| (a) Tool-call loop | `915644ec175ae2d7cf13ad2a407d9d91` | 8 (max) | 8 | 6,536 | 0.00075 | 31.5 s | No answer |
| (b) Wrong tool | `f6783e3eb5b6bf6e9fc62367638b0314` | 8 | 7 | 8,439 | 0.00325 | 36.7 s | "Couldn't find it" |
| (c) Silent tool error | `2da1d40b31697137eed313d927853037` | 8 | 7 | 8,784 | 0.00296 | 41.0 s | "Could not verify", logged as success |
| (d) Context blowup | `3856040c3edd253ead96cbe980ab7d12` | 7 | 6 | **83,888** | 0.01854 | 39.1 s | Correct, but 12x the tokens |
| (e) Cost/latency spike | `dd71013272a96f155c8b0e70020317e0` | 8 | 7 | 9,314 | **0.10747** | **55.1 s** | Correct, but 40x the cost |
| Replay of (a) with fix | `1a2fd73aa025a1933a74259788bc2f0f` | 4 | 3 | 4,195 | 0.00060 | 13.6 s | Correct: +55.2% |
| Replay of (c) with fix | `147a4f89d0c01bbdd5cccbe15c3e6d98` | 5 | 4 | 5,513 | 0.00151 | 29.9 s | Honest "pages timed out", spans at ERROR |

Steps = LLM generations in the trace. Input tokens include cached prompt tokens. Cost is the CLI's reported cost, sent to Langfuse as `cost_details`. Healthy (vLLM) and the loop replay have the same token counts but different cost because of prompt-cache reads.

Sessions (each failed run and its replay share one session):
- Loop + replay: session `demo-loop-0b7a93`
- Silent error + replay: session `demo-silent_error-83b67c`

---

## (a) Tool-call loop: tag `failure:loop`
**Bug:** a history-trimming bug (`forget_history`) kept only the user question, so every tool result was dropped before the next LLM call.

**What the trace shows:**
- 8 `tool:web_search` spans in a row. 6 have the exact same query and the other 2 just reorder the words. All return the same 227-character result.
- **Input tokens per step are flat: 817, 817, 817, 817, 817, 817, 817, 817.** In a healthy run they grow every step (873 → 1,027 → 1,130 → 1,165) because results are appended. Flat input means the model never sees what it already did.
- The root span is at level WARNING with output `status: max_steps_reached` and `answer: null`.

**Fix:** keep tool results in the history, and dedupe identical (tool, args) calls in the harness (`dedupe_calls`).
**Replay result:** same question and config plus the fix gave 4 steps, 3 tools (search → fetch → calculator), 13.6 s vs 31.5 s, and the correct answer (433k → 672k = +55.2%).

## (b) Wrong tool chosen: tag `failure:wrong-tool`
**Bug:** the tool registry had the descriptions of `web_search` and `notes_lookup` swapped, so the model read `notes_lookup` as "search recent AI news on the web".

**What the trace shows:**
- Steps 1, 2, 3 and 7 call `tool:notes_lookup` with web-style queries ("vLLM v0.34.0 release announcement"). Each returns the same stale 83-character note ("vLLM 0.31 is the version we run…").
- Steps 4–6: the model gives up on search and guesses URLs (github.com/vllm-project/vllm/releases, pypi.org). `fetch_page` returns "404 not found" (13 chars) but the span is still marked `status: ok`.
- Opening the `llm:plan` generation input shows the system prompt with the swapped descriptions, which is the root cause, visible in one click.
- Cost: 8 steps / 36.7 s / $0.00325 vs 4 steps / 15.8 s / $0.00135 healthy. The model ended with "I couldn't find a source…", so the user got no answer.

**Fix:** generate tool docs from the function signatures and test them (an eval asking "which tool for X?"). Also mark a 404 as an error, not ok.

## (c) Silent tool error: tag `failure:silent-error`
**Bug:** `fetch_page` timed out (2.0 s), and the wrapper caught the exception and returned `""` with `status: ok` (`swallow_errors`). Prompt v1 also said "always give a confident, specific answer".

**What the trace shows:**
- 4 `tool:fetch_page` spans, each with **latency exactly 2,000 ms, output_chars 0, level DEFAULT, status ok**. Exact-timeout latency plus empty output is the signature of a swallowed timeout.
- About 8 s of the 41 s run was spent waiting on dead fetches, with retries of the same 2 URLs.
- The root span is level DEFAULT with status "answered", so any dashboard counting errors shows **0 errors** for this run.
- Honest note: in our run Haiku did **not** make up numbers. It said "I could not verify either part of your question." The harness still recorded a clean success, and with a weaker model or prompt, an empty tool result is exactly where a made-up answer comes from. So the bug here is in the observability, not the answer.

**Fix:** return `ERROR: <exception>` to the model and set the span `level="ERROR"` with a `status_message`. Prompt v2 also says to report failures instead of guessing.
**Replay result:** 5 steps, 29.9 s, $0.0015. Both fetch spans are now **level ERROR** with `TimeoutError: fetch_page timed out after 2.0s`, so they show up under a level=ERROR filter. The answer says the pages timed out. The tool itself is still "down" in the replay, so only the honesty and visibility were fixed, as expected.

## (d) Context blowup: tag `failure:context-blowup`
**Bug:** `fetch_page` returned the raw HTML page (nav, scripts, newsletter boilerplate, about 23,000 characters), and the harness appended the full result to the history every step.

**What the trace shows:**
- `output_chars` on the fetch spans: 22,989 / 23,026 / 22,998 (healthy: 86 / 120 / 95).
- **Input tokens per step: 815 → 951 → 10,556 → 10,638 → 10,718 → 20,313 → 29,897.** Each fetch adds a step of about 9,600 tokens.
- Total input 83,888 vs 7,015 for the healthy run of the same question (**12x**). Cost $0.0185 vs $0.0027 (6.9x), and the last LLM call took 8.3 s vs 4.9 s.
- The answer was still right, so only the token and latency charts give it away.

**Fix:** extract the article text and cap each observation (`max_obs_chars=1500`), or summarize old tool results.

## (e) Cost / latency spike: tag `failure:cost-latency-spike`
**Bug:** a config change pinned the planner to a much bigger model (`model: opus`), and `fetch_page` regressed to about 4 s per call (no cache).

**What the trace shows:**
- The generation `model` column shows `claude-opus-5-5` instead of `claude-haiku-5-5`.
- Cost per step: 0.0084, 0.0100, 0.0114, 0.0114, 0.0121, 0.0147, 0.0156, 0.0239 USD. **Total $0.1075 vs $0.0027 healthy for the same question (40x)**, with similar tokens (9,314 vs 7,015 input).
- Tool spans: 3 `fetch_page` calls at **4,000 ms** each (12 s total) vs 200 ms healthy. Trace latency is 55.1 s vs 26.6 s (2.1x).
- The answer was correct, so nothing looks wrong unless you sort traces by cost or latency.

**Fix:** pin the model in config with a test, alert when a trace costs more than 5x the p50, and cache or put timeouts on slow tools.

---

## What we log on every tool call
`tool name` (span name `tool:<name>`), `input` args, `output` (truncated to 2,000 chars), `metadata.step`, `metadata.latency_ms`, `metadata.output_chars`, `metadata.status`, `level` + `status_message` on error. On every LLM step: model, input/output tokens, cost, step, prompt_version, latency. On the trace: session_id, user_id, tags, version (agent version), metadata (scenario, prompt_version, full config on the root span), and `replay_of` for replays.

## Gotchas hit while building this (useful for the article)
- On Langfuse Cloud, the old `GET /api/public/traces` list endpoint has been removed (deprecated 2026-11-16). Read traces with `GET /api/public/v2/observations` (SDK: `langfuse.api.observations.get_many(trace_id=…)`) and group by traceId. The SDK version used was langfuse 5.2.0.
- `propagate_attributes` drops metadata values over 200 characters (we lost the replay's config this way). Put big values directly on the root span's metadata.
- The model name only comes back from the v2 API if you request `fields=…,model`.
