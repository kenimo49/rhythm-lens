"""EN / PT-BR Markdown 文書のリズム指標計測。

計測コードは cross-lingual 実験 (iris-lab exp029) の
scripts/rhythm_metrics_ml.py と同一の定義を使う。exp029 の実測分布
(baseline_en.json / baseline_pt.json) と突合可能であることが根拠なので、
指標定義をここだけ変えてはいけない。exp029 の正本はさらに JA 論文
(DOI: 10.5281/zenodo.21413035) の scripts/rhythm/rhythm_metrics.py であり、
言語非依存部分はそこと同一定義。

正本 (JA rhythm_metrics.py) と同一 (言語非依存):
- Markdown前処理 (コードフェンス/見出し/表/罫線/リスト/引用/リンク/画像/
  インラインコード/HTMLタグ/URL の扱い) — 正本 parse_markdown / clean_inline を
  そのまま移植
- burstiness B = (σ − μ) / (σ + μ)  [Goh & Barabási 2008、σ=母標準偏差 pstdev]
- CV = pstdev / mean
- MIN_SENTENCES = 5 (未満は included=0)
- para_sent_cv は段落数 >= 3 のときのみ (正本と同一)
- 文字長は空白 (半角/全角) を除いた文字数

言語適応 (正本からの意図した置換):
- 文分割: [。！？] → [.!?] + 略語ガード (regex 自前実装)。
  pysbd 0.3.4 は pip で導入可能だが PT 非対応 (LANGUAGE_CODES に 'pt' なし) の
  ため、EN/PT で分割方式を揃える目的で両言語とも自前 regex を使う。
  ガード対象: 省略記号 (...)、小数点/バージョン表記 (3.14 / v1.2)、
  EN/PT 略語 (Mr. / Dr. / etc. / e.g. / Sr. / Sra. / pág. など)。
  既知の限界: 文末が略語で終わる場合 ("..., etc. The next ...") は
  次の文と結合される (略語ガードの標準的トレードオフ)。
- 文フィルタ: JA_CHAR_RE (日本語文字を含む行のみ) → LATIN_CHAR_RE
  (ラテン文字 [A-Za-z + Latin-1/Extended アクセント付き] を含む行のみ)
- モーラ近似 → 音節近似: pyphen (en_US / pt_BR) のハイフネーション位置数 + 1。
  ラテン文字を含まないトークン (数字・記号のみ) は 1 音節扱い。
- 読点 → カンマ: comma_per_sentence は "," (ASCII) を数える
  (全角 "，" も混入ガードとして数える)
- 追加指標: burstiness_word / sent_len_word_cv (EN/PT は語数が自然な単位)

落とした指標 (日本語固有 / MeCab依存): 体言止め率・「ではなく」率・
文末bigram TTR・モーラ系列。

インターフェース: compute_doc_metrics(raw_text, lang) -> dict   (lang: "en" | "pt")
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from functools import lru_cache

import pyphen

# ---------------------------------------------------------------- markdown preprocessing
# (正本 rhythm_metrics.py と同一の正規表現・ロジック)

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

# 正本 JA_CHAR_RE の置換: ラテン文字 (ASCII + Latin-1 Supplement + Latin Extended-A
# のアクセント付き文字) を1つ以上含む断片だけを文と数える。
LATIN_CHAR_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ɏ]")

# ---------------------------------------------------------------- sentence splitting
# 正本 SENT_SPLIT_RE = [。！？] の置換。[.!?] + 略語ガード。

_DOT = "\x00"  # 保護済みピリオドのプレースホルダ

# 複数ドット略語 (先に保護する)。大文字小文字は書かれた通りに扱う。
_MULTI_DOT_ABBREVS = [
    "e.g", "i.e", "a.m", "p.m", "Ph.D", "U.S", "U.K", "a.C", "d.C", "q.v",
]

# 単一ドット略語。EN + PT-BR。\b 境界 + 末尾ピリオドで照合。
_SINGLE_DOT_ABBREVS = [
    # EN
    "Mr", "Mrs", "Ms", "Dr", "Prof", "Jr", "St", "Mt",
    "vs", "etc", "cf", "ca", "approx", "Fig", "Figs", "Eq", "No", "Nos",
    "Vol", "Vols", "pp", "p", "al", "Inc", "Ltd", "Co", "Corp", "Dept", "Univ",
    # PT-BR (Sr./Sra. は EN Sr. と重複しないよう合わせて列挙)
    "Sr", "Sra", "Srta", "Dra", "Profa", "Exmo", "Exma",
    "pág", "págs", "ex", "obs", "art", "arts", "núm", "tel", "av", "Av", "eng",
]

_MULTI_DOT_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(a) for a in _MULTI_DOT_ABBREVS) + r")\."
)
_SINGLE_DOT_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(a) for a in sorted(set(_SINGLE_DOT_ABBREVS), key=len, reverse=True)) + r")\."
)
_ELLIPSIS_RE = re.compile(r"\.\.\.")
_DECIMAL_DOT_RE = re.compile(r"(?<=\d)\.(?=\d)")  # 3.14 / v1.2 / 1.2.3

# 文末: .!? の連続 + 閉じ引用/括弧類 (任意)、直後が空白か行末のときのみ分割。
# 直後に非空白が続く場合 (config.yaml / example.com) は分割しない。
_SENT_END_RE = re.compile(r"[.!?]+[\"'”’»)\]]*(?=\s|$)")


def _protect_dots(text: str) -> str:
    text = _ELLIPSIS_RE.sub(_DOT * 3, text)
    text = _DECIMAL_DOT_RE.sub(_DOT, text)
    text = _MULTI_DOT_RE.sub(lambda m: m.group(0).replace(".", _DOT), text)
    text = _SINGLE_DOT_RE.sub(lambda m: m.group(0).replace(".", _DOT), text)
    return text


def split_sentences(text: str) -> list:
    """1行のテキストを文に分割する。文末終止符は正本と同様に文テキストから除く。

    正本は SENT_SPLIT_RE.split() で 。！？ を落とす。ここでも [.!?]+ を落とすが、
    略語・小数点・省略記号として保護されたピリオドは復元して文中に残る。
    """
    protected = _protect_dots(text)
    segs = _SENT_END_RE.split(protected)
    out = []
    for seg in segs:
        seg = seg.replace(_DOT, ".").strip()
        if seg:
            out.append(seg)
    return out


# ---------------------------------------------------------------- paragraph parsing
# (正本 parse_markdown と同一構造。文分割・文フィルタのみ言語適応)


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
    """インライン markdown 装飾を除去して本文テキストだけ残す (正本と同一)。"""
    text = IMAGE_RE.sub("", text)
    text = LINK_RE.sub(r"\1", text)
    text = INLINE_CODE_RE.sub(r"\1", text)
    text = HTML_TAG_RE.sub("", text)
    text = URL_RE.sub("", text)
    text = text.replace("**", "").replace("__", "")
    return text.strip()


def _unwrap_outer_fence(raw: str) -> str:
    """文書全体を ```markdown フェンスで包むLLM出力 (gpt-4o PT/ENで実測) を展開する。

    先頭行が ```markdown / ```md、最終行が閉じフェンスの場合のみ外殻を剥がす。
    言語タグなしの ``` は実コードブロックの可能性があるので触らない。
    """
    lines = raw.strip().split("\n")
    if (
        len(lines) >= 2
        and re.match(r"^(```|~~~)(markdown|md)\s*$", lines[0].strip(), re.IGNORECASE)
        and re.match(r"^(```|~~~)\s*$", lines[-1].strip())
    ):
        return "\n".join(lines[1:-1])
    return raw


def parse_markdown(raw: str) -> list:
    """markdown → 段落リスト。コードブロック/見出し/表/罫線は除外 (正本と同一)。

    - 段落 = 空行区切りのブロック。連続する箇条書きは1つの段落。
    - 箇条書き項目はマーカーを外して文として保持 (is_list=True)。
    - 改行 + [.!?] を文境界とする (正本の 改行 + 。！？ に対応)。
    - ラテン文字を1つ以上含む断片だけ文と数える (正本の JA_CHAR_RE の置換)。
    """
    raw = _unwrap_outer_fence(raw)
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
            for seg in split_sentences(line.text):
                if LATIN_CHAR_RE.search(seg):
                    para.sentences.append(Sentence(text=seg, is_list=line.is_list))
        if para.sentences:
            paragraphs.append(para)
    return paragraphs


# ---------------------------------------------------------------- tokenization / syllables

# 語 = ラテン文字/数字の連続 (アポストロフィ・ハイフン内包を1語と数える)。
WORD_RE = re.compile(
    r"[A-Za-zÀ-ÖØ-öø-ɏ0-9]+"
    r"(?:['’-][A-Za-zÀ-ÖØ-öø-ɏ0-9]+)*"
)

_PYPHEN_LANG = {"en": "en_US", "pt": "pt_BR"}
_pyphen_dics: dict = {}


def _dic(lang: str):
    if lang not in _pyphen_dics:
        _pyphen_dics[lang] = pyphen.Pyphen(lang=_PYPHEN_LANG[lang])
    return _pyphen_dics[lang]


@lru_cache(maxsize=65536)
def syllable_count(word: str, lang: str) -> int:
    """pyphen のハイフネーション位置数 + 1 を音節数の近似とする。

    ラテン文字を含まないトークン (数字・記号のみ) は1音節扱い。
    ハイフン等で連結された語は部分ごとに数えて合算する。
    """
    if not LATIN_CHAR_RE.search(word):
        return 1
    total = 0
    for part in re.split(r"['’-]", word):
        if not part:
            continue
        if LATIN_CHAR_RE.search(part):
            total += len(_dic(lang).positions(part)) + 1
        else:
            total += 1
    return max(total, 1)


def words(sentence: str) -> list:
    return WORD_RE.findall(sentence)


# ---------------------------------------------------------------- metrics
# (cv / burstiness / MIN_SENTENCES は正本と同一定義)

def cv(values) -> float:
    m = statistics.mean(values)
    if m == 0:
        return float("nan")
    return statistics.pstdev(values) / m


def burstiness(values) -> float:
    """Goh & Barabási (2008) burstiness parameter B = (σ−μ)/(σ+μ)。σ=pstdev。"""
    m = statistics.mean(values)
    s = statistics.pstdev(values)
    if (s + m) == 0:
        return float("nan")
    return (s - m) / (s + m)


MIN_SENTENCES = 5  # 正本と同一


def compute_doc_metrics(raw_text: str, lang: str) -> dict:
    """文書1本の指標を計測する。lang: "en" | "pt"。"""
    if lang not in _PYPHEN_LANG:
        raise ValueError(f"unsupported lang: {lang!r} (expected 'en' or 'pt')")

    paragraphs = parse_markdown(raw_text)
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

    # --- 文長 (文字数 / 語数 / 音節近似) --- 全文 (地の文 + リスト項目)
    char_lens = [len(s.text.replace(" ", "").replace("　", "")) for s in sentences]
    word_lists = [words(s.text) for s in sentences]
    word_lens = [len(w) for w in word_lists]
    syll_lens = [sum(syllable_count(w, lang) for w in ws) for ws in word_lists]

    row["sent_len_char_mean"] = statistics.mean(char_lens)
    row["sent_len_char_sd"] = statistics.pstdev(char_lens)
    row["sent_len_char_cv"] = cv(char_lens)
    row["sent_len_word_mean"] = statistics.mean(word_lens)
    row["sent_len_word_sd"] = statistics.pstdev(word_lens)
    row["sent_len_word_cv"] = cv(word_lens)
    row["sent_len_syll_mean"] = statistics.mean(syll_lens)
    row["sent_len_syll_sd"] = statistics.pstdev(syll_lens)
    row["sent_len_syll_cv"] = cv(syll_lens)

    # --- burstiness (文長系列) ---
    row["burstiness_char"] = burstiness(char_lens)
    row["burstiness_word"] = burstiness(word_lens)
    row["burstiness_syll"] = burstiness(syll_lens)

    # --- 段落構造: 段落あたり文数の変動係数 (正本と同一: 段落>=3のみ) ---
    if len(paragraphs) >= 3:
        row["para_sent_cv"] = cv([len(p.sentences) for p in paragraphs])
    else:
        row["para_sent_cv"] = float("nan")

    # --- カンマ密度: 文あたりカンマ数 (正本の読点密度に対応) ---
    commas = [s.text.count(",") + s.text.count("，") for s in sentences]
    row["comma_per_sentence"] = statistics.mean(commas)

    return row


METRIC_COLS = [
    "sent_len_char_mean", "sent_len_char_sd", "sent_len_char_cv",
    "sent_len_word_mean", "sent_len_word_sd", "sent_len_word_cv",
    "sent_len_syll_mean", "sent_len_syll_sd", "sent_len_syll_cv",
    "burstiness_char", "burstiness_word", "burstiness_syll",
    "para_sent_cv",
    "comma_per_sentence",
]
