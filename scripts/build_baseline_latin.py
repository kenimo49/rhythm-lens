#!/usr/bin/env python3
"""exp029 の rhythm_metrics_{en,pt}.csv から baseline_en.json / baseline_pt.json を生成する。

使い方:
  python3 scripts/build_baseline_latin.py en ~/repos/iris-lab/experiments/029-cross-lingual-rhythm/results/rhythm_metrics_en.csv
  python3 scripts/build_baseline_latin.py pt ~/repos/iris-lab/experiments/029-cross-lingual-rhythm/results/rhythm_metrics_pt.csv

再現性: 入力 CSV は iris-lab exp029 (029-cross-lingual-rhythm) の実測データ。
計測コードは src/rhythm_lens/metrics_latin.py と同一 (exp029 scripts/rhythm_metrics_ml.py)。
乱数依存なし (パーセンタイルは決定的)。JA 版 build_baseline.py と同型のフォーマットで出力する。
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "src" / "rhythm_lens" / "data"

# AI方向 (exp029 summary_cross_lingual.md の方向一致判定):
#   lower = AI は人間より低い。EN/PT とも burstiness 3種と文長CV 3種は raw d<0 が 7/7 モデル、
#   para_sent_cv は EN 6/7 / PT 4/7 (pooled d は EN -0.54 / PT -0.34 で弱い)。
#   None = 方向を仮定しない参考指標 (パーセンタイル表示のみ、AI方向フラグを立てない)。
#   comma_per_sentence は言語で符号が逆転 (EN +0.45 / PT -0.83) するため方向仮定なし。
#   mean/sd 系は exp029 で方向一致検定の対象外のため方向仮定なし。
DIRECTIONS = {
    "burstiness_char": "lower",
    "burstiness_word": "lower",
    "burstiness_syll": "lower",
    "sent_len_char_cv": "lower",
    "sent_len_word_cv": "lower",
    "sent_len_syll_cv": "lower",
    "para_sent_cv": "lower",
    "sent_len_char_mean": None,
    "sent_len_word_mean": None,
    "sent_len_syll_mean": None,
    "sent_len_char_sd": None,
    "sent_len_word_sd": None,
    "sent_len_syll_sd": None,
    "comma_per_sentence": None,
}

# CLI が主表示する中核単調化指標 (JA 版と対称: burstiness_syll がモーラの対応物)
CORE = ["burstiness_char", "burstiness_syll", "para_sent_cv", "sent_len_char_cv"]

SOURCES = {
    "en": {
        "source": "iris-lab exp029 (029-cross-lingual-rhythm) results/rhythm_metrics_en.csv",
        "human_corpus": "Dev.to top articles 2019-01..2022-10 (pre-ChatGPT)",
        "ai_corpus": "7 LLMs (claude-haiku-4-5 / claude-sonnet-5 / claude-opus-4-8 / gpt-3.5-turbo / gpt-4o / gpt-oss-20b / llama3.2-1b)",
    },
    "pt": {
        "source": "iris-lab exp029 (029-cross-lingual-rhythm) results/rhythm_metrics_pt.csv",
        "human_corpus": "TabNews posts 2022-05..2022-11-29 (pre-ChatGPT)",
        "ai_corpus": "7 LLMs (claude-haiku-4-5 / claude-sonnet-5 / claude-opus-4-8 / gpt-3.5-turbo / gpt-4o / gpt-oss-20b / llama3.2-1b)",
    },
}


def percentile_grid(values: list) -> list:
    """1〜99パーセンタイル点 (statistics.quantiles n=100, inclusive)。JA版と同一。"""
    return [round(q, 6) for q in statistics.quantiles(values, n=100, method="inclusive")]


def cohens_d(ai: list, hu: list) -> float:
    ma, mh = statistics.mean(ai), statistics.mean(hu)
    va, vh = statistics.variance(ai), statistics.variance(hu)
    na, nh = len(ai), len(hu)
    pooled = math.sqrt(((na - 1) * va + (nh - 1) * vh) / (na + nh - 2))
    return (ma - mh) / pooled


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in ("en", "pt"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    lang = sys.argv[1]
    csv_path = Path(sys.argv[2]).expanduser()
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
        "lang": lang,
        "source": SOURCES[lang]["source"],
        "doi": "10.5281/zenodo.21413035",
        "note": (
            f"Generated deterministically by scripts/build_baseline_latin.py from {csv_path.name} "
            "(iris-lab exp029 cross-lingual rhythm study; measurement code = "
            "src/rhythm_lens/metrics_latin.py = exp029 scripts/rhythm_metrics_ml.py). "
            f"Human corpus: {SOURCES[lang]['human_corpus']}. AI corpus: {SOURCES[lang]['ai_corpus']}. "
            "DOI above is the JA rhythm paper establishing the method; "
            f"{lang.upper()} baseline paper: Rhythmic Monotonization in LLM-Generated Text Is Cross-Lingual, DOI 10.5281/zenodo.21424903."
        ),
        "n_human_docs": sum(1 for r in rows if r["group"] == "human"),
        "n_ai_docs": sum(1 for r in rows if r["group"] == "ai"),
        "core_metrics": CORE,
        "metrics": metrics,
    }
    out = DATA_DIR / f"baseline_{lang}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(baseline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out} (human {baseline['n_human_docs']} / ai {baseline['n_ai_docs']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
