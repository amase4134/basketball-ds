"""Weekly MAE history + trend chart for the win-predictor digest.

Persists one row per digest as-of date under ``data/meta/weekly_mae_history.json``
so each Friday appends a point and the chart grows for the season. The PNG is
embedded in the HTML email as an inline CID image.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import date
from pathlib import Path
from typing import Any

from nba_pipeline.config import Settings, settings

logger = logging.getLogger(__name__)

HISTORY_FILENAME = "weekly_mae_history.json"
CHART_FILENAME = "weekly_mae_trend.png"
CHART_CID = "weekly-mae-trend"

# Mid-week extra digests between Friday reports (annotated on the chart).
MIDWEEK_AS_OF = frozenset({"2026-11-11"})

# Verified Gmail / archived digest series for 2026-27 (through 2026-12-11).
SEED_POINTS_2026_27: list[dict[str, Any]] = [
    {
        "as_of": "2026-10-23",
        "games_played_avg": 1.1,
        "mae_preseason": 0.50,
        "mae_inseason": 0.18,
        "delta_preseason": None,
    },
    {
        "as_of": "2026-10-30",
        "games_played_avg": 4.7,
        "mae_preseason": 0.91,
        "mae_inseason": 0.58,
        "delta_preseason": 0.41,
    },
    {
        "as_of": "2026-11-06",
        "games_played_avg": 8.2,
        "mae_preseason": 1.37,
        "mae_inseason": 0.60,
        "delta_preseason": 0.46,
    },
    {
        "as_of": "2026-11-11",
        "games_played_avg": 10.7,
        "mae_preseason": 1.60,
        "mae_inseason": 0.70,
        "delta_preseason": 0.23,
    },
    {
        "as_of": "2026-11-13",
        "games_played_avg": 11.6,
        "mae_preseason": 1.73,
        "mae_inseason": 0.86,
        "delta_preseason": 0.13,
    },
    {
        "as_of": "2026-11-20",
        "games_played_avg": 15.1,
        "mae_preseason": 2.05,
        "mae_inseason": 0.96,
        "delta_preseason": 0.32,
    },
    {
        "as_of": "2026-11-27",
        "games_played_avg": 18.0,
        "mae_preseason": 2.66,
        "mae_inseason": 1.12,
        "delta_preseason": 0.61,
    },
    {
        "as_of": "2026-12-04",
        "games_played_avg": 21.7,
        "mae_preseason": 2.78,
        "mae_inseason": 1.26,
        "delta_preseason": 0.12,
    },
    {
        "as_of": "2026-12-11",
        "games_played_avg": 22.8,
        "mae_preseason": 2.99,
        "mae_inseason": 1.36,
        "delta_preseason": 0.21,
    },
]


def history_path(cfg: Settings | None = None) -> Path:
    cfg = cfg or settings
    return cfg.meta_dir / HISTORY_FILENAME


def chart_path(cfg: Settings | None = None) -> Path:
    cfg = cfg or settings
    return cfg.meta_dir / CHART_FILENAME


def _round_or_none(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, float) and math.isnan(value):
            return None
    except TypeError:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, digits)


def _normalize_point(raw: dict[str, Any]) -> dict[str, Any] | None:
    as_of = str(raw.get("as_of") or "").strip()
    if not as_of:
        return None
    mae_pre = _round_or_none(raw.get("mae_preseason"))
    if mae_pre is None:
        return None
    return {
        "as_of": as_of,
        "games_played_avg": _round_or_none(raw.get("games_played_avg"), 1),
        "mae_preseason": mae_pre,
        "mae_inseason": _round_or_none(raw.get("mae_inseason")),
        "delta_preseason": _round_or_none(raw.get("delta_preseason")),
    }


def _recompute_deltas(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(
        (p for p in (_normalize_point(p) for p in points) if p),
        key=lambda row: row["as_of"],
    )
    previous: float | None = None
    for row in ordered:
        if previous is None:
            row["delta_preseason"] = None
        else:
            row["delta_preseason"] = round(row["mae_preseason"] - previous, 2)
        previous = row["mae_preseason"]
    return ordered


def _empty_store() -> dict[str, Any]:
    return {"version": 1, "seasons": {}}


def load_store(cfg: Settings | None = None) -> dict[str, Any]:
    path = history_path(cfg)
    if not path.exists():
        return _empty_store()
    try:
        payload = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read MAE history at %s (%s); starting fresh", path, exc)
        return _empty_store()
    if not isinstance(payload, dict):
        return _empty_store()
    seasons = payload.get("seasons")
    if not isinstance(seasons, dict):
        seasons = {}
    return {"version": int(payload.get("version") or 1), "seasons": seasons}


def save_store(store: dict[str, Any], cfg: Settings | None = None) -> Path:
    cfg = cfg or settings
    cfg.meta_dir.mkdir(parents=True, exist_ok=True)
    path = history_path(cfg)
    cleaned = {
        "version": int(store.get("version") or 1),
        "seasons": {
            season: _recompute_deltas(list(points or []))
            for season, points in (store.get("seasons") or {}).items()
        },
    }
    path.write_text(json.dumps(cleaned, indent=2) + "\n")
    return path


def load_points(season: str, cfg: Settings | None = None) -> list[dict[str, Any]]:
    store = load_store(cfg)
    return _recompute_deltas(list((store.get("seasons") or {}).get(season) or []))


def ensure_seeded(season: str, cfg: Settings | None = None) -> list[dict[str, Any]]:
    """Guarantee the verified backfill exists for seasons we already know."""
    store = load_store(cfg)
    seasons = store.setdefault("seasons", {})
    existing = {
        point["as_of"]: point
        for point in (_normalize_point(p) for p in (seasons.get(season) or []))
        if point
    }
    if season == "2026-27":
        for seed in SEED_POINTS_2026_27:
            normalized = _normalize_point(seed)
            if normalized is None:
                continue
            # Prefer an already-persisted row (may include a later re-score),
            # but fill any missing as-of dates from the verified seed.
            existing.setdefault(normalized["as_of"], normalized)
    seasons[season] = _recompute_deltas(list(existing.values()))
    save_store(store, cfg)
    return list(seasons[season])


def point_from_summary(summary: dict[str, Any]) -> dict[str, Any] | None:
    """Build a history row from a scored digest summary, or None if unusable."""
    if not summary.get("season_started"):
        return None
    as_of = summary.get("as_of_date") or date.today().isoformat()
    return _normalize_point(
        {
            "as_of": as_of,
            "games_played_avg": summary.get("games_played_avg"),
            "mae_preseason": summary.get("mae_preseason_at_gp"),
            "mae_inseason": summary.get("mae_inseason_at_gp"),
            "delta_preseason": None,
        }
    )


def upsert_point(
    season: str,
    point: dict[str, Any],
    *,
    cfg: Settings | None = None,
) -> list[dict[str, Any]]:
    """Insert or replace the row for ``point['as_of']`` and persist."""
    normalized = _normalize_point(point)
    if normalized is None:
        return load_points(season, cfg)

    store = load_store(cfg)
    seasons = store.setdefault("seasons", {})
    by_date = {
        row["as_of"]: row
        for row in (_normalize_point(p) for p in (seasons.get(season) or []))
        if row
    }
    by_date[normalized["as_of"]] = normalized
    seasons[season] = _recompute_deltas(list(by_date.values()))
    save_store(store, cfg)
    return list(seasons[season])


def prepare_history(
    summary: dict[str, Any],
    *,
    season: str,
    cfg: Settings | None = None,
    update: bool = True,
) -> list[dict[str, Any]]:
    """Seed known weeks, optionally append today's digest point, return series."""
    points = ensure_seeded(season, cfg)
    if not update:
        return points
    fresh = point_from_summary(summary)
    if fresh is None:
        return points
    return upsert_point(season, fresh, cfg=cfg)


def render_chart(
    points: list[dict[str, Any]],
    *,
    season: str,
    cfg: Settings | None = None,
    as_of: str | None = None,
    destination: Path | None = None,
) -> Path | None:
    """Draw the MAE + Δ chart and write a PNG. Returns None when empty."""
    rows = _recompute_deltas(points)
    if not rows:
        return None

    cfg = cfg or settings
    cfg.meta_dir.mkdir(parents=True, exist_ok=True)
    out = destination or chart_path(cfg)

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.dates import DateFormatter, date2num
    from datetime import datetime

    dates = [datetime.strptime(row["as_of"], "%Y-%m-%d").date() for row in rows]
    x = date2num(dates)
    pre = [row["mae_preseason"] for row in rows]
    inn = [row["mae_inseason"] if row["mae_inseason"] is not None else float("nan") for row in rows]
    deltas = [
        row["delta_preseason"] if row["delta_preseason"] is not None else float("nan")
        for row in rows
    ]

    fig, (ax_mae, ax_delta) = plt.subplots(
        2,
        1,
        figsize=(10.5, 7.2),
        sharex=True,
        gridspec_kw={"height_ratios": [2.2, 1.0], "hspace": 0.08},
    )
    fig.patch.set_facecolor("#f3f4f6")
    for axis in (ax_mae, ax_delta):
        axis.set_facecolor("#f9fafb")
        axis.grid(True, axis="y", color="#e5e7eb", linewidth=0.8)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_color("#d1d5db")
        axis.spines["bottom"].set_color("#d1d5db")

    ax_mae.plot(
        x,
        pre,
        color="#1e3a5f",
        marker="o",
        markersize=6,
        linewidth=2.0,
        label="Pre-season MAE",
    )
    ax_mae.plot(
        x,
        inn,
        color="#c45c26",
        marker="s",
        markersize=5,
        linewidth=1.8,
        label="In-season MAE",
    )
    ax_mae.set_ylabel("MAE (wins vs banked)")
    ax_mae.set_title(
        f"NBA {season} win predictor — MAE over reported weeks",
        fontsize=13,
        fontweight="bold",
        color="#111827",
        pad=10,
    )
    ax_mae.legend(loc="upper left", frameon=False, fontsize=9)
    ymax = max(v for v in pre + [v for v in inn if not math.isnan(v)]) * 1.12
    ax_mae.set_ylim(0, max(3.0, ymax))

    for xi, yi, row in zip(x, pre, rows):
        if row["as_of"] in MIDWEEK_AS_OF:
            ax_mae.annotate(
                "mid-week",
                xy=(xi, yi),
                xytext=(0, 10),
                textcoords="offset points",
                ha="center",
                fontsize=7,
                color="#6b7280",
            )

    bar_x = [xi for xi, delta in zip(x, deltas) if not math.isnan(delta)]
    bar_h = [delta for delta in deltas if not math.isnan(delta)]
    bars = ax_delta.bar(bar_x, bar_h, width=3.2, color="#9a3412", alpha=0.85)
    ax_delta.axhline(0, color="#9ca3af", linewidth=0.8)
    ax_delta.set_ylabel("Δ pre-season MAE\n(vs prior report)")
    ax_delta.set_xlabel("Report as-of date")
    if bar_h:
        pad = max(0.08, max(abs(v) for v in bar_h) * 0.25)
        ax_delta.set_ylim(min(0, min(bar_h)) - pad * 0.2, max(bar_h) + pad)
    for bar, value in zip(bars, bar_h):
        ax_delta.text(
            bar.get_x() + bar.get_width() / 2,
            value + (0.02 if value >= 0 else -0.05),
            f"{value:+.2f}",
            ha="center",
            va="bottom" if value >= 0 else "top",
            fontsize=8,
            color="#7c2d12",
        )

    ax_delta.xaxis.set_major_formatter(DateFormatter("%b %d"))
    fig.autofmt_xdate(rotation=0, ha="center")

    footnote = (
        "Source: weekly win-predictor digests. "
        "MAE = mean abs error vs wins banked to date. "
        "11/11 is a mid-week send between Friday reports."
    )
    if as_of:
        footnote += f" Latest point: {as_of}."
    fig.text(0.06, 0.015, footnote, fontsize=8, color="#6b7280")

    fig.savefig(out, dpi=140, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    logger.info("Wrote MAE trend chart with %s points to %s", len(rows), out)
    return out
