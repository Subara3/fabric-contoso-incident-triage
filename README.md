# Contoso Coffee事件探しハンズオン

8つの部門のデータから、異常を自動で見つけ、部門をまたいで「事件」にまとめ、防げた金額を出すまでをMicrosoft Fabricで動かします。

## 中身

| ノートブック | やること | 書き出すテーブル |
|---|---|---|
| 00_データを取ってくる | 配布ZIPを取ってきて`Files/raw`に展開 | ― |
| 01_日次の系列を作る | 8部門のデータを「1日に1つの数」の系列にそろえる | `series_daily` |
| 02_異常を見つける | すべての系列に同じ物差しで点数をつけ、異常の区間を出す | `scores_daily`、`episodes` |
| 03_リリース直後を比べる | アプリの新旧の版を同じ日どうしで比べる | `release_checks` |
| 04_答え合わせ | 手で見つけた6件と照らし合わせ、閾値ごとの成績を出す | `scorecard` |
| 05_事件にまとめる | 時期とIDで異常と記録をつなぐ | `incidents`、`incident_members` |
| 06_金額にする | 何日早く気づき、いくら防げたかを出す | `cost` |
| 07_判定を検知に返す | 業務アプリで付けた判定から、系列ごとの閾値を作る | `series_thresholds` |

`kql/`には、Eventhouseでセンサーを見るためのKQLがあります。

| ファイル | やること |
|---|---|
| 01_setup.kql | テーブル、JSONの対応づけ、日次の集計の関数 |
| 02_detect.kql | 日次の点数（ノートブック02と同じ物差し） |
| 03_decompose_compare.kql | 組み込みの`series_decompose_anomalies`との見比べ |
| 04_fast_rule.kql | 10分ごとの見張り。数時間で壊れる故障のため（手元で確かめるときは`tools/fast_rule_emulate.py`）。試した結果、設備の警報より早く鳴らなかったので、常時の仕組み（Eventstream、Activator）にはしていません |

過去のセンサー値は、KQLデータベースで`.ingest into table SensorReadings (h'abfss://<ワークスペース>@onelake.dfs.fabric.microsoft.com/<レイクハウス>/Files/raw/contoso-coffee-dummy-data/data/02_manufacturing_iot/sensor_readings/sensor_readings_2026-05.csv;impersonate') with (format='csv', ignoreFirstRecord=true)`のように、月ごとに入れます。

`app/`は、事件に判定を付ける業務アプリ（Fabric Apps）です。判定はアプリのSQL databaseに入り、ノートブック07が読みます。

- `npm create` や `npm install` は、パスに日本語が入っていると落ちることがありました（Windows、Node.js 24）。英数字だけのフォルダに写してから動かしてください。
- 事件の一覧は、レイクハウスのテーブルをコネクタで読みます。`npx rayfin connector add --type fabric-sqlanalytics ... --name contoso_lh --operations read` で、名前を`contoso_lh`にしてください。`app/rayfin/rayfin.yml`の`<workspace-id>`と`<sql-analytics-endpoint-id>`は、自分の環境の値に置き換えます。
- `connector add`は、テーブルの定義（`rayfin/connectors/contoso_lh/Incidents.ts`など）を作らずに止まることがありました。このリポジトリには手で書いた定義と、`packages/frontend/src/lib/connectors.ts`の配線が入っています。
- 判定はアプリのSQL database（`dbo.Judgments`）に入ります。レイクハウスの`Tables`に、そこへのショートカットを`judgments`という名前で作ると、ノートブック07が読みます。写ったテーブルは削除ベクトルを使っているので、`_common.py`の`load_table`はその場合だけDuckDBで読みます。

## Fabricで動かす

1. ワークスペースにレイクハウスを作る
2. `notebooks/`の.ipynbをワークスペースにインポートする
3. 各ノートブックで、言語をPythonにし、作ったレイクハウスを付ける
4. 00から順に実行する

コマンドで一気に入れる場合（Fabric CLI `fab`）：`tools/build_fabric_items.py`が、ノートブックにPythonノートブックの印と既定のレイクハウスを付けた取り込み用のフォルダと、パイプラインのひな形、毎朝6時のスケジュールを作ります。

## 手元で動かす

```
python tools/build_ipynb.py              # src/からnotebooks/を作る
python -P tools/run_local.py [ZIPのパス]  # local_lakehouse/を使って00〜06を順に実行
```

必要なもの：Python 3.10以上、pandas、numpy、scipy、pyarrow

## データの出典

出典：Zenn × Microsoft Fabric記事投稿コンテスト ダミーデータ（日本マイクロソフト株式会社）, CC BY 4.0
