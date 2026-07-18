"""実測分布 (baseline*.json) に対するパーセンタイル照合。

- baseline.json (ja): kenimo49/llm-text-fingerprints-ja の
  results/rhythm/rhythm_metrics.csv (人間696 + AI 350文書) から
  scripts/build_baseline.py で生成した凍結データ。
- baseline_en.json / baseline_pt.json: iris-lab exp029
  (029-cross-lingual-rhythm) の results/rhythm_metrics_{en,pt}.csv
  (EN: 人間853 [Dev.to] + AI 349 / PT: 人間403 [TabNews] + AI 348) から
  scripts/build_baseline_latin.py で生成した凍結データ。
"""

from __future__ import annotations

import json
from bisect import bisect_left
from importlib import resources

_BASELINE_FILES = {
    "ja": "data/baseline.json",
    "en": "data/baseline_en.json",
    "pt": "data/baseline_pt.json",
}


def load_baseline(lang: str = "ja") -> dict:
    try:
        name = _BASELINE_FILES[lang]
    except KeyError:
        raise ValueError(f"unsupported lang: {lang!r} (expected 'ja', 'en' or 'pt')") from None
    with resources.files("rhythm_lens").joinpath(name).open(encoding="utf-8") as fh:
        return json.load(fh)


def percentile_of(value: float, grid: list) -> float:
    """1〜99パーセンタイルの値グリッドに対する value の位置 (0〜100)。

    grid[i] = (i+1) パーセンタイル点。線形補間で連続値を返す。
    """
    if value <= grid[0]:
        return 1.0
    if value >= grid[-1]:
        return 99.0
    i = bisect_left(grid, value)
    lo, hi = grid[i - 1], grid[i]
    if hi == lo:
        return float(i + 1)
    frac = (value - lo) / (hi - lo)
    return float(i) + frac  # grid[i-1] は i パーセンタイル点


def evaluate(metrics: dict, baseline: dict) -> list:
    """計測値を baseline と照合し、指標ごとの判定行を返す。

    返り値の各行:
      key, value, human_pct (人間分布での位置 0-100),
      direction_ai ("lower"/"higher"/None), flag ("strong"/"mild"/None),
      cohens_d, human_median, ai_median
    """
    rows = []
    for key, spec in baseline["metrics"].items():
        if key not in metrics:
            continue
        v = metrics[key]
        if v is None or v != v:  # NaN
            continue
        pct = percentile_of(v, spec["human"]["percentiles"])
        direction = spec.get("direction_ai")
        flag = None
        if direction == "lower":
            if pct <= 10:
                flag = "strong"
            elif pct <= 25:
                flag = "mild"
        elif direction == "higher":
            if pct >= 90:
                flag = "strong"
            elif pct >= 75:
                flag = "mild"
        rows.append({
            "key": key,
            "value": v,
            "human_pct": pct,
            "direction_ai": direction,
            "flag": flag,
            "cohens_d": spec.get("cohens_d"),
            "human_median": spec["human"]["percentiles"][49],
            "ai_median": spec["ai"]["median"],
        })
    return rows
