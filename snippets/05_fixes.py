# The fixes, each one line in the agent loop
if (name, json.dumps(args, sort_keys=True)) in seen:              # (a) loop: block repeat calls
    messages.append("You already made this call. Use the earlier result or answer."); continue
TOOL_DOCS = load_and_validate_tool_docs()                          # (b) wrong tool: test tool descriptions
except Exception as ex: return f"ERROR: {ex}"                      # (c) silent error: surface it, level=ERROR
out = out[:1500]                                                   # (d) context: cap each observation
model = cfg.get("model", "haiku")  # alert if trace cost > 5x p50  # (e) cost: pin model, alert on spikes
