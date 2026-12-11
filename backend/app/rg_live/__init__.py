"""Live analysis with a user-selected model (``/api/v2/rg/live/*``).

A thin layer over the frozen pipeline in ``app.rg``: it never changes the pipeline, prompts, rules
or standards data. Each live run uses the same model profile, prompts and caps as the evaluation
runs reported in the paper (``app.rg_eval.systems.regbridge.structured_model_for``).
"""
