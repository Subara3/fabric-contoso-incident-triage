# %% [markdown]
# ## 共通の準備
# どのノートブックも、最初にこのセルを実行します。置き場所の決まりと、テーブルの読み書きの道具をまとめています。
#
# - Fabricでは、ノートブックに付けたレイクハウスが`/lakehouse/default`に見えます。`Files`が置き場、`Tables`がテーブルです
# - 手元のパソコンで動かすときは、`local_lakehouse`フォルダを同じ形で使います

# %%
import os
from pathlib import Path
import numpy as np
import pandas as pd

ON_FABRIC = Path("/lakehouse/default/Files").exists()
if not ON_FABRIC:
    try:
        import notebookutils  # Fabricのノートブックにだけ入っている
        raise RuntimeError("レイクハウスが付いていません。左のエクスプローラーからレイクハウスを追加して、もう一度実行してください")
    except ImportError:
        pass  # 手元のパソコン
BASE = Path("/lakehouse/default") if ON_FABRIC else Path(os.environ.get("HANDSON_BASE", "local_lakehouse"))
FILES, TABLES = BASE / "Files", BASE / "Tables"
DATA = FILES / "raw" / "contoso-coffee-dummy-data" / "data"
DATE_COLS = ("date", "start", "end", "from_date", "first_review", "review_end")
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 80)


def _onelake(name):
    """付けたレイクハウスのテーブルの、OneLake上の場所"""
    import notebookutils
    ctx = notebookutils.runtime.context
    return f"abfss://{ctx['defaultLakehouseWorkspaceId']}@onelake.dfs.fabric.microsoft.com/{ctx['defaultLakehouseId']}/Tables/{name}"


def _onelake_opts():
    import notebookutils
    return {"bearer_token": notebookutils.credentials.getToken("storage"), "use_fabric_endpoint": "true"}


def save_table(df, name):
    """pandasの表を、レイクハウスのテーブルとして保存する（同じ名前があれば上書き）"""
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.date
    if ON_FABRIC:
        import pyarrow as pa
        from deltalake import write_deltalake
        df = pa.Table.from_pandas(df, preserve_index=False)
        # 行が無い表や、空の値しか無い列は型が決まらないので、日付か文字に決める
        df = df.cast(pa.schema([pa.field(f.name, pa.date32() if f.name in DATE_COLS else pa.string()) if pa.types.is_null(f.type) else f
                                for f in df.schema]))
        try:
            write_deltalake(str(TABLES / name), df, mode="overwrite", schema_mode="overwrite")
        except Exception as e:  # マウント経由で書けないときは、OneLakeのパスで書く
            print(f"（/lakehouse/default で書けなかったので OneLake のパスで書きます：{type(e).__name__}）")
            write_deltalake(_onelake(name), df, mode="overwrite", schema_mode="overwrite", storage_options=_onelake_opts())
    else:
        TABLES.mkdir(parents=True, exist_ok=True)
        df.to_parquet(TABLES / f"{name}.parquet", index=False)
    print(f"テーブル{name}に{len(df):,}行を書きました")


def load_table(name):
    """レイクハウスのテーブルをpandasの表として読む"""
    if ON_FABRIC:
        from deltalake import DeltaTable
        try:
            df = DeltaTable(str(TABLES / name)).to_pandas()
        except Exception as e:
            if "deletionVectors" in str(e):
                # SQL databaseから写したテーブル（judgmentsなど）は削除ベクトルを使っていて、
                # このランタイムのdeltalakeでは読めない。DuckDBのdelta拡張で読む
                import duckdb
                con = duckdb.connect()
                con.sql("INSTALL delta; LOAD delta;")
                df = con.sql(f"SELECT * FROM delta_scan('{TABLES / name}')").df()
            else:
                df = DeltaTable(_onelake(name), storage_options=_onelake_opts()).to_pandas()
    else:
        df = pd.read_parquet(TABLES / f"{name}.parquet")
    for c in df.columns:
        if c in DATE_COLS:
            df[c] = pd.to_datetime(df[c])
    return df


def table_exists(name):
    return (TABLES / name).exists() if ON_FABRIC else (TABLES / f"{name}.parquet").exists()


WARMUP_DAYS, WARMUP_TH = 28, 8


def make_episodes(scores, th, per_series=None):
    """日ごとの点数から、点数が閾値以上の日を「異常の区間」にまとめる（3日以内の隙間はつなぐ）。
    - 点数が付き始めてからWARMUP_DAYS日のあいだは、閾値をWARMUP_TH以上にする。比べる相手を作る過去の値がまだ少なく、弱い変化でも点数が出やすいため
    - per_seriesに（series, threshold, from_date）の表を渡すと、その系列はfrom_date以降だけ閾値を変える"""
    sc = scores[scores.s.notna()].sort_values(["series", "date"])
    n = sc.groupby("series").cumcount()  # 点数が付き始めてから何日目か（0から）
    limit = np.where(n.values >= WARMUP_DAYS, float(th), float(max(th, WARMUP_TH)))
    if per_series is not None and len(per_series):
        ps = per_series[["series", "threshold", "from_date"]].drop_duplicates("series")
        j = sc[["series", "date"]].merge(ps.assign(from_date=pd.to_datetime(ps.from_date)), on="series", how="left")
        raised = (j.date >= j.from_date).values
        limit = np.where(raised, np.maximum(limit, j.threshold.fillna(0).values), limit)
    hit = sc[sc.s.values >= limit]
    if hit.empty:
        return pd.DataFrame(columns=["domain", "series", "keys", "start", "end", "peak", "kind", "dir", "days"])
    new = (hit.series != hit.series.shift()) | (hit.date.diff().dt.days > 3)
    hit = hit.assign(ep=new.cumsum())
    ep = hit.groupby("ep").agg(domain=("domain", "first"), series=("series", "first"), keys=("keys", "first"),
                               start=("date", "min"), end=("date", "max"), peak=("s", "max"),
                               kind=("kind", lambda x: x.mode()[0]), dir=("dir", "mean"), days=("date", "size"))
    ep["peak"] = ep.peak.round(1)
    ep["dir"] = np.where(ep.dir > 0, "上", "下")
    return ep.sort_values("start").reset_index(drop=True)


NO_THRESHOLDS = pd.DataFrame({"series": pd.Series(dtype=str), "threshold": pd.Series(dtype=float),
                              "from_date": pd.Series(dtype="datetime64[ns]"), "reason": pd.Series(dtype=str)})


def load_judgments():
    """業務アプリの判定を読む。同じ事件は最後の判定を使う"""
    if table_exists("judgments"):
        j = load_table("judgments")
    elif (FILES / "judgments_sample.csv").exists():  # 手元で試すとき：動作確認用の判定例
        j = pd.read_csv(FILES / "judgments_sample.csv")
        print("judgmentsのショートカットが無いので、判定例（Files/judgments_sample.csv）を使います")
    else:  # まだ誰も判定していない
        j = pd.DataFrame({"incident_id": pd.Series(dtype=str), "verdict": pd.Series(dtype=str), "judged_at": pd.Series(dtype="datetime64[ns]")})
    j.columns = [c.lower() for c in j.columns]  # SQL databaseから来ると列名の大小が変わることがある
    # 業務アプリは英数字で保存する（GraphQLの決まり）。ここで日本語にそろえる
    j["verdict"] = j.verdict.replace({"real": "本物", "false_positive": "誤検知", "hold": "保留"})
    j["judged_at"] = pd.to_datetime(j.judged_at, utc=True).dt.tz_convert("Asia/Tokyo").dt.tz_localize(None)
    return j.sort_values("judged_at").groupby("incident_id").tail(1)


def thresholds_from(judgments, members):
    """判定（incident_id, verdict, judged_at）と事件の中身から、系列ごとの閾値と、効き始める日を作る。
    「誤検知」の事件に含まれ、「本物」の事件には一度も出てこない系列だけ、判定した日から閾値を8にする"""
    j = members[members.src == "異常"].merge(judgments[["incident_id", "verdict", "judged_at"]], on="incident_id")
    if j.empty:
        return NO_THRESHOLDS.copy()
    # 本物と判定された事件と、故障の記録が付いた事件に出てくる系列は、閾値を上げない
    with_failure = set(members[members.domain == "故障記録"].incident_id)
    real = set(j[j.verdict == "本物"].series) | set(members[(members.src == "異常") & members.incident_id.isin(with_failure)].series)
    false_ = j[(j.verdict == "誤検知") & ~j.series.isin(real)]
    out = false_.groupby("series").judged_at.min().dt.normalize().rename("from_date").reset_index()
    return out.assign(threshold=8.0, reason="誤検知の判定")[["series", "threshold", "from_date", "reason"]]


SENSOR = ("sensor_mean:", "sensor_max:", "peer:")


def sensor_alarms(ep, fails):
    """設備ごとに、センサーの系列の異常の区間をまとめて警報にする（3日以内の隙間はひとつの警報）。
    fails：故障の記録（equipment_id、day）。当たり＝警報が始まった日から30日以内（当日を含む）にその設備の故障がある"""
    sens = ep[ep.series.str.startswith(SENSOR)].copy()
    sens["equipment_id"] = sens.series.str.extract(r"^[a-z_]+:([A-Z]{3}-\d{2})", expand=False)
    sens = sens.dropna(subset=["equipment_id"]).sort_values(["equipment_id", "start"])
    alarms = []
    for eq, g in sens.groupby("equipment_id"):
        cur = None
        for r in g.itertuples():
            one_day_max = r.series.startswith("sensor_max:") and r.days == 1
            if cur and r.start <= cur["end"] + pd.Timedelta(days=3):
                cur["end"] = max(cur["end"], r.end)
                cur["max_1day_only"] &= one_day_max
                cur["series"].add(r.series)
            else:
                cur = dict(equipment_id=eq, start=r.start, end=r.end, max_1day_only=one_day_max, series={r.series})
                alarms.append(cur)
    alarms = pd.DataFrame(alarms, columns=["equipment_id", "start", "end", "max_1day_only", "series"])
    within = lambda a, lo: ((fails.equipment_id == a.equipment_id) & (fails.day >= a.start + pd.Timedelta(days=lo))
                            & (fails.day <= a.start + pd.Timedelta(days=30))).any()
    alarms["hit"] = [within(a, 0) for a in alarms.itertuples()]
    alarms["hit_before"] = [within(a, 1) for a in alarms.itertuples()]  # 故障の前日までに始まった警報
    return alarms.sort_values(["start", "equipment_id"]).reset_index(drop=True)

