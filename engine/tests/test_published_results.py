"""README results equal the archived full backtest report after the README's rounding."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "artifacts" / "reports" / "backtest-full.json"


def _checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_published_results", ROOT / "scripts" / "check-published-results.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(
    not REPORT.exists(), reason="archived full report is not available in this checkout"
)
def test_readme_matches_archived_full_report() -> None:
    problems = _checker().check(
        (ROOT / "README.md").read_text(encoding="utf-8"),
        json.loads(REPORT.read_text(encoding="utf-8")),
    )
    assert problems == []


def test_checker_reports_a_changed_figure() -> None:
    checker = _checker()
    seasons = ["s1", "s2"]
    strategies = ["naive_last_year", "proportional", "newsvendor_greedy", "optivoyage", "oracle"]
    profit = {
        "naive_last_year": 1e6,
        "proportional": 5e5,
        "newsvendor_greedy": 4e6,
        "optivoyage": 3.9e6,
        "oracle": 6e6,
    }
    cvar = {
        "naive_last_year": 1e5,
        "proportional": 1e5,
        "newsvendor_greedy": 3e5,
        "optivoyage": 1e5,
    }
    results = [
        {
            "strategy": strategy,
            "season": season,
            "realized_profit": profit[strategy] + (1e5 if season == "s1" else 0),
            "cvar_95": cvar.get(strategy),
        }
        for strategy in strategies
        for season in seasons
    ]
    totals = {
        s: sum(r["realized_profit"] for r in results if r["strategy"] == s) for s in strategies
    }
    report = {
        "request": {
            "budget": 5e7,
            "seed": 7,
            "strategies": strategies,
            "seasons": seasons,
            "decision_lead_weeks": 12,
        },
        "results": results,
        "summary": [
            {
                "strategy": s,
                "total_realized_profit": totals[s],
                "share_of_oracle": totals[s] / totals["oracle"],
            }
            for s in strategies
        ],
    }
    # A README consistent with the report, then one with a stale table figure.
    rows = {
        "OptiVoyage": "optivoyage",
        "Newsvendor benchmark": "newsvendor_greedy",
        "Buy last year's volume": "naive_last_year",
        "Proportional split": "proportional",
        "Perfect foresight (upper bound)": "oracle",
    }
    table = "\n".join(
        f"| {label} | {checker._crore(totals[key])} | "
        f"{checker._share(totals[key] / totals['oracle'])} |"
        for label, key in rows.items()
    )
    ratio = totals["optivoyage"] / totals["naive_last_year"]
    gap = (totals["newsvendor_greedy"] - totals["optivoyage"]) / totals["newsvendor_greedy"]
    readme = (
        "For each of two peak seasons the backtest makes its decision 12 weeks before travel, "
        "with a ₹5 Cr maximum budget per season.\n\n"
        f"{table}\n\nOptiVoyage earns about {ratio:.1f}{checker.TIMES} the last-year rule and beats both "
        f"history-based rules in every season. OptiVoyage earns {gap * 100:.1f}% less than "
        "newsvendor overall and leads it in zero of two seasons. Its worst 5% is "
        f"₹2.00{checker.EN_DASH}2.00 lakh higher than the benchmark's in all two seasons."
    )
    assert checker.check(readme, report) == []
    stale = readme.replace(checker._crore(totals["optivoyage"]), "₹9.99 Cr")
    assert any("optivoyage: README profit" in problem for problem in checker.check(stale, report))
