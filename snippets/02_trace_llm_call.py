# Log each LLM step as a "generation" with tokens + cost
with langfuse.start_as_current_observation(as_type="generation", name="llm:plan",
                                           input=prompt, metadata={"step": step}) as gen:
    r = llm(prompt)
    gen.update(output=r.text, model=r.model,
               usage_details={"input": r.input_tokens, "output": r.output_tokens},
               cost_details={"total": r.cost_usd})
