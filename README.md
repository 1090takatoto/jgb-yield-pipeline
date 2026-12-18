# 国債金利の日次データ基盤（dbt + DuckDB + GitHub Actions）

財務省が公表する国債の利回りを **毎日自動で取り込み、加工・検査し、ダッシュボードとして公開する** 小さなデータ基盤です。費用は0円で、サーバーもいりません。

- **ダッシュボード**：https://1090takatoto.github.io/jgb-yield-pipeline/
- **データ**：1974年9月から最新の日までの、1年〜40年の利回り（約1万3千日 × 15年限）
- **更新**：平日の22時（日本時間）に GitHub Actions が動き、変わっていればページを作り直す

> English summary: A small, zero-cost daily data pipeline. It ingests Japanese Government Bond yields published by the Ministry of Finance (Shift_JIS CSV with Japanese-era dates), models and tests them with dbt on DuckDB, and publishes a dependency-free dashboard to GitHub Pages via GitHub Actions. Bad input stops the run before anything is published.

## 仕組み

```mermaid
flowchart LR
  A["財務省のCSV<br>（Shift_JIS・和暦）"] -->|"pipeline/ingest.py<br>取得・整形・検査"| B["data/raw/jgb_yields.csv<br>（UTF-8・西暦）"]
  B -->|"dbt build<br>staging → marts<br>＋データの検査"| C[("DuckDB<br>warehouse.duckdb")]
  C -->|"pipeline/build_site.py"| D["docs/index.html<br>（GitHub Pages）"]
  E["GitHub Actions<br>平日22時"] -.動かす.-> A
```

| 層 | 中身 | 形 |
|---|---|---|
| 取り込み | `pipeline/ingest.py`：文字コード、和暦→西暦、「-」→空欄、見出し・注記の行を外す | Python（標準ライブラリだけ） |
| staging | `stg_jgb_yields`：横長（1日1行）を縦長（1日×1年限で1行）に直し、型をそろえる | view |
| marts | `fct_jgb_yield_daily`（日次）、`mart_yield_curve`（3時点のカーブ）、`mart_spread_daily`（10年−2年の差）、`mart_month_end`（月末の値） | table |
| 公開 | `pipeline/build_site.py` が marts を読み、1枚の HTML にデータを埋め込む | HTML + JavaScript（外部ライブラリなし） |

## 工夫した点

1. **壊れたデータを公開しない**。おかしな所を見つけたら、取り込みか dbt の検査で止める。止まると Actions が失敗し、GitHub からメールが届く。ページは前の日のまま残る
2. **元のデータの癖を、最初の層で吸収する**。Shift_JIS、和暦（`R8.12.17`）、値のない年限の「-」、表題と注記の行。後ろの層は、きれいな形だけを相手にすればよい
3. **月の境目の取り込み漏れに備える**。財務省のデータは「前月末までのファイル」と「今月のファイル」に分かれている。前月分が反映される前に月が替わると、日付が抜ける。営業日の間が14日を超えたら止める（実データの最大は、2019年の10連休の11日）
4. **閾値には理由を書く**。値の範囲、日付の空き、更新が止まったとみなす日数は、実データを見て決め、コードに理由を残した
5. **ページは見る人の環境を選ばない**。ダークモード、キーボードでの操作（左右の矢印で値を読む）、すべてのグラフに「表で見る」をつけた

## 検査の一覧

| どこで | 何を確かめるか |
|---|---|
| 取り込み | 見出しが想定どおりか（列の追加・並べ替えを黙って読み違えない） |
| 取り込み | 日付が和暦として読めるか、実在する日か、重複していないか |
| 取り込み | 利回りが −5〜30% の範囲か |
| 取り込み | 行数が大きく減っていないか、営業日の間が14日を超えていないか、最新の日が14日より古くないか |
| dbt | 1日×1年限で1行か、年限が決まった15種類か、null がないか |
| dbt | イールドカーブの3時点がそろい、どれにも10年があるか |
| dbt | 2000年以降に、10年金利が1営業日で1%以上動いた日がないか（桁の読み違いを疑う） |
| 単体テスト | 和暦の変換、注記の行での読み終わり、月初で今月分が空の場合など（`tests/`） |

## 手元で動かす

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate ／ Mac・Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m unittest discover -s tests      # 単体テスト
python pipeline/ingest.py                 # 財務省の CSV を取り込む
dbt build --project-dir dbt --profiles-dir dbt   # 加工と検査
python pipeline/build_site.py             # docs/index.html を作る
```

コマンドは、すべてリポジトリのルートで動かします。

## フォルダ

```
pipeline/ingest.py       取り込み・整形・検査
pipeline/build_site.py   ページを作る
dbt/                     dbt のプロジェクト（models/staging, models/marts, tests）
site/template.html       ページのひな形（グラフの描画もここ）
docs/index.html          公開するページ（Actions が更新する）
tests/                   単体テスト
.github/workflows/       毎日の自動実行
```

## 出典とライセンス

- データ：[財務省「国債金利情報」](https://www.mof.go.jp/jgbs/reference/interest_rate/index.htm)。[公共データ利用規約（第1.0版）](https://www.mof.go.jp/about_mof/notice/index.html)に基づき、加工して利用しています。取り込んだデータそのものは、このリポジトリに入れていません
- コード：MIT License
- このページと集計は、投資の助言ではありません

## 開発について

設計とコードの作成には、AI のコーディングツール（Claude Code）を使いました。集計の値は、元の CSV と突き合わせて確かめています。
