"""Rolling-origin forecasts evaluated on observable, completed unconstrained demand."""

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from time import perf_counter

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS, QUANTILES, SeasonalNaiveForecaster
from optivoyage.demand.diagnostics import interval_diagnostics
from optivoyage.demand.lgbm import ForecasterOptions, LightGBMQuantileForecaster
from optivoyage.demand.unconstrain import unconstrain
from optivoyage.domain.time import week_start
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.twin.simulator import EVENT_WEEKS

KEYS = ["product_id", "stay_week"]


@dataclass(frozen=True, slots=True)
class ForecastFold:
    """A Monday origin with completed training rows and future stays visible at that origin."""

    origin: pd.Timestamp
    train: pd.DataFrame
    test: pd.DataFrame


@dataclass(frozen=True, slots=True)
class SegmentMetric:
    """Contract segment metrics in dimensionless ratios, with a test-row count."""

    segment: str
    wape: float
    coverage_p10_p90: float
    rows: int


@dataclass(frozen=True, slots=True)
class CalibrationPoint:
    """Nominal quantile probability and the empirical proportion below its prediction."""

    nominal: float
    empirical: float


@dataclass(frozen=True, slots=True)
class ForecastMetrics:
    """Pooled test metrics; pinball is averaged across quantiles and divided by mean demand."""

    wape: float
    pinball: float
    coverage_p10_p90: float
    bias: float
    by_lead: tuple[SegmentMetric, ...]
    by_dest_type: tuple[SegmentMetric, ...]
    calibration: tuple[CalibrationPoint, ...]
    rows: int


@dataclass(frozen=True, slots=True)
class BacktestReport:
    """ModelMetrics-compatible report plus baseline detail, audit folds and reusable PIT rows.

    Hidden evaluation fields remain unavailable (None) until evaluate_forecast is
    explicitly called with allow_hidden=True. DataFrame payloads are saved separately
    from JSON; no hidden targets enter training, calibration or PIT estimation.
    """

    model: dict[str, str]
    metrics: ForecastMetrics
    baselines: dict[str, ForecastMetrics]
    folds: tuple[dict[str, object], ...]
    seconds: float
    pit_values: pd.DataFrame = field(repr=False, compare=False)
    predictions: pd.DataFrame = field(repr=False, compare=False)
    ground_truth_wape: float | None = None
    unconstraining_recovery: float | None = None
    unconstraining_wape: float | None = None
    raw_bookings_wape: float | None = None

    @property
    def wape(self) -> float:
        """Return pooled median WAPE against observable unconstrained demand."""
        return self.metrics.wape

    @property
    def coverage_p10_p90(self) -> float:
        """Return pooled inclusive coverage of the central 80% demand interval."""
        return self.metrics.coverage_p10_p90

    def to_dict(self) -> dict[str, object]:
        """Map metrics directly to contract names, with explicit nulls for unevaluated truth."""
        return {
            "model": self.model,
            **asdict(self.metrics),
            "baseline_wape_seasonal_naive": self.baselines["seasonal_naive"].wape,
            "baseline_wape_moving_average": self.baselines["moving_average"].wape,
            "unconstraining_recovery": self.unconstraining_recovery,
            "unconstraining_wape": self.unconstraining_wape,
            "raw_bookings_wape": self.raw_bookings_wape,
            "ground_truth_wape": self.ground_truth_wape,
            "baselines": {name: asdict(value) for name, value in self.baselines.items()},
            "folds": self.folds,
            "seconds": self.seconds,
            "interval_diagnostics": interval_diagnostics(
                self.predictions.rename(
                    columns={
                        "target_unconstrained": "actual",
                        "q10": "p10",
                        "q50": "p50",
                        "q90": "p90",
                        "decision_lead": "horizon",
                        "stay_week": "date",
                    }
                )
            ),
        }


def rolling_folds(table: FeatureTable, as_of: pd.Timestamp) -> tuple[ForecastFold, ...]:
    """Return six eight-week-spaced origins, ending four weeks before the explicit as-of date.

    Test targets must be completed by as_of; future partial totals are never scored.
    Every lead available at an origin is retained, including repeated items across folds.
    """
    frame = table.frame
    completed = frame["is_train"] & frame["target_unconstrained"].notna()
    last = week_start(as_of) - pd.Timedelta(weeks=4)
    folds = []
    for index in range(6):
        origin = last - pd.Timedelta(weeks=8 * (5 - index))
        train = frame.loc[completed & (frame["stay_week"] <= origin)].copy()
        test = frame.loc[
            completed & (frame["decision_week"] <= origin) & (frame["stay_week"] > origin)
        ].copy()
        if train.empty or test.empty:
            raise ValueError(
                f"Insufficient completed history/test rows for forecast origin {origin.date()}"
            )
        folds.append(ForecastFold(origin, train, test))
    return tuple(folds)


def _basic(frame: pd.DataFrame) -> tuple[float, float, float, float]:
    target = frame["target_unconstrained"].to_numpy(float)
    predicted = frame[QUANTILE_COLUMNS].to_numpy(float)
    total = float(target.sum())
    if not len(target):
        raise ValueError("Forecast evaluation requires nonempty test predictions")
    errors = target[:, None] - predicted
    mean_pinball = float(np.maximum(QUANTILES * errors, (QUANTILES - 1) * errors).mean())
    return (
        float(np.abs(errors[:, 3]).sum()) / total if total else 0.0,
        mean_pinball / float(target.mean()) if total else 0.0,
        float(((target >= predicted[:, 1]) & (target <= predicted[:, 5])).mean()),
        float(-errors[:, 3].sum()) / total if total else 0.0,
    )


def score_predictions(frame: pd.DataFrame) -> ForecastMetrics:
    """Score aligned N test rows in units, pooling numerators before forming error ratios."""
    wape, pinball, coverage, bias = _basic(frame)
    segments: list[tuple[SegmentMetric, ...]] = []
    for column in ("decision_lead", "attr_dest_type"):
        values = []
        for key, group in frame.groupby(column, observed=True, sort=True):
            error, _, covered, _ = _basic(group)
            label = f"lead {key}" if column == "decision_lead" else str(key)
            values.append(SegmentMetric(label, error, covered, len(group)))
        segments.append(tuple(values))
    target = frame["target_unconstrained"].to_numpy(float)
    calibration = tuple(
        CalibrationPoint(float(tau), float((target <= frame[column]).mean()))
        for column, tau in zip(QUANTILE_COLUMNS, QUANTILES, strict=True)
    )
    return ForecastMetrics(
        wape, pinball, coverage, bias, segments[0], segments[1], calibration, len(frame)
    )


def pit_values(frame: pd.DataFrame) -> pd.DataFrame:
    """Interpolate F-hat(y) per test row using the planning distribution's documented tails.

    Piecewise-linear CDF evaluation is vectorized and avoids constructing the much
    larger expectation integration grid. Repeated item/origin/lead keys are retained.
    """
    values = frame[QUANTILE_COLUMNS].to_numpy(float)
    knots = np.column_stack(
        (
            np.maximum(0, values[:, 0] - 0.5 * (values[:, 1] - values[:, 0])),
            values,
            values[:, -1] + 2 * (values[:, -1] - values[:, -2]),
        )
    )
    tau = np.r_[0, QUANTILES, 1]
    actual = frame["target_unconstrained"].to_numpy(float)
    segment = np.clip((knots <= actual[:, None]).sum(axis=1) - 1, 0, 7)
    rows = np.arange(len(frame))
    lo, hi = knots[rows, segment], knots[rows, segment + 1]
    fraction = np.divide(actual - lo, hi - lo, out=np.zeros(len(frame)), where=hi > lo)
    probabilities = tau[segment] + fraction * (tau[segment + 1] - tau[segment])
    probabilities = np.where(
        actual >= knots[:, -1], 1, np.where(actual < knots[:, 0], 0, probabilities)
    )
    result = frame[
        ["origin", *KEYS, "decision_lead", "attr_destination_id", "attr_dest_type"]
    ].copy()
    result["pit"] = probabilities.clip(0, 1)
    return result.reset_index(drop=True)


class _OriginStore(DatasetStore):
    """Read-only observed facts truncated before reconstructing each fold's training targets."""

    def table(self, name: str) -> pd.DataFrame:
        frame = super().table(name)
        if name in EVENT_WEEKS:
            frame = frame.loc[frame[EVENT_WEEKS[name]] <= week_start(self.config.as_of)].copy()
        return frame


def _origin_targets(store: DatasetStore, origin: pd.Timestamp) -> pd.DataFrame:
    snapshot = _OriginStore(
        store.path,
        store.manifest,
        store.config.model_copy(update={"as_of": origin.date()}),
        allow_hidden=False,
        validate=store.validate,
    )
    return unconstrain(snapshot)


def _moving_mean(frame: pd.DataFrame, history: pd.DataFrame) -> NDArray[np.float64]:
    # Final demand is only known for stays strictly before the decision week.
    facts = history[[*KEYS, "unconstrained_demand"]].sort_values(["product_id", "stay_week"]).copy()
    facts["mean"] = facts.groupby("product_id")["unconstrained_demand"].transform(
        lambda s: s.rolling(8, min_periods=1).mean()
    )
    facts["visible"] = facts["stay_week"] + pd.Timedelta(weeks=1)
    left = frame[["product_id", "decision_week"]].copy()
    left["_row"] = np.arange(len(left))
    joined = pd.merge_asof(
        left.sort_values("decision_week"),
        facts.sort_values("visible"),
        left_on="decision_week",
        right_on="visible",
        by="product_id",
    )
    return np.asarray(joined.sort_values("_row")["mean"].fillna(0), dtype=np.float64)


def _moving_average(train: pd.DataFrame, test: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    center = _moving_mean(train, history)
    mask = center > 0
    errors = np.log1p(train.loc[mask, "target_unconstrained"].to_numpy(float)) - np.log1p(
        center[mask]
    )
    if not len(errors):
        raise ValueError("Moving average requires completed historical demand")
    global_errors = np.quantile(errors, QUANTILES)
    pools = {
        str(key): np.quantile(errors[indices], QUANTILES)
        for key, indices in train.loc[mask].groupby("attr_dest_type", observed=True).indices.items()
    }
    offsets = np.array([pools.get(str(key), global_errors) for key in test["attr_dest_type"]])
    result = test[[*KEYS, "decision_lead"]].reset_index(drop=True).copy()
    result[QUANTILE_COLUMNS] = np.maximum(
        np.expm1(np.log1p(_moving_mean(test, history))[:, None] + offsets), 0
    )
    return result


def run_backtest(
    store: DatasetStore,
    table: FeatureTable | None = None,
    *,
    model_options: ForecasterOptions | None = None,
) -> BacktestReport:
    """Fit identical six-origin folds for quantile trees, seasonal naive and an eight-week mean.

    Training reconstruction sees only origin-dated observations. Test labels use the
    observable completed-stay estimator at as_of; hidden truth requires a separate opt-in.
    """
    started = perf_counter()
    features = table if table is not None else build_modeling_table(store)
    options: ForecasterOptions = model_options or {}
    predictions: dict[str, list[pd.DataFrame]] = {
        name: [] for name in ("lightgbm", "seasonal_naive", "moving_average")
    }
    audit: list[dict[str, object]] = []
    model: LightGBMQuantileForecaster | None = None
    for fold in rolling_folds(features, week_start(store.config.as_of)):
        history = _origin_targets(store, fold.origin)
        lookup = history.set_index(KEYS)["unconstrained_demand"]
        train = fold.train.copy()
        train["target_unconstrained"] = (
            lookup.reindex(pd.MultiIndex.from_frame(train[KEYS])).fillna(0).to_numpy(float)
        )
        fit_table = FeatureTable(
            train, features.feature_columns, features.categorical_columns, features.target_columns
        )
        model = LightGBMQuantileForecaster(**options).fit(fit_table)
        # Retain the established seasonal-naive point forecast, but estimate its
        # residual distribution against the same unconstrained target as the trees.
        naive_rows = train.copy()
        naive_rows["final_bookings"] = naive_rows["target_unconstrained"]
        naive = SeasonalNaiveForecaster().fit(FeatureTable(naive_rows, (), ()))
        outputs = {
            "lightgbm": model.predict(fold.test),
            "seasonal_naive": naive.predict(fold.test),
            "moving_average": _moving_average(train, fold.test, history),
        }
        metadata = fold.test[
            [
                *KEYS,
                "decision_lead",
                "target_unconstrained",
                "attr_destination_id",
                "attr_dest_type",
            ]
        ].reset_index(drop=True)
        for name, output in outputs.items():
            aligned = metadata.copy()
            aligned[QUANTILE_COLUMNS] = output[QUANTILE_COLUMNS].to_numpy(float)
            aligned["origin"] = fold.origin
            predictions[name].append(aligned)
        audit.append(
            {
                "origin": fold.origin.isoformat(),
                "training_rows": len(train),
                "max_training_stay_week": train["stay_week"].max().isoformat(),
                "max_test_decision_week": fold.test["decision_week"].max().isoformat(),
                "min_test_stay_week": fold.test["stay_week"].min().isoformat(),
                "test_rows": len(fold.test),
                "fit_cutoff": str(model.fit_cutoff),
                "calibration_start": str(model.calibration_weeks[0]),
                "calibration_end": str(model.calibration_weeks[-1]),
                "calibration_rows": model.calibration.rows,
                "calibration_unique_targets": len(
                    train.loc[
                        train["stay_week"].isin(model.calibration_weeks), KEYS
                    ].drop_duplicates()
                ),
                "calibration_adjustments_log": model.calibration.adjustments,
            }
        )
    combined = {name: pd.concat(rows, ignore_index=True) for name, rows in predictions.items()}
    primary = combined["lightgbm"]
    assert model is not None
    return BacktestReport(
        {
            "name": "lightgbm_quantile_cqr",
            "version": model.version,
            "trained_at": datetime.now(UTC).isoformat(),
        },
        score_predictions(primary),
        {name: score_predictions(combined[name]) for name in ("seasonal_naive", "moving_average")},
        tuple(audit),
        perf_counter() - started,
        pit_values(primary),
        primary,
    )
