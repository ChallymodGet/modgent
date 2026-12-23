"""The local agent's field rules against the table the browser extension is also tested with."""
import json
from pathlib import Path

import pytest

from src.Agent.form_filler import desired_field_value, match_field_to_value

TABLE = json.loads((Path(__file__).resolve().parents[1] / "extension" / "field-cases.json").read_text(encoding="utf-8"))
DATA = TABLE["data"]


@pytest.mark.parametrize("case", TABLE["cases"], ids=[case["field"] for case in TABLE["cases"]])
def test_field_rules_match_the_shared_table(case):
    value = desired_field_value(case["field"], DATA["contact"], DATA["recurring_answers"], DATA["learned"])
    assert value == case["expect"]
    if case.get("upload"):
        assert match_field_to_value(case["field"], DATA["contact"]) == "__UPLOAD_CV__"
