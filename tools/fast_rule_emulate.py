"""kql/04_fast_rule.kql と同じ規則を手元で動かして、鳴った時刻を出す（Eventhouseなしで確かめる用）

規則：稼働中の1分値を10分ごとに区切って中央値をとる（10分すべて稼働、かつ直前30分も稼働していた区間だけ）。
その中央値が「仕様書の正常範囲」と「過去28日に出た10分中央値の最大・最小」の広いほうから外れ、2区間続いたら鳴らす。
6時間以内に同じ設備でまた鳴ったものは1回にまとめる。
"""
import glob
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# --nearest-rank を付けると、10分の中央値を KQL の percentile(x, 50) と同じ出し方にする。
# pandas の median() は、値が偶数個のとき真ん中の2つの平均を返す。KQL の percentile() は平均をとらず、実際にある値（小さいほう）を返す。
# 上限すれすれの区間ではこの差で判定が変わり、コンプレッサーの警報は 13:10（median）と 13:30（--nearest-rank、Fabric と同じ）に分かれる。
NEAREST = "--nearest-rank" in sys.argv
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
D = Path(ARGS[0] if ARGS else "../data_raw/contoso-coffee-dummy-data/data") / "02_manufacturing_iot"
COLS = ["temperature_c", "vibration_mm_s", "current_a", "pressure_kpa", "speed_rpm"]
FAILS = {"GRD-01": "2026-06-18 10:42", "RST-02": "2026-07-21 15:30", "CMP-01": "2026-08-07 14:20",
         "PKG-01": "2026-09-24 14:10", "CHL-01": "2026-09-28 07:40", "OVN-01": "2026-10-05 08:12"}

df = pd.concat(pd.read_csv(f, parse_dates=["timestamp"]) for f in sorted(glob.glob(str(D / "sensor_readings/*.csv"))))
df = df.drop_duplicates(["equipment_id", "timestamp"])
df = df.merge(pd.read_csv(D / "equipment.csv")[["equipment_id", "equipment_type"]], on="equipment_id")
spec = pd.read_csv(D / "sensor_definitions.csv")

ev = []
for (dev, ty), g in df.groupby(["equipment_id", "equipment_type"]):
    g = g.sort_values("timestamp").set_index("timestamp")
    b = g.index.floor("10min")
    nrun = (g.status == "RUN").groupby(b).sum()
    full = (nrun == 10) & (nrun.shift(1) == 10) & (nrun.shift(2) == 10) & (nrun.shift(3) == 10)  # 直前30分も稼働
    for c in COLS:
        r = spec[(spec.equipment_type == ty) & (spec.column_name == c)]
        if r.empty or g[c].isna().all():
            continue
        lo, hi = r.normal_min.iloc[0], r.normal_max.iloc[0]
        v = g[c].where((g.status == "RUN") & ~g[c].isin([999.9, -1.0]))
        m = (v.groupby(b).quantile(0.5, interpolation="lower") if NEAREST else v.groupby(b).median()).where(full)
        d = m.groupby(m.index.floor("D")).agg(["min", "max"])
        hi2 = np.maximum(hi, d["max"].rolling(28, min_periods=7).max().shift(1))
        lo2 = np.minimum(lo, d["min"].rolling(28, min_periods=7).min().shift(1))
        H = hi2.reindex(m.index.floor("D")).to_numpy()
        L = lo2.reindex(m.index.floor("D")).to_numpy()
        out = pd.Series(((m.to_numpy() > H) | (m.to_numpy() < L)) & ~np.isnan(H) & m.notna().to_numpy(), index=m.index)
        st = out & out.shift(1, fill_value=False)
        last = None
        for t in st[st].index:
            if last is None or t - last > pd.Timedelta(hours=6):
                ev.append(dict(equipment_id=dev, metric=c, alarm_at=t + pd.Timedelta(minutes=10),
                               value=round(float(m.loc[t]), 1), upper=round(float(hi2.loc[t.floor("D")]), 1),
                               lower=round(float(lo2.loc[t.floor("D")]), 1)))
            last = t

E = pd.DataFrame(ev)
E["before_failure"] = [(d in FAILS) and (pd.Timestamp(FAILS[d]) - pd.Timedelta(days=10) <= t <= pd.Timestamp(FAILS[d]))
                       for d, t in zip(E.equipment_id, E.alarm_at)]
print(f"警報 {len(E)}回（うち故障前10日以内 {int(E.before_failure.sum())}回）")
for d, t in FAILS.items():
    w = E[(E.equipment_id == d) & E.before_failure].sort_values("alarm_at")
    first = w.iloc[0] if len(w) else None
    lead = "鳴らず" if first is None else f"{(pd.Timestamp(t) - first.alarm_at).total_seconds() / 3600:.1f}時間前（{first.metric}、{first.alarm_at}）"
    print(f"  {d} 故障{t} → {lead}")
print("\n故障と関係のない警報")
print(E[~E.before_failure].to_string(index=False))
