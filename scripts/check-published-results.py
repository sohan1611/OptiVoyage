"""Check that the README results section matches the archived full backtest report.

Usage (from the repository root):
    python scripts/check-published-results.py [--readme README.md]
        [--report artifacts/reports/backtest-full.json]

Exits 0 when every published figure equals the report after the README's own rounding,
1 with a list of mismatches otherwise, and 2 when the report file is missing.
Pure Python; no third-party packages.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STRATEGY_LABELS = {
    "OptiVoyage": "optivoyage",
    "Newsvendor benchmark": "newsvendor_greedy",
    "Buy last year's volume": "naive_last_year",
    "Proportional split": "proportional",
    "Perfect foresight (upper bound)": "oracle",
}
NUMBER_WORDS = {
    0: "zero",
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
}
CRORE, LAKH = 1e7, 1e5
# The README uses typographic characters; spell them as escapes to keep the source unambiguous.
TIMES, EN_DASH = "\u00d7", "\u2013"


def _crore(value: float) -> str:
    return f"₹{value / CRORE:.2f} Cr"


def _share(value: float) -> str:
    text = f"{value * 100:.1f}%"
    return "100%" if text == "100.0%" else text


def _table(readme: str) -> dict[str, tuple[str, str]]:
    rows: dict[str, tuple[str, str]] = {}
    for line in readme.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[0] in STRATEGY_LABELS:
            rows[STRATEGY_LABELS[cells[0]]] = (cells[1], cells[2])
    return rows


def check(readme_text: str, report: dict[str, object]) -> list[str]:
    """Return human-readable mismatches between README claims and the report (empty when equal)."""
    problems: list[str] = []
    request = report["request"]
    results = report["results"]
    summary = report["summary"]
    assert isinstance(request, dict)
    assert isinstance(results, list)
    assert isinstance(summary, list)

    strategies = list(request["strategies"])
    seasons = list(request["seasons"])
    pairs = {(row["strategy"], row["season"]) for row in results}
    expected_rows = len(strategies) * len(seasons)
    if len(results) != expected_rows or len(pairs) != expected_rows:
        problems.append(
            f"report has {len(results)} rows ({len(pairs)} unique strategy-season pairs); "
            f"expected {expected_rows} = {len(strategies)} strategies x {len(seasons)} seasons"
        )

    totals = {
        strategy: sum(row["realized_profit"] for row in results if row["strategy"] == strategy)
        for strategy in strategies
    }
    oracle = totals.get("oracle", 0.0)
    by_strategy = {row["strategy"]: row for row in summary}
    for strategy, total in totals.items():
        row = by_strategy.get(strategy)
        if row is None:
            problems.append(f"summary is missing {strategy}")
            continue
        if abs(row["total_realized_profit"] - total) > 1e-6 * max(1.0, abs(total)):
            problems.append(f"{strategy}: summary total differs from the sum of season rows")
        if oracle > 0 and abs(row["share_of_oracle"] - total / oracle) > 1e-9:
            problems.append(f"{strategy}: share of oracle does not use the oracle total")

    table = _table(readme_text)
    for strategy, total in totals.items():
        if strategy not in table:
            problems.append(f"README table has no row for {strategy}")
            continue
        published_profit, published_share = table[strategy]
        if published_profit != _crore(total):
            problems.append(f"{strategy}: README profit {published_profit} != {_crore(total)}")
        share = total / oracle if oracle > 0 else float("nan")
        if published_share != _share(share):
            problems.append(f"{strategy}: README share {published_share} != {_share(share)}")

    def season_profit(strategy: str, season: str) -> float:
        return next(
            row["realized_profit"]
            for row in results
            if row["strategy"] == strategy and row["season"] == season
        )

    def season_cvar(strategy: str, season: str) -> float:
        return next(
            row["cvar_95"]
            for row in results
            if row["strategy"] == strategy and row["season"] == season
        )

    claims: list[tuple[str, str]] = []
    claims.append((f"₹{request['budget'] / CRORE:g} Cr maximum budget per season", "budget"))
    claims.append((f"decision {request.get('decision_lead_weeks', 8)} weeks before", "lead"))
    claims.append(
        (f"each of {NUMBER_WORDS.get(len(seasons), len(seasons))} peak seasons", "seasons")
    )
    ratio = totals["optivoyage"] / totals["naive_last_year"]
    claims.append((f"about {ratio:.1f}{TIMES} the last-year rule", "last-year ratio"))
    gap = (totals["newsvendor_greedy"] - totals["optivoyage"]) / totals["newsvendor_greedy"]
    direction = "less" if gap > 0 else "more"
    claims.append((f"{abs(gap) * 100:.1f}% {direction} than newsvendor", "newsvendor gap"))
    led = sum(
        season_profit("optivoyage", season) > season_profit("newsvendor_greedy", season)
        for season in seasons
    )
    claims.append(
        (
            f"leads it in {NUMBER_WORDS.get(led, led)} of "
            f"{NUMBER_WORDS.get(len(seasons), len(seasons))} seasons",
            "seasons led",
        )
    )
    # cvar_95 is loss-positive, so worst-5% average profit is -cvar_95.
    tail = [
        (season_cvar("newsvendor_greedy", season) - season_cvar("optivoyage", season)) / LAKH
        for season in seasons
    ]
    better = sum(value > 0 for value in tail)
    if better == len(seasons):
        claims.append((f"₹{min(tail):.2f}{EN_DASH}{max(tail):.2f} lakh higher", "worst-5% range"))
        claims.append(
            (f"in all {NUMBER_WORDS.get(len(seasons), len(seasons))} seasons", "worst-5% count")
        )
    else:
        problems.append(f"worst-5% profit is better in only {better} of {len(seasons)} seasons")
    history_beaten = all(
        season_profit("optivoyage", season)
        > max(season_profit("naive_last_year", season), season_profit("proportional", season))
        for season in seasons
    )
    if history_beaten:
        claims.append(("beats both history-based rules in every season", "history rules"))
    elif "beats both history-based rules in every season" in readme_text:
        problems.append("README claims OptiVoyage beats both history rules in every season")

    flat = re.sub(r"\s+", " ", readme_text)
    for text, label in claims:
        if text not in flat:
            problems.append(f"{label}: README does not contain {text!r}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    parser.add_argument(
        "--report", type=Path, default=ROOT / "artifacts" / "reports" / "backtest-full.json"
    )
    args = parser.parse_args(argv)
    if not args.report.exists():
        print(f"Report not found: {args.report}", file=sys.stderr)
        return 2
    report = json.loads(args.report.read_text(encoding="utf-8"))
    problems = check(args.readme.read_text(encoding="utf-8"), report)
    if problems:
        print("Published results do not match the report:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(
        f"Published results match {args.report.name}: "
        f"{len(report['results'])} strategy-season rows, all README figures reconciled."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
