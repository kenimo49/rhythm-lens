"""rhythm-lens CLI — Markdown のリズムを実測分布と照合する (ja/en/pt)。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .baseline import evaluate, load_baseline
from .metrics import JA_CHAR_RE, MIN_SENTENCES
from .metrics import compute_doc_metrics as compute_doc_metrics_ja
from .metrics_latin import compute_doc_metrics as compute_doc_metrics_latin

LABELS_JA = {
    "burstiness_char": "burstiness (文字)",
    "burstiness_mora": "burstiness (モーラ)",
    "para_sent_cv": "段落あたり文数のCV",
    "sent_len_char_cv": "文長CV (文字)",
    "sent_len_mora_cv": "文長CV (モーラ)",
    "sent_len_char_mean": "平均文長 (文字)",
    "sent_len_mora_mean": "平均文長 (モーラ)",
    "sent_len_char_sd": "文長SD (文字)",
    "sent_len_mora_sd": "文長SD (モーラ)",
    "taigendome_rate": "体言止め率 (地の文)",
    "dewanaku_per_sentence": "「ではなく」/文",
    "comma_per_sentence": "読点/文",
}

LABELS_LATIN = {
    "burstiness_char": "burstiness (文字)",
    "burstiness_syll": "burstiness (音節)",
    "burstiness_word": "burstiness (語)",
    "para_sent_cv": "段落あたり文数のCV",
    "sent_len_char_cv": "文長CV (文字)",
    "sent_len_syll_cv": "文長CV (音節)",
    "sent_len_word_cv": "文長CV (語)",
    "sent_len_char_mean": "平均文長 (文字)",
    "sent_len_syll_mean": "平均文長 (音節)",
    "sent_len_word_mean": "平均文長 (語)",
    "sent_len_char_sd": "文長SD (文字)",
    "sent_len_syll_sd": "文長SD (音節)",
    "sent_len_word_sd": "文長SD (語)",
    "comma_per_sentence": "カンマ/文",
}

ADVICE_JA = {
    "burstiness_char": "文の長短の振れ幅を大きく (短文を混ぜる/長文を分けない)",
    "burstiness_mora": "音数の振れ幅を大きく (読み上げたときの拍で変化をつける)",
    "para_sent_cv": "段落サイズを揃えすぎない (1文段落や長い段落を混ぜる)",
    "sent_len_char_cv": "文長のばらつきを増やす",
    "dewanaku_per_sentence": "「〜ではなく」構文を減らす",
}

ADVICE_LATIN = {
    "burstiness_char": "文の長短の振れ幅を大きく (短文を混ぜる/長文を分けない)",
    "burstiness_syll": "音節数の振れ幅を大きく (読み上げたときの拍で変化をつける)",
    "burstiness_word": "語数の振れ幅を大きく (短い文を恐れない)",
    "para_sent_cv": "段落サイズを揃えすぎない (1文段落や長い段落を混ぜる)",
    "sent_len_char_cv": "文長のばらつきを増やす",
}

# 非中核だがデフォルト表示する参考指標 (JA は v0.1.0 と同一)
EXTRA_SHOWN = {
    "ja": ["dewanaku_per_sentence", "taigendome_rate", "comma_per_sentence"],
    "en": ["burstiness_word", "sent_len_word_cv", "comma_per_sentence"],
    "pt": ["burstiness_word", "sent_len_word_cv", "comma_per_sentence"],
}

LANG_NAMES = {"ja": "日本語", "en": "英語", "pt": "ポルトガル語"}

# ---------------------------------------------------------------- language detection

# PT 固有のダイアクリティクス (ã õ ç) と高頻度機能語。EN との判別用。
PT_MARKER_RE = re.compile(
    r"[ãõçÃÕÇ]"
    r"|ção\b|ções\b|ssão\b"
    r"|\b(?:não|você|vocês|também|são|está|estão|isso|essa|esse|uma|para|como|mais"
    r"|muito|porque|quando|fazer|pode|até|já|é)\b",
    re.IGNORECASE,
)


def detect_lang(raw: str) -> str:
    """簡易言語判定。日本語文字が3%以上→ja、PT固有マーカーが濃い→pt、それ以外→en。

    誤判定は --lang で上書きできる (判定結果はレポートに明示される)。
    """
    non_space = [c for c in raw if not c.isspace()]
    if non_space:
        ja = sum(1 for c in non_space if JA_CHAR_RE.match(c))
        if ja / len(non_space) >= 0.03:
            return "ja"
    n_words = len(raw.split())
    hits = len(PT_MARKER_RE.findall(raw))
    if n_words and hits >= 3 and hits / n_words >= 0.02:
        return "pt"
    return "en"


def compute_metrics(raw: str, lang: str) -> dict:
    if lang == "ja":
        return compute_doc_metrics_ja(raw)
    return compute_doc_metrics_latin(raw, lang)


# ---------------------------------------------------------------- report rendering

def flag_mark(flag):
    return {"strong": "⚠⚠", "mild": "⚠"}.get(flag, "")


def _width(s: str) -> int:
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s: str, width: int) -> str:
    return s + " " * max(0, width - _width(s))


def evidence_line(baseline: dict, lang: str) -> str:
    base = (
        f"  根拠: 人間{baseline['n_human_docs']}記事×AI {baseline['n_ai_docs']}文書の実測分布"
        f" (Imoto 2026, DOI {baseline['doi']}"
    )
    if lang == "ja":
        return base + ")"
    return base + f"; {lang.upper()} baseline: Imoto 2026, DOI 10.5281/zenodo.21424903)"


def render_report(path: str, metrics: dict, rows: list, baseline: dict, show_all: bool,
                  lang: str, lang_source: str) -> str:
    labels = LABELS_JA if lang == "ja" else LABELS_LATIN
    advice = ADVICE_JA if lang == "ja" else ADVICE_LATIN

    lines = []
    lang_note = "自動判定" if lang_source == "auto" else "指定"
    lines.append(
        f"{path} — {metrics['n_sentences']}文 / {metrics['n_paragraphs']}段落"
        f" (地の文 {metrics['n_sentences_prose']}文)"
        f" [言語: {lang} ({lang_note})]"
    )
    if lang_source == "auto":
        lines.append(f"  ※ {LANG_NAMES[lang]}として判定しました。違う場合は --lang ja|en|pt で指定してください")
    if not metrics.get("included"):
        lines.append(f"  文数が{MIN_SENTENCES}未満のため判定対象外です")
        return "\n".join(lines)

    core = baseline["core_metrics"]
    by_key = {r["key"]: r for r in rows}
    order = core + [k for k in labels if k not in core]
    shown = order if show_all else core + EXTRA_SHOWN[lang]

    lines.append("")
    lines.append(f"  {pad('指標', 24)} {'値':>8}  {pad('人間分布での位置', 16)} 判定")
    for key in shown:
        r = by_key.get(key)
        if r is None:
            continue
        pct = r["human_pct"]
        pos = f"下位{pct:.0f}%" if pct <= 50 else f"上位{100 - pct:.0f}%"
        mark = flag_mark(r["flag"])
        note = ""
        if r["flag"]:
            note = f"{mark} AI方向 (AI中央値 {r['ai_median']:.3f})"
        lines.append(f"  {pad(labels[key], 24)} {r['value']:>8.3f}  {pad(pos, 16)} {note}")

    core_flags = [by_key[k] for k in core if k in by_key and by_key[k]["flag"]]
    lines.append("")
    if len(core_flags) == 0:
        lines.append("  総合: ✓ 中核4指標すべて人間帯域です")
    elif len(core_flags) <= 2:
        lines.append(f"  総合: ⚠ 中核4指標のうち{len(core_flags)}つがAI方向です (単調化の兆候)")
    else:
        lines.append(f"  総合: ⚠⚠ 中核4指標のうち{len(core_flags)}つがAI方向です (AI帯域のリズム)")
    for r in core_flags:
        a = advice.get(r["key"])
        if a:
            lines.append(f"    → {a}")
    if lang == "ja":
        dw = by_key.get("dewanaku_per_sentence")
        if dw and dw["flag"]:
            lines.append(f"    → {ADVICE_JA['dewanaku_per_sentence']}")

    lines.append("")
    lines.append(evidence_line(baseline, lang))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="rhythm-lens",
        description="Markdownのリズム (文長の揺れ・段落構造) を、"
        "人間/AIの実測分布と照合するCLI。"
        "日本語 (7 LLM×350文書 vs 人間696記事)・英語 (AI 349 vs Dev.to 853記事)・"
        "ポルトガル語 (AI 348 vs TabNews 403記事) に対応。",
    )
    ap.add_argument("files", nargs="+", help="対象のMarkdown/テキストファイル")
    ap.add_argument("--lang", choices=["ja", "en", "pt"], default=None,
                    help="対象言語 (省略時はファイルごとに自動判定)")
    ap.add_argument("--json", action="store_true", help="機械可読なJSONで出力")
    ap.add_argument("--all", action="store_true", help="全指標を表示")
    args = ap.parse_args(argv)

    baselines: dict = {}
    results = []
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            print(f"rhythm-lens: {f}: ファイルがありません", file=sys.stderr)
            return 2
        raw = p.read_text(encoding="utf-8", errors="replace")
        if args.lang:
            lang, lang_source = args.lang, "manual"
        else:
            lang, lang_source = detect_lang(raw), "auto"
        if lang not in baselines:
            baselines[lang] = load_baseline(lang)
        metrics = compute_metrics(raw, lang)
        rows = evaluate(metrics, baselines[lang]) if metrics.get("included") else []
        results.append({
            "file": f, "lang": lang, "lang_source": lang_source,
            "metrics": metrics, "evaluation": rows,
        })

    if args.json:
        out = []
        for r in results:
            core = set(baselines[r["lang"]]["core_metrics"])
            core_flags = [e["key"] for e in r["evaluation"] if e["flag"] and e["key"] in core]
            out.append({
                "file": r["file"],
                "lang": r["lang"],
                "lang_source": r["lang_source"],
                "included": bool(r["metrics"].get("included")),
                "n_sentences": r["metrics"].get("n_sentences"),
                "core_ai_direction_flags": core_flags,
                "evaluation": r["evaluation"],
            })
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    for i, r in enumerate(results):
        if i:
            print()
        print(render_report(r["file"], r["metrics"], r["evaluation"],
                            baselines[r["lang"]], args.all, r["lang"], r["lang_source"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
