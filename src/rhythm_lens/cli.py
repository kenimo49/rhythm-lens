"""rhythm-lens CLI — 日本語 Markdown のリズムを論文実測分布と照合する。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .baseline import evaluate, load_baseline
from .metrics import MIN_SENTENCES, compute_doc_metrics

LABELS = {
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

ADVICE = {
    "burstiness_char": "文の長短の振れ幅を大きく (短文を混ぜる/長文を分けない)",
    "burstiness_mora": "音数の振れ幅を大きく (読み上げたときの拍で変化をつける)",
    "para_sent_cv": "段落サイズを揃えすぎない (1文段落や長い段落を混ぜる)",
    "sent_len_char_cv": "文長のばらつきを増やす",
    "dewanaku_per_sentence": "「〜ではなく」構文を減らす",
}


def flag_mark(flag):
    return {"strong": "⚠⚠", "mild": "⚠"}.get(flag, "")


def _width(s: str) -> int:
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s: str, width: int) -> str:
    return s + " " * max(0, width - _width(s))


def render_report(path: str, metrics: dict, rows: list, baseline: dict, show_all: bool) -> str:
    lines = []
    lines.append(
        f"{path} — {metrics['n_sentences']}文 / {metrics['n_paragraphs']}段落"
        f" (地の文 {metrics['n_sentences_prose']}文)"
    )
    if not metrics.get("included"):
        lines.append(f"  文数が{MIN_SENTENCES}未満のため判定対象外です")
        return "\n".join(lines)

    core = baseline["core_metrics"]
    by_key = {r["key"]: r for r in rows}
    order = core + [k for k in LABELS if k not in core]
    shown = order if show_all else core + ["dewanaku_per_sentence", "taigendome_rate", "comma_per_sentence"]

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
        lines.append(f"  {pad(LABELS[key], 24)} {r['value']:>8.3f}  {pad(pos, 16)} {note}")

    core_flags = [by_key[k] for k in core if k in by_key and by_key[k]["flag"]]
    lines.append("")
    if len(core_flags) == 0:
        lines.append("  総合: ✓ 中核4指標すべて人間帯域です")
    elif len(core_flags) <= 2:
        lines.append(f"  総合: ⚠ 中核4指標のうち{len(core_flags)}つがAI方向です (単調化の兆候)")
    else:
        lines.append(f"  総合: ⚠⚠ 中核4指標のうち{len(core_flags)}つがAI方向です (AI帯域のリズム)")
    for r in core_flags:
        advice = ADVICE.get(r["key"])
        if advice:
            lines.append(f"    → {advice}")
    dw = by_key.get("dewanaku_per_sentence")
    if dw and dw["flag"]:
        lines.append(f"    → {ADVICE['dewanaku_per_sentence']}")

    lines.append("")
    lines.append(
        f"  根拠: 人間{baseline['n_human_docs']}記事×AI {baseline['n_ai_docs']}文書の実測分布"
        f" (Imoto 2026, DOI {baseline['doi']})"
    )
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="rhythm-lens",
        description="日本語Markdownのリズム (文長の揺れ・段落構造) を、"
        "7 LLM×350文書 vs 人間696記事の実測分布と照合するCLI。",
    )
    ap.add_argument("files", nargs="+", help="対象のMarkdown/テキストファイル")
    ap.add_argument("--json", action="store_true", help="機械可読なJSONで出力")
    ap.add_argument("--all", action="store_true", help="全12指標を表示")
    args = ap.parse_args(argv)

    baseline = load_baseline()
    results = []
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            print(f"rhythm-lens: {f}: ファイルがありません", file=sys.stderr)
            return 2
        raw = p.read_text(encoding="utf-8", errors="replace")
        metrics = compute_doc_metrics(raw)
        rows = evaluate(metrics, baseline) if metrics.get("included") else []
        results.append({"file": f, "metrics": metrics, "evaluation": rows})

    if args.json:
        core = set(baseline["core_metrics"])
        out = []
        for r in results:
            core_flags = [e["key"] for e in r["evaluation"] if e["flag"] and e["key"] in core]
            out.append({
                "file": r["file"],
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
        print(render_report(r["file"], r["metrics"], r["evaluation"], baseline, args.all))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
