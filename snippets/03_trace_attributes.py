# One root span per run; session, user, tags and versions apply to every child span
from langfuse import propagate_attributes

with langfuse.start_as_current_observation(as_type="agent", name="news-agent",
                                           input={"question": q}, metadata={"config": cfg}) as root:
    with propagate_attributes(session_id=session_id, user_id=user_id,
                              tags=["scenario:loop", "failure:loop"],
                              version="news-agent-1.0",
                              metadata={"prompt_version": "v1"}):   # values must be <= 200 chars
        answer = agent_loop(q)
    root.update(output={"answer": answer, "steps": steps})
