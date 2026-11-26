# Replay a failed run: same input + same config + one fix, linked to the original
from langfuse import get_client
lf = get_client()

obs = lf.api.observations.get_many(trace_id=failed_id, fields="core,basic,io,metadata").data
root = next(o for o in obs if not o.parent_observation_id)
question = json.loads(root.input)["question"]
cfg = {**root.metadata["config"], "dedupe_calls": True}          # the fix

run_agent(question, cfg,
          session_id=root.session_id,                            # shows up next to the original
          extra_tags=["replay"], extra_meta={"replay_of": failed_id})
