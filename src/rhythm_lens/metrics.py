"""日本語 Markdown 文書のリズム指標計測。

計測コードは論文 "Lexical and Rhythmic Fingerprints of Japanese
LLM-Generated Text" (DOI: 10.5281/zenodo.21413035) の
scripts/rhythm/rhythm_metrics.py と同一の定義を使う。
論文の実測分布 (baseline.json) と突合可能であることが本ツールの根拠なので、
指標定義をここだけ変えてはいけない。

指標定義の出典:
- burstiness B = (σ − μ) / (σ + μ):
    Goh & Barabási (2008) "Burstiness and memory in complex systems",
    EPL 81, 48002。文長系列への適用は coji/natural-japanese (MIT) に倣う。
- モーラ近似 (読みカタカナから小書き仮名を直前拍に併合):
    coji/natural-japanese の方式に準拠。読みは MeCab + unidic-lite の
    pron フィールド (feature index 9)。ッ・ー・ンは各1モーラ。
- 文分割 (。！？ + 改行) / 文長CV / 段落あたり文数CV / 体言止め判定:
    coji/natural-japanese の定義に準拠。
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

import MeCab

# ---------------------------------------------------------------- markdown preprocessing

FENCE_RE = re.compile(r"^(```|~~~)")
HEADING_RE = re.compile(r"^#{1,6}\s")
TABLE_RE = re.compile(r"^\s*\|")
HR_RE = re.compile(r"^\s*([-*_]\s*){3,}$")
LIST_RE = re.compile(r"^\s*(?:[-*+]\s+|\d{1,3}[.)]\s+)")
QUOTE_RE = re.compile(r"^\s*>+\s?")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
INLINE_CODE_RE = re.compile(r"`([^`]*)`")
HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>|<!--.*?-->", re.DOTALL)
URL_RE = re.compile(r"https?://\S+")
FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
JA_CHAR_RE = re.compile(r"[ぁ-んァ-ヶ一-龯々〆ヵヶ]")
SENT_SPLIT_RE = re.compile(r"[。！？]")

# モーラに数えない小書き仮名 (直前拍に併合)。
SMALL_KANA = set("ァィゥェォャュョヮ")

MIN_SENTENCES = 5  # これ未満の文書は判定対象外 (論文と同じ最小文数)


@dataclass
class Line:
    text: str
    is_list: bool


@dataclass
class Sentence:
    text: str
    is_list: bool


@dataclass
class Paragraph:
    sentences: list = field(default_factory=list)


def clean_inline(text: str) -> str:
    """インライン markdown 装飾を除去して本文テキストだけ残す。"""
    text = IMAGE_RE.sub("", text)
    text = LINK_RE.sub(r"\1", text)
    text = INLINE_CODE_RE.sub(r"\1", text)
    text = HTML_TAG_RE.sub("", text)
    text = URL_RE.sub("", text)
    text = text.replace("**", "").replace("__", "")
    return text.strip()


def parse_markdown(raw: str) -> list:
    """markdown → 段落リスト。コードブロック/見出し/表/罫線/frontmatter は除外。"""
    raw = FRONTMATTER_RE.sub("", raw)
    lines = raw.split("\n")
    blocks: list[list[Line]] = []
    cur: list[Line] = []
    in_fence = False
    for ln in lines:
        if FENCE_RE.match(ln.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped = ln.strip()
        if not stripped:
            if cur:
                blocks.append(cur)
                cur = []
            continue
        if HEADING_RE.match(stripped) or TABLE_RE.match(ln) or HR_RE.match(stripped):
            if cur:
                blocks.append(cur)
                cur = []
            continue
        is_list = bool(LIST_RE.match(ln))
        text = LIST_RE.sub("", ln) if is_list else ln
        text = QUOTE_RE.sub("", text)
        text = clean_inline(text)
        if text:
            cur.append(Line(text=text, is_list=is_list))
    if cur:
        blocks.append(cur)

    paragraphs: list[Paragraph] = []
    for block in blocks:
        para = Paragraph()
        for line in block:
            for seg in SENT_SPLIT_RE.split(line.text):
                seg = seg.strip()
                if seg and JA_CHAR_RE.search(seg):
                    para.sentences.append(Sentence(text=seg, is_list=line.is_list))
        if para.sentences:
            paragraphs.append(para)
    return paragraphs


# ---------------------------------------------------------------- mecab helpers

def _make_tagger() -> MeCab.Tagger:
    """unidic-lite を明示指定した Tagger。

    論文環境ではシステム既定が unidic-lite だったが、配布 CLI では
    環境差でIPA辞書等に落ちると pron の位置 (index 9) が壊れるため明示する。
    """
    try:
        import unidic_lite
        return MeCab.Tagger(f'-d "{unidic_lite.DICDIR}"')
    except ImportError:
        return MeCab.Tagger()


_tagger = _make_tagger()

PRON_INDEX = 9  # unidic: [pos1,pos2,pos3,pos4,cType,cForm,lForm,lemma,orth,pron,...]
PUNCT_POS = {"補助記号", "記号", "空白"}


def tokenize(sentence: str):
    """(surface, pos1, pron) のリストを返す。"""
    out = []
    node = _tagger.parseToNode(sentence)
    while node:
        if node.surface:
            f = node.feature.split(",")
            pos1 = f[0]
            pron = f[PRON_INDEX] if len(f) > PRON_INDEX else ""
            if pron == "*":
                pron = ""
            out.append((node.surface, pos1, pron))
        node = node.next
    return out


def mora_count(tokens) -> int:
    """読みカタカナからモーラ数を近似。読みが無い token (英語・記号) は0モーラ。"""
    n = 0
    for _, pos1, pron in tokens:
        if pos1 in PUNCT_POS:
            continue
        for ch in pron:
            if ch in SMALL_KANA:
                continue
            n += 1
    return n


TRAILING_CLUTTER = set("」』）)】＞>”\"'…‥・：:；;、，,")


def final_morphemes(tokens):
    """文末の実質形態素 (句読点・括弧類を除く)。"""
    return [t for t in tokens if t[1] not in PUNCT_POS and t[0] not in TRAILING_CLUTTER]


# ---------------------------------------------------------------- metrics

def cv(values) -> float:
    m = statistics.mean(values)
    if m == 0:
        return float("nan")
    return statistics.pstdev(values) / m


def burstiness(values) -> float:
    """Goh & Barabási (2008) burstiness parameter B = (σ−μ)/(σ+μ)。σ は母標準偏差。"""
    m = statistics.mean(values)
    s = statistics.pstdev(values)
    if (s + m) == 0:
        return float("nan")
    return (s - m) / (s + m)


def compute_doc_metrics(raw: str) -> dict:
    """1文書の全リズム指標。論文 rhythm_metrics.py と同一のキー・定義。"""
    paragraphs = parse_markdown(raw)
    sentences = [s for p in paragraphs for s in p.sentences]
    prose = [s for s in sentences if not s.is_list]

    row: dict = {
        "n_paragraphs": len(paragraphs),
        "n_sentences": len(sentences),
        "n_sentences_prose": len(prose),
    }
    if len(sentences) < MIN_SENTENCES:
        row["included"] = 0
        return row
    row["included"] = 1

    char_lens = [len(s.text.replace(" ", "").replace("　", "")) for s in sentences]
    tokenized = [tokenize(s.text) for s in sentences]
    mora_lens = [mora_count(t) for t in tokenized]

    row["sent_len_char_mean"] = statistics.mean(char_lens)
    row["sent_len_char_sd"] = statistics.pstdev(char_lens)
    row["sent_len_char_cv"] = cv(char_lens)
    row["sent_len_mora_mean"] = statistics.mean(mora_lens)
    row["sent_len_mora_sd"] = statistics.pstdev(mora_lens)
    row["sent_len_mora_cv"] = cv(mora_lens)

    row["burstiness_char"] = burstiness(char_lens)
    row["burstiness_mora"] = burstiness(mora_lens)

    if len(paragraphs) >= 3:
        row["para_sent_cv"] = cv([len(p.sentences) for p in paragraphs])
    else:
        row["para_sent_cv"] = float("nan")

    commas = [s.text.count("、") + s.text.count("，") for s in sentences]
    row["comma_per_sentence"] = statistics.mean(commas)

    full_text = "".join(s.text for s in sentences)
    row["dewanaku_per_sentence"] = full_text.count("ではなく") / len(sentences)

    # 体言止め率: 地の文のみ (リスト項目は書式上名詞終わりが普通のため)
    if len(prose) >= MIN_SENTENCES:
        prose_tok = [tokenize(s.text) for s in prose]
        finals = [final_morphemes(t) for t in prose_tok]
        finals = [f for f in finals if f]
        if finals:
            taigen = sum(1 for f in finals if f[-1][1] == "名詞")
            row["taigendome_rate"] = taigen / len(finals)
        else:
            row["taigendome_rate"] = float("nan")
    else:
        row["taigendome_rate"] = float("nan")

    return row
