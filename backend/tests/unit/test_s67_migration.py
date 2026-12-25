from __future__ import annotations

import pathlib
import re


def test_s67_migration_chain_and_dispute_status_filter() -> None:
    versions = pathlib.Path(__file__).resolve().parents[2] / "migrations" / "versions"
    revs: dict[str, str] = {}
    downs: set[str] = set()
    for p in versions.glob("*.py"):
        txt = p.read_text(encoding="utf-8")
        r = re.search(r'^revision\s*=\s*"([^"]+)"', txt, re.M)
        d = re.search(r'^down_revision\s*=\s*"([^"]+)"', txt, re.M)
        if r:
            revs[r.group(1)] = p.name
        if d:
            downs.add(d.group(1))
    heads = sorted(set(revs) - downs)
    assert heads == ["s67_001"]

    s67_text = (versions / "s67_001.py").read_text(encoding="utf-8")
    upgrade_part, downgrade_part = s67_text.split("def downgrade()", 1)
    assert "d.status IN ('open', 'assigned')" in upgrade_part
    assert "awaiting_statements" not in upgrade_part
    assert "under_review" not in upgrade_part
    assert "GRANT EXECUTE ON FUNCTION chat.list_messages_page" in upgrade_part
    assert "GRANT EXECUTE ON FUNCTION notifications.list_inbox_page" in upgrade_part
    assert "GRANT EXECUTE ON FUNCTION consent.get_hidden_apps" in upgrade_part
    assert "GRANT EXECUTE ON FUNCTION partners.list_my_availability" in upgrade_part
    assert "APP_ENV" in downgrade_part
