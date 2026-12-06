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
DATE_COLS = ("date", "start", "end")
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
        from deltalake import write_deltalake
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


def make_episodes(scores, th, per_series=None):
    """日ごとの点数から、点数がth以上の日を「異常の区間」にまとめる（3日以内の隙間はつなぐ）。
    per_seriesに{系列名: 閾値}を渡すと、その系列だけ閾値を変える"""
    limit = scores.series.map(per_series or {}).fillna(th)
    hit = scores[scores.s >= limit].sort_values(["series", "date"])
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
