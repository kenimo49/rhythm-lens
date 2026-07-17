"""rhythm-lens の基本テスト。

計測定義そのものの正しさは論文 repo 側で検証済み (CSVとの突合)。
ここでは CLI パッケージとしての振る舞いを見る。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from rhythm_lens.baseline import evaluate, load_baseline, percentile_of
from rhythm_lens.metrics import burstiness, compute_doc_metrics, cv

MONOTONE = "\n\n".join(
    "これは同じ長さの文をただ並べた段落です。これは同じ長さの文をただ並べた文章です。"
    "これは同じ長さの文をただ並べた例文です。"
    for _ in range(5)
)

VARIED = (
    "短い。\n\nそれに対してこちらはかなり長く引き延ばした一文で、読点も挟みながら、"
    "ゆっくりと展開していく構造を持っています。\n\n続けます。次の段落はまた長さが変わり、"
    "文のリズムに揺れが生まれるように書いてあります。すると数値はどうなるでしょうか。"
    "\n\n一文だけの段落。\n\nさらに長短を混ぜて、短文。そして長めの文をもう一度置いて全体の"
    "ばらつきを引き上げておきます。終わり。"
)


def test_burstiness_monotone_lower_than_varied():
    m1 = compute_doc_metrics(MONOTONE)
    m2 = compute_doc_metrics(VARIED)
    assert m1["included"] and m2["included"]
    assert m1["burstiness_char"] < m2["burstiness_char"]
    assert m1["sent_len_char_cv"] < m2["sent_len_char_cv"]


def test_short_doc_excluded():
    m = compute_doc_metrics("一文だけです。")
    assert m["included"] == 0


def test_frontmatter_and_code_ignored():
    raw = "---\ntitle: x\n---\n\n本文です。二文目です。三文目です。四文目です。五文目です。\n\n```\nprint('コードは無視')\n```\n"
    m = compute_doc_metrics(raw)
    assert m["n_sentences"] == 5


def test_burstiness_regular_sequence_negative():
    assert burstiness([10, 10, 10, 10]) == -1.0
    assert cv([10, 10, 10, 10]) == 0.0


def test_percentile_lookup_bounds():
    grid = list(range(1, 100))  # 1..99
    assert percentile_of(-5, grid) == 1.0
    assert percentile_of(500, grid) == 99.0
    assert 49 <= percentile_of(50, grid) <= 51


def test_baseline_loads_and_evaluates():
    b = load_baseline()
    assert b["n_human_docs"] == 696 and b["n_ai_docs"] == 350
    m = compute_doc_metrics(VARIED)
    rows = evaluate(m, b)
    keys = {r["key"] for r in rows}
    assert "burstiness_char" in keys


def test_cli_json(tmp_path):
    f = tmp_path / "doc.md"
    f.write_text(MONOTONE, encoding="utf-8")
    env_src = str(Path(__file__).resolve().parent.parent / "src")
    out = subprocess.run(
        [sys.executable, "-m", "rhythm_lens.cli", str(f), "--json"],
        capture_output=True, text=True, env={"PYTHONPATH": env_src, "PATH": "/usr/bin:/bin"},
    )
    assert out.returncode == 0
    data = json.loads(out.stdout)
    assert data[0]["included"] is True
    # 単調な合成文書は中核指標のどれかがAI方向に振れる
    assert len(data[0]["core_ai_direction_flags"]) >= 1
