"""The receipt of the scheduled card refresh, appended to the run's summary page (added 2026-12-07).

A run page that says "succeeded" only means the run ended. The receipt says when the run was due and when it
started, what it covered (filings listed and fetched per trust, the latest month per trust), what the check said,
and what it committed, with the push confirmed against origin. It fails the run when the coverage is empty.

GitHub starts this schedule hours late: 8 to 22 hours on each of the seven scheduled runs from 2026-11-12 to
2026-12-04. Nothing here depends on the hour (10-Ds arrive monthly; the filings cache lives seven days), so lateness
is printed on every receipt and flagged as a warning past a day, not treated as a failure.

Standard library only, so it still runs when `uv sync` failed:
    python3 src/absrisk/cards/receipt.py --event schedule --started 2026-12-04T06:58:44Z --dir "$RUNNER_TEMP"
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SLOT_WEEKDAYS = (0, 3)          # Monday, Thursday: cron "17 9 * * 1,4" in .github/workflows/cards-refresh.yml
SLOT_HOUR, SLOT_MINUTE = 9, 17
WARN_LATE_HOURS = 24

FETCH_LINE = re.compile(r"^(\w+)\s+filings\s+(\d+)\s+fetched\s+(\d+)\s+skipped\s+(\d+)\s+errors\s+(\d+)", re.M)
LATEST_LINE = re.compile(r"^latest month per trust: (.+)$", re.M)
VERDICT_LINE = re.compile(r"^(check passed|check failed.*)$", re.M)


def due_slot(started: datetime) -> datetime:
    """The latest scheduled slot at or before `started`, in UTC."""
    t = started.astimezone(timezone.utc)
    for back in range(8):
        d = (t - timedelta(days=back)).replace(hour=SLOT_HOUR, minute=SLOT_MINUTE, second=0, microsecond=0)
        if d.weekday() in SLOT_WEEKDAYS and d <= t:
            return d
    raise ValueError(f"no slot in the week before {t}")


def parse_fetch(text: str) -> list[tuple[str, int, int, int]]:
    """(trust, filings listed, fetched new, errors) per trust line of `absrisk cards fetch`."""
    return [(m[1], int(m[2]), int(m[3]), int(m[5])) for m in FETCH_LINE.finditer(text)]


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else None


def render(event: str, started: datetime, fetch: str | None, check: str | None, commit: str | None
           ) -> tuple[str, list[str], bool]:
    """(markdown receipt, warnings, coverage ok)."""
    warnings: list[str] = []
    lines = ["## cards-refresh receipt", ""]
    when = f"started {started:%Y-%m-%d %H:%M} UTC"
    if event == "schedule":
        due = due_slot(started)
        late = (started - due).total_seconds() / 3600
        when = f"due {due:%a %Y-%m-%d %H:%M} UTC, {when}: {late:.1f} hours late"
        if late > WARN_LATE_HOURS:
            warnings.append(f"cards-refresh started {late:.1f} hours after its {due:%a %H:%M} UTC slot")
    lines.append(f"- **When:** {event}, {when}.")

    rows = parse_fetch(fetch or "")
    ok = bool(rows) and all(n > 0 for _, n, _, _ in rows)
    if fetch is None:
        lines.append("- **Covered:** the fetch step was not reached.")
    elif not rows:
        lines.append("- **Covered: nothing.** The fetch log has no trust lines.")
    else:
        per = ", ".join(f"{t} {n}/{f}" + (f" ({e} errors)" if e else "") for t, n, f, e in rows)
        lines.append(f"- **Covered:** {len(rows)} trusts, {sum(r[1] for r in rows)} filings listed, "
                     f"{sum(r[2] for r in rows)} fetched new, {sum(r[3] for r in rows)} errors "
                     f"(listed/new: {per}).")
        empty = [t for t, n, _, _ in rows if n == 0]
        if empty:
            lines.append(f"- **Empty:** no filings listed for {', '.join(empty)}.")
    latest = LATEST_LINE.search(check or "")
    verdict = VERDICT_LINE.search(check or "")
    lines.append(f"- **Latest month per trust:** {latest[1] if latest else 'not reported'}.")
    lines.append(f"- **Check:** {verdict[1] if verdict else 'not reached'}.")
    lines.append(f"- **Committed:** {commit.strip() if commit and commit.strip() else 'not reached'}.")
    return "\n".join(lines) + "\n", warnings, ok


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--event", required=True)
    p.add_argument("--started", required=True, help="ISO time the job started, UTC")
    p.add_argument("--dir", required=True, type=Path, help="folder holding fetch.txt, check.txt and commit.txt")
    p.add_argument("--summary", type=Path, help="file to append the receipt to ($GITHUB_STEP_SUMMARY)")
    a = p.parse_args(argv)
    started = datetime.fromisoformat(a.started.replace("Z", "+00:00"))
    text, warnings, ok = render(a.event, started, _read(a.dir / "fetch.txt"), _read(a.dir / "check.txt"),
                                _read(a.dir / "commit.txt"))
    print(text)
    if a.summary:
        with a.summary.open("a", encoding="utf-8") as fh:
            fh.write(text)
    for w in warnings:
        print(f"::warning::{w}")
    if not ok:
        print("::error::cards-refresh covered no filings for at least one trust; see the receipt")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
