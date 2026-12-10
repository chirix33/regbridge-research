"""Read-only view of the frozen held-out evaluation tables for the demo UI.

This package only reads files that ``app.rg_eval`` already wrote under ``results/rg/``. It never
runs a model, never re-scores, and is not part of the frozen pipeline (``app/rg/``) or the frozen
scoring code (``app/rg_eval/``), so the freeze digests do not cover it.
"""
