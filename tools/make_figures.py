"""記事の図を作る（手元で01まで動かしたあと、handson/ で python tools/make_figures.py 出力フォルダ）"""
import sys
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "figures"); OUT.mkdir(parents=True, exist_ok=True)
BLUE, ORANGE, INK, SUB, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": ["BIZ UDGothic", "Yu Gothic", "Meiryo"], "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": SUB, "xtick.color": SUB, "ytick.color": SUB, "text.color": INK, "axes.titlesize": 11,
                     "axes.titleweight": "bold", "axes.titlelocation": "left", "figure.dpi": 200})
RAW = Path("local_lakehouse/Files/raw/contoso-coffee-dummy-data/data/02_manufacturing_iot")
sd = pd.read_parquet("local_lakehouse/Tables/series_daily.parquet"); sd["date"] = pd.to_datetime(sd.date)
daily = lambda name, a, b: sd[(sd.series == name) & (sd.date >= a) & (sd.date <= b)].set_index("date").value


def style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)


# 図1：包装機1号機のシール温度。上は9月11日の1分ごとの値、下は日平均
m = pd.read_csv(RAW / "sensor_readings/sensor_readings_2026-09.csv", parse_dates=["timestamp"])
d = m[(m.equipment_id == "PKG-01") & (m.timestamp.dt.normalize() == "2026-09-11") & (m.status == "RUN")].set_index("timestamp").temperature_c
fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 6.2), gridspec_kw={"hspace": 0.55})
a1.plot(d.index, d.values, color=BLUE, linewidth=1.2)
peak = d.idxmax()
a1.plot([peak], [d.max()], "o", color=BLUE, markersize=6, markeredgecolor="white", markeredgewidth=1.5)
a1.annotate(f"{peak:%H:%M} に1分だけ {d.max():.1f}℃\n（計測できなかった印）", (peak, d.max()), xytext=(18, -6), textcoords="offset points", va="top", fontsize=10)
a1.set_ylim(0, 1100); a1.set_ylabel("℃"); a1.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
a1.set_title("包装機1号機のシール温度（2026年9月11日の稼働中、1分ごと）"); style(a1)
x = daily("sensor_mean:PKG-01:temperature_c", "2026-08-17", "2026-09-24")
a2.plot(x.index, x.values, color=BLUE, linewidth=2, marker="o", markersize=4)
base = x[:"2026-08-31"].mean()
a2.axhline(base, color=SUB, linewidth=0.8, linestyle=(0, (4, 3)))
a2.annotate(f"8月後半の平均 {base:.2f}℃", (x.index[0], base), xytext=(0, 5), textcoords="offset points", color=SUB, fontsize=9)
a2.annotate("9/24 シール不良で故障", (x.index[-1], x.values[-1]), xytext=(-8, 2), textcoords="offset points", ha="right", va="center", fontsize=10)
a2.annotate("9/1 から 0.1〜0.3℃ 低い日が続く", (pd.Timestamp("2026-09-08"), 164.42), ha="center", color=SUB, fontsize=9)
a2.set_ylim(163.6, 165.0); a2.set_ylabel("℃"); a2.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO)); a2.xaxis.set_major_formatter(mdates.DateFormatter("%-m/%-d" if sys.platform != "win32" else "%#m/%#d"))
a2.set_title("同じ温度の日平均（999.9℃ を除いたあと）"); style(a2)
fig.savefig(OUT / "fig-pkg01-seal-temperature.png", bbox_inches="tight", facecolor="white"); plt.close(fig)

# 図2：焙煎機2号機と1号機の温度の日平均
r2 = daily("sensor_mean:RST-02:temperature_c", "2026-06-22", "2026-07-22")
r1 = daily("sensor_mean:RST-01:temperature_c", "2026-06-22", "2026-07-22")
fig, ax = plt.subplots(figsize=(8, 4.2))
ax.plot(r2.index, r2.values, color=BLUE, linewidth=2, marker="o", markersize=4, label="焙煎機2号機")
ax.plot(r1.index, r1.values, color=ORANGE, linewidth=2, marker="o", markersize=4, label="焙煎機1号機")
ax.annotate("2号機", (r2.index[2], r2.values[2]), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=10)
ax.annotate("1号機", (r1.index[2], r1.values[2]), xytext=(0, -15), textcoords="offset points", ha="center", fontsize=10)
for day, text, dy in (("2026-07-08", "7/8 製造と品質が同じ日に鳴り\n要確認に出た", 229.5), ("2026-07-21", "7/21 故障", 222.5)):
    ax.axvline(pd.Timestamp(day), color=SUB, linewidth=0.8, linestyle=(0, (4, 3)))
    ax.annotate(text, (pd.Timestamp(day), dy), xytext=(-5, 0), textcoords="offset points", ha="right", va="top", fontsize=9, color=INK)
ax.set_ylim(214, 234); ax.set_ylabel("℃"); ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO)); ax.xaxis.set_major_formatter(mdates.DateFormatter("%#m/%#d" if sys.platform == "win32" else "%-m/%-d"))
ax.set_title("焙煎機の温度（日平均、2026年6月22日〜7月22日）", pad=28); style(ax)
ax.legend(loc="lower left", frameon=False, ncol=2, bbox_to_anchor=(-0.01, 1.0), handlelength=1.6, columnspacing=1.4)
fig.savefig(OUT / "fig-rst02-temperature.png", bbox_inches="tight", facecolor="white"); plt.close(fig)
print("wrote", [p.name for p in OUT.glob("fig-*.png")])
