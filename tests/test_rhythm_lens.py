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
from rhythm_lens.cli import detect_lang
from rhythm_lens.metrics import burstiness, compute_doc_metrics, cv
from rhythm_lens.metrics_latin import compute_doc_metrics as compute_doc_metrics_latin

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
    assert data[0]["lang"] == "ja"  # 日本語文書は自動判定でjaに落ちる
    # 単調な合成文書は中核指標のどれかがAI方向に振れる
    assert len(data[0]["core_ai_direction_flags"]) >= 1


# ---------------------------------------------------------------- EN / PT (v0.2.0)

MONOTONE_EN = "\n\n".join(
    "This is a sentence that has the same length as others here. "
    "This is a sentence that has the same shape as others here. "
    "This is a sentence that has the same rhythm as others here."
    for _ in range(5)
)

VARIED_EN = (
    "Short.\n\nBy contrast, this sentence stretches out much longer, winding through "
    "several clauses, adding commas along the way, and only then coming to rest.\n\n"
    "It continues. The next paragraph changes length again, so the rhythm of the prose "
    "starts to swing. What happens to the numbers then?\n\nA one-sentence paragraph.\n\n"
    "Mix it up again with a short one. Then place one more long sentence to push the "
    "overall variation upward before we stop. Done."
)

MONOTONE_PT = "\n\n".join(
    "Esta é uma frase que tem o mesmo tamanho das outras daqui. "
    "Esta é uma frase que tem a mesma forma das outras daqui. "
    "Esta é uma frase que tem o mesmo ritmo das outras daqui."
    for _ in range(5)
)

VARIED_PT = (
    "Curto.\n\nEm contraste, esta frase se estende por muito mais tempo, passando por "
    "várias orações, acrescentando vírgulas pelo caminho, e só então chegando ao fim.\n\n"
    "Continua. O próximo parágrafo muda de tamanho outra vez, e o ritmo do texto começa "
    "a oscilar. O que acontece com os números então?\n\nUm parágrafo de uma frase só.\n\n"
    "Misture de novo com uma curta. Depois coloque mais uma frase longa para aumentar a "
    "variação geral antes de parar. Fim."
)


@pytest.mark.parametrize("lang,mono,varied", [
    ("en", MONOTONE_EN, VARIED_EN),
    ("pt", MONOTONE_PT, VARIED_PT),
])
def test_latin_monotone_lower_than_varied(lang, mono, varied):
    m1 = compute_doc_metrics_latin(mono, lang)
    m2 = compute_doc_metrics_latin(varied, lang)
    assert m1["included"] and m2["included"]
    assert m1["burstiness_char"] < m2["burstiness_char"]
    assert m1["burstiness_syll"] < m2["burstiness_syll"]
    assert m1["sent_len_char_cv"] < m2["sent_len_char_cv"]


@pytest.mark.parametrize("lang,n_human,n_ai", [("en", 853, 349), ("pt", 403, 348)])
def test_latin_baseline_loads_and_evaluates(lang, n_human, n_ai):
    b = load_baseline(lang)
    assert b["lang"] == lang
    assert b["n_human_docs"] == n_human and b["n_ai_docs"] == n_ai
    assert b["core_metrics"] == [
        "burstiness_char", "burstiness_syll", "para_sent_cv", "sent_len_char_cv",
    ]
    for spec in b["metrics"].values():
        assert len(spec["human"]["percentiles"]) == 99
    varied = VARIED_EN if lang == "en" else VARIED_PT
    m = compute_doc_metrics_latin(varied, lang)
    rows = evaluate(m, b)
    keys = {r["key"] for r in rows}
    assert "burstiness_char" in keys and "burstiness_syll" in keys
    # 方向仮定なしの参考指標にはフラグが立たない
    comma = next(r for r in rows if r["key"] == "comma_per_sentence")
    assert comma["direction_ai"] is None and comma["flag"] is None


def test_detect_lang():
    assert detect_lang(MONOTONE) == "ja"
    assert detect_lang(VARIED) == "ja"
    assert detect_lang(MONOTONE_EN) == "en"
    assert detect_lang(VARIED_EN) == "en"
    assert detect_lang(MONOTONE_PT) == "pt"
    assert detect_lang(VARIED_PT) == "pt"


@pytest.mark.parametrize("lang,mono", [("en", MONOTONE_EN), ("pt", MONOTONE_PT)])
def test_cli_json_latin(tmp_path, lang, mono):
    f = tmp_path / "doc.md"
    f.write_text(mono, encoding="utf-8")
    env_src = str(Path(__file__).resolve().parent.parent / "src")
    # 自動判定と --lang 明示の両方で同じ判定になる
    for extra, source in ([], "auto"), (["--lang", lang], "manual"):
        out = subprocess.run(
            [sys.executable, "-m", "rhythm_lens.cli", str(f), "--json", *extra],
            capture_output=True, text=True,
            env={"PYTHONPATH": env_src, "PATH": "/usr/bin:/bin"},
        )
        assert out.returncode == 0
        data = json.loads(out.stdout)
        assert data[0]["included"] is True
        assert data[0]["lang"] == lang
        assert data[0]["lang_source"] == source
        # 単調な合成文書は中核指標のどれかがAI方向に振れる
        assert len(data[0]["core_ai_direction_flags"]) >= 1
