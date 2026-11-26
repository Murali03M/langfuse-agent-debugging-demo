"""List demo traces in the project (root observations = one row per trace)."""
from dotenv import load_dotenv
load_dotenv(".env")
from langfuse import get_client
lf = get_client()
r = lf.api.observations.get_many(is_root_observation=True, name="news-agent",
                                 fields="core,basic,usage,metadata", limit=50)
for o in r.data:
    m = o.metadata or {}
    print(o.trace_id, m.get("scenario"), m.get("replay_of", ""), o.session_id, round(o.latency or 0, 1), "s")
