"""The scheduled card refresh leaves a receipt, and an empty run fails (added 2026-12-07).

The limit case: a run that lists no filings for a trust, or never reaches the fetch, still ended "succeeded" before
this, because only a parse failure or a trailing trust failed the run. The fetch lines below are copied from run
47285518183 (scheduled for Thu 2026-12-03 09:17 UTC, started Fri 06:58).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import yaml

from absrisk.cards.receipt import due_slot, main, parse_fetch, render

REPO = Path(__file__).resolve().parents[1]

FETCH = """\
amex       filings   95  fetched    0  skipped   95  errors   0  prospectus 0001104659-26-108208
comet      filings   96  fetched    0  skipped   96  errors   0  prospectus 0001193125-26-413919
chase      filings   95  fetched    0  skipped   95  errors   0  prospectus 0001193125-26-236451
citi       filings   97  fetched    0  skipped   97  errors   0  prospectus 0001193125-25-144490
synchrony  filings   95  fetched    0  skipped   95  errors   0  prospectus 0001104659-26-126293
bofa       filings   97  fetched    1  skipped   96  errors   0  prospectus 0000929638-26-001790
"""
CHECK = ("latest month per trust: amex 2026-10, bofa 2026-10, chase 2026-10, citi 2026-10, comet 2026-10, "
         "synchrony 2026-10\ncheck passed\n")


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_due_slot_is_the_last_monday_or_thursday_0917_utc():
    assert due_slot(_utc("2026-12-04T06:58:44")) == _utc("2026-12-03T09:17:00")       # Fri -> Thu
    assert due_slot(_utc("2026-11-30T22:38:34")) == _utc("2026-11-30T09:17:00")       # Mon, same day
    assert due_slot(_utc("2026-12-07T09:16:00")) == _utc("2026-12-03T09:17:00")       # a minute early -> Thu
    assert due_slot(_utc("2026-12-07T09:17:00")) == _utc("2026-12-07T09:17:00")


def test_receipt_states_lag_coverage_check_and_commit():
    text, warnings, ok = render("schedule", _utc("2026-12-04T06:58:44"), FETCH, CHECK, "no changes\n")
    assert ok
    assert "due Thu 2026-12-03 09:17 UTC, started 2026-12-04 06:58 UTC: 21.7 hours late" in text
    assert "6 trusts, 575 filings listed, 1 fetched new, 0 errors" in text and "bofa 97/1" in text
    assert "amex 2026-10" in text and "**Check:** check passed." in text and "**Committed:** no changes." in text
    assert warnings == []                                           # under a day late: printed, not warned
    _, warnings, _ = render("schedule", _utc("2026-12-04T10:00:00"), FETCH, CHECK, "no changes")
    assert warnings and "24.7 hours" in warnings[0]
    text, warnings, _ = render("workflow_dispatch", _utc("2026-12-05T10:00:00"), FETCH, CHECK, None)
    assert "due" not in text and warnings == [] and "**Committed:** not reached." in text


def test_an_empty_or_unreached_fetch_fails_the_run(tmp_path, capsys):
    assert parse_fetch(FETCH)[5] == ("bofa", 97, 1, 0)
    empty = FETCH.replace("citi       filings   97  fetched    0  skipped   97",
                          "citi       filings    0  fetched    0  skipped    0")
    text, _, ok = render("schedule", _utc("2026-12-04T06:58:44"), empty, CHECK, "no changes")
    assert not ok and "**Empty:** no filings listed for citi." in text
    assert not render("schedule", _utc("2026-12-04T06:58:44"), "", CHECK, None)[2]
    assert not render("schedule", _utc("2026-12-04T06:58:44"), None, None, None)[2]
    # the CLI appends to the summary file and exits 1 on an unreached fetch
    summary = tmp_path / "summary.md"
    assert main(["--event", "schedule", "--started", "2026-12-04T06:58:44Z", "--dir", str(tmp_path),
                 "--summary", str(summary)]) == 1
    assert "the fetch step was not reached" in summary.read_text(encoding="utf-8")
    (tmp_path / "fetch.txt").write_text(FETCH, encoding="utf-8")
    (tmp_path / "check.txt").write_text(CHECK, encoding="utf-8")
    (tmp_path / "commit.txt").write_text("pushed abc1234, confirmed on origin main\n", encoding="utf-8")
    assert main(["--event", "schedule", "--started", "2026-12-04T06:58:44Z", "--dir", str(tmp_path)]) == 0
    assert "pushed abc1234, confirmed on origin main" in capsys.readouterr().out


def test_the_workflow_writes_the_receipt_and_dates_the_check():
    wf = yaml.safe_load((REPO / ".github" / "workflows" / "cards-refresh.yml").read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    assert on["schedule"] == [{"cron": "17 9 * * 1,4"}]                # receipt.SLOT_* mirror this line
    steps = wf["jobs"]["refresh"]["steps"]
    by_name = {s.get("name"): s for s in steps}
    fetch = by_name["Fetch 10-D filings and prospectuses"]
    assert fetch["shell"] == "bash" and 'tee "$RUNNER_TEMP/fetch.txt"' in fetch["run"]
    alert = next(s for s in steps if s.get("id") == "alert")
    assert alert["shell"] == "bash" and "--as-of" in alert["run"] and 'tee "$RUNNER_TEMP/check.txt"' in alert["run"]
    receipt = by_name["Receipt"]
    assert receipt["if"] == "always()" and "src/absrisk/cards/receipt.py" in receipt["run"]
    assert "STARTED=" in steps[0]["run"]
    names = [s.get("name") for s in steps]
    assert names.index("Commit") < names.index("Receipt") < names.index("Fail the run if the alert check failed")
    assert "confirmed on origin main" in by_name["Commit"]["run"]
