"""kql/02_detect.kql と同じ計算を pandas でなぞり、KQL の結果と照らす数字を出す。
KQL 版はノートブック 02 を単純にしたもの：
  - MAD は「過去28稼働日の値と、その中央値との差」の中央値（ノートブックは日ごとの基準値との差）
  - 下限は 基準値×0.3% と 過去90稼働日の標準偏差×0.5 の大きいほう
  - 日平均・日最大の作り方は kql/01_setup.kql と同じ（999.9 と -1.0 を除く、上下1%を切りそろえる、日最大は99%点）。
    KQL の percentile() は近似なので、小数点以下がわずかに違うことがある
使い方: python -P tools/kql_emulate.py <sensor_readings フォルダ>
"""
import glob
import sys
import numpy as np
import pandas as pd

files = sorted(glob.glob(sys.argv[1] + "/*.csv"))
s = pd.concat(pd.read_csv(f, parse_dates=["timestamp"]) for f in files)
s = s[s.status == "RUN"]
s["day"] = s.timestamp.dt.normalize()
metrics = ["temperature_c", "vibration_mm_s", "current_a", "pressure_kpa", "speed_rpm"]
d = s.melt(id_vars=["equipment_id", "day"], value_vars=metrics, var_name="metric").dropna()
# kql/01_setup.kql の SensorDaily() と同じ規則：計測できなかった印を除き、上下1%を切りそろえた平均と、99%点
d = d[d.value != d.metric.map({"temperature_c": 999.9, "current_a": -1.0})]
key = ["equipment_id", "metric", "day"]
q = d.groupby(key).value.quantile([0.01, 0.99]).unstack().set_axis(["p01", "p99"], axis=1)
d = d.join(q, on=key)
d["trimmed"] = d.value.clip(d.p01, d.p99)
d = d.groupby(key).agg(v_mean=("trimmed", "mean"), v_max=("p99", "first")).reset_index()
d = d.melt(id_vars=["equipment_id", "metric", "day"], var_name="stat", value_name="v")


def med(a):
    return float(np.median(a)) if len(a) else np.nan


out = []
for (eq, m, st), g in d.groupby(["equipment_id", "metric", "stat"]):
    v = g.sort_values("day").v.to_numpy()
    days = g.sort_values("day").day.to_numpy()
    for i in range(len(v)):
        p28 = v[max(0, i - 28):i]
        if len(p28) < 21:
            continue
        base = med(p28)
        mad = 1.4826 * med(np.abs(p28 - base))
        sd90 = np.std(v[max(0, i - 90):i], ddof=1) if i >= 2 else 0
        floor = max(abs(base) * 0.003, sd90 * 0.5, 1e-6)
        spike = (v[i] - base) / max(mad, floor)
        pd28 = v[max(0, i - 35):max(0, i - 7)]
        m7w = v[max(0, i - 6):i + 1]
        drift = np.nan
        if len(pd28) >= 21 and len(m7w) >= 5:
            bd = med(pd28)
            madd = 1.4826 * med(np.abs(pd28 - bd))
            drift = (m7w.mean() - bd) / (max(madd, floor) / np.sqrt(7)) / 3
        out.append((eq, m, st, days[i], v[i], spike, drift))
r = pd.DataFrame(out, columns=["equipment_id", "metric", "stat", "day", "v", "spike", "drift"])
r["score"] = r[["spike", "drift"]].abs().max(axis=1)
hit = r[r.score >= 5]
first = hit.groupby(["equipment_id", "metric"]).day.agg(["min", "count"])
print("点数5以上の日（設備×指標）の最初の日と日数")
print(first.to_string())
for eq, m, a, b in [("RST-02", "temperature_c", "2026-07-01", "2026-07-21"), ("GRD-01", "vibration_mm_s", "2026-05-28", "2026-06-18"),
                    ("PKG-01", "temperature_c", "2026-09-01", "2026-09-24")]:
    x = r[(r.equipment_id == eq) & (r.metric == m) & (r.day >= a) & (r.day <= b)]
    print(f"\n{eq} {m}")
    print(x.pivot_table(index="day", columns="stat", values="score").round(1).to_string())
