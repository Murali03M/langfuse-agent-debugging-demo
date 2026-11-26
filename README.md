# Debugging AI agents from traces with Langfuse

A small AI news research agent that I **broke 5 ways on purpose** to show what each failure looks like in a [Langfuse](https://langfuse.com) trace, and how to replay a failed run with a fix.

- **Real LLM:** every token, cost and latency number comes from real model calls.
- **Stubbed tools:** `web_search`, `fetch_page`, `calculator` and `notes_lookup` are deterministic stubs over made-up data, so every run can be repeated.
- **One bug per scenario:** each failure comes from a single bug that you switch on in the config.

![Langfuse traces list](docs/images/image1.png)

## The 5 failures (plus a healthy baseline)

| Scenario | Bug switched on | What the trace shows | Fix |
|---|---|---|---|
| `loop` | History trimming drops tool results | 8 `web_search` calls (6 exact repeats). Input tokens **flat at 817** every step. Ends with `max_steps_reached` | Keep the history and dedupe repeated `(tool, args)` calls |
| `wrong_tool` | Tool descriptions swapped in the registry | `notes_lookup` called with web-style queries. 404s still logged as `ok` | Generate tool docs from signatures, test them, treat a 404 as an error |
| `silent_error` | Timeout caught, `""` returned with status ok | 4 `fetch_page` spans at **exactly 2,000 ms, 0 chars, status ok**. The run is logged as answered with 0 errors | Return `ERROR: ...` and set span `level="ERROR"` |
| `context_blowup` | `fetch_page` returns raw HTML (~23k chars) | Input tokens per step: 815 → 951 → 10,556 → 10,638 → 10,718 → 20,313 → **29,897** | Extract the text, cap each tool output (1,500 chars) |
| `cost_spike` | Planner pinned to a big model, slow tool | Generation model shows Opus. `fetch_page` takes 4,000 ms. **40x the cost** | Pin and test the model, alert on cost, add caching and timeouts |

## Results from my runs

| Run | Steps | Tool calls | Input tokens | Cost (USD) | Latency | Outcome |
|---|---|---|---|---|---|---|
| Healthy (vLLM question) | 4 | 3 | 4,195 | 0.00135 | 15.8 s | Correct (+55.2%) |
| Healthy (weekly summary) | 6 | 5 | 7,015 | 0.00269 | 26.6 s | Correct |
| Loop | 8 (max) | 8 | 6,536 | 0.00075 | 31.5 s | No answer |
| Wrong tool | 8 | 7 | 8,439 | 0.00325 | 36.7 s | "Couldn't find it" |
| Silent error | 8 | 7 | 8,784 | 0.00296 | 41.0 s | "Could not verify", logged as success |
| Context blowup | 7 | 6 | 83,888 | 0.01854 | 39.1 s | Correct, 12x the tokens |
| Cost spike | 8 | 7 | 9,314 | 0.10747 | 55.1 s | Correct, 40x the cost |
| **Replay of loop, with fix** | 4 | 3 | 4,195 | 0.00060 | 13.6 s | Correct (+55.2%) |
| **Replay of silent error, with fix** | 5 | 4 | 5,513 | 0.00151 | 29.9 s | Honest "pages timed out", spans at ERROR |

See [findings.md](findings.md) for the full write-up of each scenario: what in the trace gives the bug away, and the fix. The raw numbers are in [results.json](results.json).

## Setup

You need Python 3.10+ and a Langfuse project (the free Cloud tier works, and so does self-hosting).

```bash
git clone https://github.com/Murali03M/langfuse-agent-debugging-demo
cd langfuse-agent-debugging-demo
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
cp .env.example .env   # then paste your Langfuse keys (Settings -> API Keys)
```

### LLM backend

`llm.py` calls the [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI in print mode (`claude -p`) with its tools turned off and a custom system prompt. It reads the token usage and cost from the CLI's JSON output. You need `claude` installed and signed in.

To use an API instead, replace `complete()` in `llm.py`. It only has to return `text`, `model`, `latency_s`, `usage` (`input`, `output`, `cache_read_input_tokens`) and `cost_usd`. For example, with the Anthropic SDK:

```python
import anthropic, time
client = anthropic.Anthropic()

def complete(system, prompt, model="claude-haiku-4-5"):
    t0 = time.time()
    r = client.messages.create(model=model, max_tokens=1024, system=system,
                               messages=[{"role": "user", "content": prompt}])
    return {"text": r.content[0].text, "model": r.model, "latency_s": round(time.time() - t0, 2),
            "usage": {"input": r.usage.input_tokens, "output": r.usage.output_tokens,
                      "cache_read_input_tokens": 0},
            "cost_usd": 0.0}  # or compute from your price table / let Langfuse infer it
```

The `cost_spike` scenario uses the model name `opus`, which is a CLI alias. Change it to a full model id if you use an API.

## Run

```bash
./venv/bin/python scenarios.py                    # all scenarios
./venv/bin/python scenarios.py healthy loop       # or pick some
./venv/bin/python replay.py <failed_trace_id>     # re-run a failed trace with the fixes, linked to the original
./venv/bin/python list_traces.py                  # confirm traces landed
./venv/bin/python summarize_runs.py               # pull per-step numbers back from Langfuse
```

Scenario names: `healthy`, `healthy_week`, `loop`, `wrong_tool`, `silent_error`, `context_blowup`, `cost_spike`. Your runs are saved to `runs.json`, which git ignores, with a trace URL for each. In the Langfuse UI, filter by the tag `demo`, `failure:*`, `healthy` or `replay`.

A full run costs roughly $0.15 with Haiku. Almost all of that is the Opus `cost_spike` scenario.

## What gets logged

- **Every tool call** (`as_type="tool"`): name, input args, output (truncated to 2,000 chars), `step`, `latency_ms`, `output_chars`, `status`, and `level` plus `status_message` on error.
- **Every LLM step** (`as_type="generation"`): model, input and output tokens, cost, step, prompt version and latency.
- **Every run** (root `agent` span plus `propagate_attributes`): `session_id`, `user_id`, tags, agent version, prompt version and the full config. Replays also get `replay_of`.

Short, copy-paste versions are in [snippets/](snippets/).

## Replay

`replay.py` does four things:

1. Loads the failed trace through the Langfuse API.
2. Reads the original question and config from the root span.
3. Re-runs the agent with the fixes applied, in the **same session**, tagged `replay`, with `replay_of=<original trace id>`.
4. Saves the run, so the original and the fix sit side by side in the session view.

![Replay of the loop run](docs/images/image7.png)

## Screenshots

| | |
|---|---|
| Healthy run ![healthy](docs/images/image2.png) | Loop: 8 searches, flat input tokens ![loop](docs/images/image3.png) |
| Silent error: 2.00 s, empty output ![silent error](docs/images/image4.png) | Context blowup: raw HTML in the prompt ![context](docs/images/image5.png) |
| Cost spike: Opus and 4 s fetches ![cost](docs/images/image6.png) | Replay with the fix ![replay](docs/images/image7.png) |

## Gotchas I hit (langfuse 5.2.0)

- **Trace endpoint removed:** on Langfuse Cloud, `GET /api/public/traces` has been removed. Read data through the v2 observations API (`langfuse.api.observations.get_many(trace_id=...)`) and group by trace id.
- **Model field:** the model name only comes back if you request `fields=...,model`.
- **200-character limit:** `propagate_attributes` drops metadata values over 200 characters, so the full config also goes on the root span's metadata.

## Files

| File | Purpose |
|---|---|
| `agent.py` | ReAct-style agent loop with Langfuse tracing and bug/fix switches |
| `tools.py` | Stub tools and their failure modes |
| `llm.py` | LLM wrapper (`claude -p`) |
| `scenarios.py` | Runs the scenarios |
| `replay.py` | Replays a failed trace with fixes |
| `trace_tools.py` | Reads traces back via the v2 observations API |
| `list_traces.py`, `summarize_runs.py` | Verification and per-step numbers |
| `findings.md` | Write-up of each scenario |
| `results.json` | Reference numbers from my runs |
| `snippets/` | Short code snippets |

## License

MIT. See [LICENSE](LICENSE).
