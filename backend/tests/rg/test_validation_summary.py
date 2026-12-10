"""Invalid-reply diagnostics name the schema problem without leaking the reply's values."""

from __future__ import annotations

import json

import pytest
from app.rg.llm import SemanticOutput, _validation_summary
from pydantic import ValidationError

SECRET = "Patients were randomised by the Zeta-9 sealed envelope method"


def _summary(reply: str) -> str:
    with pytest.raises(ValidationError) as error:
        SemanticOutput.model_validate_json(reply)
    return _validation_summary(error.value, "stop")


def test_missing_field_reports_pattern_counts_and_key_names_only() -> None:
    result = {
        "unit": "U1",
        "verdict": "partial",
        "evidence_sids": ["s0001"],
        "missing": SECRET,
        "confidence": 0.8,
        "reason": SECRET,  # renamed field: the model wrote `reason` for `rationale`
    }
    summary = _summary(json.dumps({"results": [result, dict(result, unit="U2")]}))
    assert "missing at results.*.rationale x2" in summary
    assert "keys at results.*: confidence,evidence_sids,missing,reason,unit,verdict" in summary
    assert "finish_reason=stop" in summary
    assert SECRET not in summary and "Zeta" not in summary


def test_unparseable_reply_reports_parser_message_not_text() -> None:
    summary = _summary('{"results": [{"unit": "U1", "rationale": "' + SECRET)
    assert "json_invalid at <root>" in summary and "parser:" in summary
    assert "Zeta" not in summary and "randomised" not in summary


def test_patterns_are_capped() -> None:
    results = [{f"bad{i}": 1} for i in range(3)]
    summary = _summary(json.dumps({"results": results, "x": 1}))
    assert "more pattern(s)" in summary
    assert len(summary) < 600
