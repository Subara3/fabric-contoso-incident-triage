# Contoso Coffee事件探しハンズオン

8つの部門のデータから異常を自動で見つけ、部門をまたいで「事件」にまとめ、人が見る「要確認」に絞り、付けた判定を検知に返すまでをMicrosoft Fabricで動かします。

## 中身

| ノートブック | やること | 書き出すテーブル |
|---|---|---|
| 00_データを取ってくる | 配布ZIPを取ってきて`Files/raw`に展開 | ― |
| 01_日次の系列を作る | 8部門のデータを「1日に1つの数」の系列にそろえる | `series_daily` |
| 02_異常を見つける | すべての系列に同じやり方で点数をつけ、異常の区間を出す。点数が付き始めて28日のあいだは閾値を8にする | `scores_daily`、`episodes` |
| 03_リリース直後を比べる | アプリの新旧バージョンを同じ日どうしで比べる | `release_checks` |
| 04_答え合わせ | 手で見つけた6件と照らし合わせ、閾値ごとの成績を出す。センサーのある期間の故障6件は、故障より前に鳴ったかどうかで数える | `scorecard`、`scorecard_failures`、`scorecard_test` |
| 05_事件にまとめる | 時期とIDで異常と記録をつなぐ。過去の毎朝を1日ずつ再生し、事件が要確認に出た日と外れた日を記録する | `incidents`、`incident_members` |
| 06_金額にする | 何日早く気づき、いくら防げたかを出す。要確認だけを点検する場合と、センサーの警報をすべて点検する場合を、空振りの点検コストまで入れて比べる | `cost`、`alarm_load`、`cost_summary` |
| 07_判定を検知に返す | 業務アプリで付けた判定から、系列ごとの閾値を作る（毎朝のパイプラインで01の次に動き、02がこの閾値を使う）。閾値が変わるのは判定した日より後の日だけ | `series_thresholds` |
| 08_判定を当時に付けていたら | 過去を再生し、判定を当時に付けていたら警報がどう変わったかを確かめる（パイプラインには入れない） | `judgment_replay`、`judgment_replay_all` |
| 09_レポート用の集計 | Power BIのレポート「仕分けの結果」に出す数字を小さなテーブルにまとめる（パイプラインには入れない） | `report_funnel`、`report_domain`、`report_lead`、`report_cost` |
| 10_要確認を知らせる | 新しく要確認に出た事件を、Webhook（Discordなど）でチャットに知らせる。アドレスは`Files/config/notify_webhook.txt`に1行で置く（リポジトリには入れない）。ファイルが無ければ文面を表示するだけ | `notified` |

`kql/`には、Eventhouseでセンサーを見るためのKQLがあります。

| ファイル | やること |
|---|---|
| 01_setup.kql | テーブル、JSONの対応づけ、日次の集計の関数 |
| 02_detect.kql | 日次の点数（ノートブック02と同じ点数の付け方） |
| 03_decompose_compare.kql | 組み込みの`series_decompose_anomalies`との見比べ |
| 04_fast_rule.kql | 10分ごとの見張り。数時間で壊れる故障のため（手元で確かめるときは`tools/fast_rule_emulate.py`。`--nearest-rank`を付けると中央値をKQLの`percentile()`と同じ出し方にし、Fabricと同じ結果になります）。試した結果、設備の警報より8分早いだけだったので、常時の仕組み（Eventstream、Activator）にはしていません |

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
4. 00から06まで順に実行する。判定を付けたあとで07と08を実行する（判定がまだ無ければ、07は閾値を変えない）
5. パイプラインを作り、01 → 07 → 02 → 03 → 05 → 06 の順につないで、毎朝動かす

コマンドで一気に入れる場合（Fabric CLI `fab`）：`tools/build_fabric_items.py`が、ノートブックにPythonノートブックの印と既定のレイクハウスを付けた取り込み用のフォルダと、パイプラインのひな形（01 → 07 → 02 → 03 → 05 → 06）、毎朝6時のスケジュールを作ります。

`tools/inject_test.py`は、人工の異常を埋め込んで拾える割合を測る試験です。

`tools/missed_failure_check.py`は、包装機1号機のシール不良を見逃していた原因と、直した効果を確かめる実験です。前のルール（号機どうしの差も7日の平均にしていた）、いまのルール、揺れの下限を下げた場合でセンサーの系列に点数を付け直し、警報と要確認がどう変わるかを比べます。テーブルは変えません。

`tools/make_figures.py`は、記事の図2枚（包装機1号機のシール温度、焙煎機2号機と1号機の温度）を作ります（`python tools/make_figures.py 出力先のフォルダ`）。

`tools/repro_in_new_workspace.py`は、新しいワークスペースを作ってノートブック00〜08を写し、最初から動かして数字を確かめる再現テストです（Fabricのノートブックのセルに貼って動かします）。業務アプリは含みません。判定には`judgments_sample.csv`を使います。

## 手元で動かす

```
python tools/build_ipynb.py              # src/からnotebooks/を作る
python -P tools/run_local.py [ZIPのパス]  # local_lakehouse/を使って00〜10を順に実行
python -P tools/run_local.py "" 07 02 03 05 06  # 判定を返したあとの朝を再現する
```

必要なもの：Python 3.10以上、pandas、numpy、scipy、pyarrow

手元では、判定のテーブルの代わりに`local_lakehouse/Files/judgments_sample.csv`を使います。中身は、記事で要確認の7件を調べて付けた判定（本物5、誤検知1、保留1）です。

事件の番号は、始まりの日と最初の異常の系列名から作ります。あとから別の事件とつながったり、先頭の異常が変わったりすると番号が変わり、前の番号に付けた判定は使われなくなります（07が、そういう判定の数を表示します）。

## データの出典

出典：Zenn × Microsoft Fabric記事投稿コンテスト ダミーデータ（日本マイクロソフト株式会社）, CC BY 4.0
