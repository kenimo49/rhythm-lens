# rhythm-lens

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21413035.svg)](https://doi.org/10.5281/zenodo.21413035)

日本語Markdownの「リズム」（文長の揺れ・段落構造・burstiness）を計測し、**論文の実測分布**（7 LLM×350文書 vs 人間696記事）と照合するCLIです。あなたの文章が人間分布のどこに位置するかをパーセンタイルで示し、AI方向の単調化を検出します。

*Evidence-calibrated rhythm meter for Japanese prose. Measures 12 interpretable rhythm metrics and locates your document on measured human/AI distributions from the paper "Lexical and Rhythmic Fingerprints of Japanese LLM-Generated Text" (DOI: [10.5281/zenodo.21413035](https://doi.org/10.5281/zenodo.21413035)). Not an AI detector — a writing feedback instrument.*

## なにが根拠か

しきい値は感覚値ではありません。全指標のしきい値・分布・効果量は、公開済み論文の実測データから凍結生成しています。

- 人間側: LLM以前（2020〜2022年）のQiita/Zenn技術記事696本
- AI側: 7 LLM（Claude 3 Haiku / Sonnet 4 / Opus 4 / GPT-3.5 Turbo / GPT-4o / GPT-OSS 20B / Llama 3.2 1B）の生成350文書
- 論文の主結果: リズムの単調化は**全7モデル共通**（burstiness Cohen's d = −0.96）。方向はモデル普遍、程度はモデル依存

| 中核指標 | AI方向 | Cohen's d |
|---|---|---|
| burstiness（文字） | 低い=単調 | −0.96 |
| burstiness（モーラ） | 低い=単調 | −0.80 |
| 段落あたり文数のCV | 低い=均質 | −0.67 |
| 文長CV（文字） | 低い=単調 | −0.56 |

## インストール

```bash
pipx install git+https://github.com/kenimo49/rhythm-lens
# または
pip install git+https://github.com/kenimo49/rhythm-lens
```

依存はMeCab（mecab-python3 + unidic-lite）のみ。LLM・ネットワーク不要、完全ローカルで決定的に動きます。

## 使い方

```bash
rhythm-lens article.md
```

```
article.md — 90文 / 31段落 (地の文 85文)

  指標                        値  人間分布での位置  判定
  burstiness (文字)       -0.291  下位35%
  burstiness (モーラ)     -0.323  下位20%          ⚠ AI方向 (AI中央値 -0.354)
  段落あたり文数のCV       0.432  下位14%          ⚠ AI方向 (AI中央値 0.471)
  文長CV (文字)            0.549  下位35%
  ...

  総合: ⚠ 中核4指標のうち2つがAI方向です (単調化の兆候)
    → 音数の振れ幅を大きく (読み上げたときの拍で変化をつける)
    → 段落サイズを揃えすぎない (1文段落や長い段落を混ぜる)

  根拠: 人間696記事×AI 350文書の実測分布 (Imoto 2026, DOI 10.5281/zenodo.21413035)
```

- `--all` で全12指標を表示
- `--json` でCI/エディタ連携向けの機械可読出力

## これはAI検出器ではありません

論文の結論そのままです: 人間/AI**検出**に効くのは語彙（AUC 0.998）で、リズムは0.897どまり。しかもリズム信号の相当部分は文書長の差に乗っています。rhythm-lensはAI判定のためのツールとしては設計していません。

リズム指標の価値は別のところにあります。少数で、人間が読めて、全モデル共通に効き、**書き手が行動に移せる**（「文の長短を揺らす」は実行できるが「800字の中で特定の語の頻度を下げる」は実行できない）。だからこれは検出器のふりをしない、執筆フィードバックの計測器です。

## natural-japanese との関係

本ツールの起点は [coji/natural-japanese](https://github.com/coji/natural-japanese)（MIT）です。「AI臭は語彙よりリズムに出る」という同プロジェクトの観察が論文の出発点になり、burstiness・モーラ近似・文分割の定義は同プロジェクトの方式に準拠しています。

| | natural-japanese | rhythm-lens |
|---|---|---|
| 形態 | Agent Skill（LLMが読んで直す） | 決定的CLI（LLM不使用） |
| 主目的 | 文章を直す | 測って根拠を示す |
| しきい値 | 実務観察ベース | 論文実測分布（パーセンタイル） |

立ち位置は競合というより計測層です。natural-japaneseで直す前後にrhythm-lensで測る、という併用を想定しています。

## 制約

- 判定は技術ブログのレジスタで校正されています。小説・詩・チャットログでは分布が異なります
- 5文未満の文書は判定対象外（論文と同じ最小文数）
- YAML frontmatterは計測前に除去します（論文コーパスにはfrontmatterが無いため、この点のみ論文の前処理への追加です）
- モーラ数はUniDic読みからの近似で、英語混じり文では過小になります（文字ベース指標と併読してください）

## 再現性

`src/rhythm_lens/data/baseline.json` は論文リポジトリ [llm-text-fingerprints-ja](https://github.com/kenimo49/llm-text-fingerprints-ja) の公開CSVから `scripts/build_baseline.py` で決定的に再生成できます。計測コードは論文の `rhythm_metrics.py` と同一定義で、論文CSVとの数値一致を検証済みです。

## 引用

```bibtex
@misc{imoto2026fingerprints,
  title={Lexical and Rhythmic Fingerprints of Japanese LLM-Generated Text: A Cross-Model, Two-Layer Analysis},
  author={Imoto, Ken},
  year={2026},
  doi={10.5281/zenodo.21413035}
}
```

## License

MIT
