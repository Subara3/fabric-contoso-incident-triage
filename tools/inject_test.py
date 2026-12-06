"""人工の異常を系列のランダムな日に埋め込み、点数5以上で拾えるかを600回試す（記事3章）。
使い方: run_local.py で 01 まで動かしたあと、handson/ で python tools/inject_test.py
"""
import sys, numpy as np, pandas as pd
src = open("src/02_異常を見つける.py", encoding="utf-8").read()
code = src.split("parts = []")[0].split("series_daily = load_table")[0] + "COUNT_PREFIX = ('inq', 'resign', 'cancel', 'app_error')\n" + "def score" + src.split("def score")[1].split("parts = []")[0]
ns = {"np": np, "pd": pd}; exec(code, ns); score = ns["score"]
sd = pd.read_parquet("local_lakehouse/Tables/series_daily.parquet").fillna({"keys": ""}); sd["date"] = pd.to_datetime(sd.date)
rng = np.random.default_rng(0)
groups = [(k, g.sort_values("date").reset_index(drop=True)) for k, g in sd.groupby(["domain", "series", "keys"]) if len(g) >= 120]
rows = []
for trial in range(600):
    (dom, name, keys), g = groups[rng.integers(len(groups))]
    pos = rng.integers(60, len(g) - 15)
    kind = ["spike", "step"][trial % 2]
    hist = g.value.iloc[pos - 60:pos]
    sd_ = (hist - hist.median()).abs().median() * 1.4826
    if not np.isfinite(sd_) or sd_ == 0: sd_ = hist.std()
    if not np.isfinite(sd_) or sd_ == 0: continue
    for size in [3, 5, 8]:
        h = g.copy()
        if kind == "spike": h.loc[pos, "value"] += size * sd_
        else: h.loc[pos:pos + 13, "value"] += size * sd_  # 14日続く段差
        sc = score(h, name)
        s = sc[["spike", "drift"]].abs().max(axis=1)
        d0 = h.date.iloc[pos]
        win = s[(s.index >= d0) & (s.index <= d0 + pd.Timedelta(days=13))]
        hit = (win >= 5)
        lag = (hit.idxmax() - d0).days if hit.any() else None
        rows.append(dict(kind=kind, size=size, domain=dom, hit=bool(hit.any()), lag=lag))
r = pd.DataFrame(rows)
t = r.groupby(["kind", "size"]).agg(n=("hit", "size"), rate=("hit", "mean"), lag_median=("lag", "median")).round(2)
print(t.to_string())
print(r[r["size"] == 5].groupby(["kind", "domain"]).hit.mean().round(2).unstack(0).to_string())
