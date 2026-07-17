#!/usr/bin/env python3
"""論文 repo の rhythm_metrics.csv から baseline.json を生成する。

使い方:
  python3 scripts/build_baseline.py ~/repos/llm-text-fingerprints-ja/results/rhythm/rhythm_metrics.csv

再現性: 入力 CSV は DOI 10.5281/zenodo.21413035 の公開データ。
乱数依存なし (パーセンタイルは決定的)。
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "rhythm_lens" / "data" / "baseline.json"

# AI方向 (論文 Table 3 の Cohen's d 符号): lower = AIは人間より低い
DIRECTIONS = {
    "burstiness_char": "lower",
    "burstiness_mora": "lower",
    "para_sent_cv": "lower",
    "sent_len_char_cv": "lower",
    "sent_len_mora_cv": "lower",
    "taigendome_rate": "lower",
    "sent_len_char_mean": "lower",
    "sent_len_mora_mean": "lower",
    "sent_len_char_sd": "lower",
    "sent_len_mora_sd": "lower",
    "dewanaku_per_sentence": "higher",
    "comma_per_sentence": "higher",
}

# CLI が主表示する中核単調化指標 (論文の上位効果量4つ + ではなく)
CORE = ["burstiness_char", "burstiness_mora", "para_sent_cv", "sent_len_char_cv"]


def percentile_grid(values: list) -> list:
    """1〜99パーセンタイル点 (statistics.quantiles n=100, inclusive)。"""
    return [round(q, 6) for q in statistics.quantiles(values, n=100, method="inclusive")]


def cohens_d(ai: list, hu: list) -> float:
    ma, mh = statistics.mean(ai), statistics.mean(hu)
    va, vh = statistics.variance(ai), statistics.variance(hu)
    na, nh = len(ai), len(hu)
    pooled = math.sqrt(((na - 1) * va + (nh - 1) * vh) / (na + nh - 2))
    return (ma - mh) / pooled


def main() -> int:
    csv_path = Path(sys.argv[1]).expanduser()
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    rows = [r for r in rows if r["included"] == "1"]

    metrics = {}
    for key, direction in DIRECTIONS.items():
        hu = [float(r[key]) for r in rows if r["group"] == "human" and r[key] != ""]
        ai = [float(r[key]) for r in rows if r["group"] == "ai" and r[key] != ""]
        metrics[key] = {
            "direction_ai": direction,
            "cohens_d": round(cohens_d(ai, hu), 3),
            "human": {
                "n": len(hu),
                "mean": round(statistics.mean(hu), 6),
                "sd": round(statistics.stdev(hu), 6),
                "percentiles": percentile_grid(hu),
            },
            "ai": {
                "n": len(ai),
                "mean": round(statistics.mean(ai), 6),
                "median": round(statistics.median(ai), 6),
            },
        }

    baseline = {
        "source": "kenimo49/llm-text-fingerprints-ja results/rhythm/rhythm_metrics.csv",
        "doi": "10.5281/zenodo.21413035",
        "n_human_docs": sum(1 for r in rows if r["group"] == "human"),
        "n_ai_docs": sum(1 for r in rows if r["group"] == "ai"),
        "core_metrics": CORE,
        "metrics": metrics,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(baseline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT} (human {baseline['n_human_docs']} / ai {baseline['n_ai_docs']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
