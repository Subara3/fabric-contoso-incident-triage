# Fabricの画面でやること（記事の手順の元）

公式資料で確かめた内容（2026-12-02）をもとに書いています。試用版で実際に操作したら、ボタン名や画面写真を差し替えます。
【要確認】は、資料に書かれていないので試用版で確かめるところです。

## 0準備

1. 試用版を始める（職場か学校のアカウントが要る）
2. 管理ポータル → テナント設定で、次を有効にする
   - Fabric Apps（「Fabric Apps」の項目をEnabled）
   - Users can synchronize workspace items with their Git repositories／ … with GitHub repositories（Git連携を使う場合）
3. ワークスペースを作り、試用版の容量を割り当てる
4. レイクハウスを作る（名前の例：`contoso_lh`）

## 1〜7ノートブック

1. ワークスペースの「インポート」から`notebooks/*.ipynb`を取り込む
2. 各ノートブックを開き、言語をPythonにし、左の「エクスプローラー」から`contoso_lh`を付ける
3. 00から06を順に実行する。各ノートブックの最後に、見えるはずの数字を書いてある

レイクハウスは`/lakehouse/default/`に見える（公式資料に記載）。テーブルの書き込みはdelta-rs（`deltalake`）を使う。【要確認】`write_deltalake`がそのまま通るか。公式は「コードスニペット → Write data to Delta table」を案内しているので、通らなければスニペットの形に合わせて`_common.py`の`save_table`を直す。

Git連携を使う場合：ワークスペースの設定 → Git統合 → GitHub（PATはfine-grainedでContentsの読み書き）でリポジトリをつなぐ。ノートブックは`notebook-content.py`の形で保存される。

## 8 Eventhouseとセンサーの即時監視

1. Eventhouseを作る（KQLデータベースが一緒にできる）
2. `kql/01_setup.kql`を上から1つずつ実行（テーブル、JSONの対応づけ、日次の関数）
3. 過去分（5月〜10月）を入れる：KQLデータベースの「データの取得」→ OneLake → レイクハウスの`Files/raw/.../sensor_readings/*.csv` → 既存のテーブル`SensorReadings`。【要確認】画面の手順と、CSVの時刻（タイムゾーンなし）がそのまま入るか
4. `kql/02_detect.kql`を実行。点数5以上の最初の日が、RST-02温度07-08、GRD-01振動06-04、PKG-01温度09-11になる（手元で同じ計算をした結果。`tools/kql_emulate.py`）
5. `kql/03_decompose_compare.kql`で、組み込みの`series_decompose_anomalies`と見比べる。cutoffの日付を変えて、その日までのデータだけで鳴るかを確かめる

### Eventstreamで流す

1. Eventstreamを作る → ソースに「カスタム エンドポイント」→ 発行
2. ソースの詳細 → Event Hubのタブ → 「接続文字列-主キー」をコピー
3. 宛先にEventhouse → 「直接インジェスト」→ 保存 → 発行 → ライブ ビューで「構成」→ 既存のテーブル`SensorReadings`、対応づけ`SensorJson`
4. 手元のパソコンで、配布のスクリプトを動かす（接続文字列は環境変数に入れる。記事にも画面写真にも出さない）

```powershell
pip install pandas azure-eventhub
$env:EVENTSTREAM_CONNECTION_STRING = "（コピーした接続文字列）"
python tools/replay_sensor_to_eventstream.py --file data/02_manufacturing_iot/sensor_readings/sensor_readings_2026-07.csv --start "2026-07-01 06:00" --equipment RST-01,RST-02 --speed 600
```

過去分を6/30までに絞って入れておき、7月を流すと、7/8にRST-02の点数が上がる様子を「いま起きていること」として見られる。

### リアルタイム ダッシュボード

タイル1：RST-02の温度（`SensorDaily()`の折れ線）。タイル2：今日の点数5以上の一覧（`SensorScores() | where score >= 5 and day >= ago(2d)`）。

## 9 Activatorで通知する

公式資料では、KQLクエリセットで実行した結果から「アラートの設定」でルールを作れる。視覚化なしの結果なら、返った行ごとに通知が出る。

1. KQLクエリセットで次を実行 → リボンの「アラートの設定」

```kusto
SensorScores()
| where score >= 5 and day >= startofday(ago(1d))
| project day, equipment_id, metric, stat, score = round(score, 1)
```

2. 監視の間隔：既定は5分。1分や5分ごとにするとEventhouseが常時起動の状態になると公式にあるので、ハンズオンでは長めにする
3. 動作：Teamsかメール。もう1つ、「Fabricのアクティビティを実行 → ノートブックの実行」で、ノートブック02〜05をまとめたパイプラインかノートブックを動かせる【要確認】ノートブックを直接か、パイプライン経由か

## 10 Power BIで金額の成績表

レイクハウスのSQL分析エンドポイントから、`cost`、`scorecard`、`incidents`を使うセマンティック モデルを作る。

```DAX
防げた金額 = SUM ( cost[saved_jpy] )
実際の損 = SUM ( cost[actual_loss_jpy] )
平均の早さ(日) = AVERAGE ( cost[lead_days] )
裏付けあり事件 = CALCULATE ( COUNTROWS ( incidents ), incidents[corroborated] = TRUE () )
```

ページ：上にカード（防げた金額、平均の早さ、裏付けあり事件）、左に事件ごとの「鳴った日と発覚の日」の横棒、右に`cost`の表。

## 11業務アプリ（Fabric Apps）で判定を付ける

公式資料で確かめたこと：
- 作り方：ワークスペース → 新しい項目 → App → 名前 → 作成。表示されるCLIのコマンドを手元で実行（`npm create @microsoft/rayfin@latest ...`）。公開は`npx rayfin up`。Node.jsが要る
- アプリ自身のデータはSQL database in Fabricに入り、OneLakeに自動で写される（止められない）
- レイクハウスは`fabric-sqlanalytics`コネクタで読むだけ。SQL databaseは`fabric-sqldatabase`コネクタで読み書きの操作を指定できるが、コネクタ経由で書くコード例は資料に無い。アプリ自身のデータ（`client.data.<Entity>.create / update`）には例がある
- 認証はFabricのSSO。テキスト列は長さを決めないとNVARCHAR(MAX)になり、GraphQLのメタデータが作れなくなることがある

作るもの：
- 画面：事件の一覧（`incidents`を読む。裏付けありを上に）→ 事件を開くと中身（`incident_members`）→「本物／誤検知／保留」とメモを付けて保存
- 判定はアプリ自身のデータ`Judgment`（incident_id、verdict、note、judged_by、judged_at）として保存する
- ノートブック07が判定を読む：レイクハウスに、SQL databaseの判定テーブルへのショートカット`judgments`を作る【要確認】ショートカットの作り方。だめなら`notebookutils.data.connect_to_artifact`でT-SQLで読む（Pythonノートブックのプレビュー機能）

代わりの道（Fabric Appsが使えないとき）：User data functionsでSQL databaseに書き、Power BIのボタンから呼ぶ（translytical task flow）。
