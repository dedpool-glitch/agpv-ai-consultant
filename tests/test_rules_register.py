"""Every prompt rule must state its basis and appear in the rules register."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = (ROOT / "llm" / "project_rules.md").read_text(encoding="utf-8")
REGISTER = (ROOT / "docs" / "RULES.md").read_text(encoding="utf-8")


def _rule_blocks():
    body = RULES.split("Design arithmetic")[0]
    return re.findall(r"^(R\d+)\.(.*?)(?=^R\d+\.|\Z)", body, flags=re.S | re.M)


def test_every_prompt_rule_has_a_basis():
    blocks = _rule_blocks()
    assert [rid for rid, _ in blocks] == [f"R{i}" for i in range(1, 9)]
    missing = [rid for rid, text in blocks if "[basis:" not in text]
    assert not missing, f"rules without a basis: {missing}"


def test_every_prompt_rule_is_in_the_register():
    for rid, _ in _rule_blocks():
        assert re.search(rf"\|\s*{rid}\s*\|", REGISTER), f"{rid} missing from docs/RULES.md"


def test_register_rows_have_basis_and_status():
    rows = [l for l in REGISTER.splitlines() if re.match(r"^\|\s*[A-Z]+\d+\s*\|", l)]
    assert len(rows) >= 20
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert len(cells) == 6 and all(cells), f"incomplete register row: {row}"
