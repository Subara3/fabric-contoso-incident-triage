"""包装機1号機のシール不良を見逃していた原因と、直した効果を確かめる。
前のルール（号機どうしの差も7日の平均にしていた）、いまのルール、いまのルールで揺れの下限を0.1%に下げた場合で
センサーの系列に点数を付け直し、警報がどう変わるかを比べる。レイクハウスのテーブルは変えない。
使い方: run_local.py で 01 まで動かしたあと、handson/ で python tools/missed_failure_check.py
"""
import contextlib, io, os, shutil, tempfile
from pathlib import Path
import numpy as np, pandas as pd
os.environ.setdefault("HANDSON_BASE", "local_lakehouse")
exec(open("src/_common.py", encoding="utf-8").read())
src = open("src/02_異常を見つける.py", encoding="utf-8").read()
SCORE = ("import re\nEQUIP_PEER = re.compile(r'peer:[A-Z]{3}-\\d{2}-[A-Z]{3}-\\d{2}:')\n"
         "COUNT_PREFIX = ('inq', 'resign', 'cancel', 'app_error')\n" + "def score" + src.split("def score")[1].split("parts = []")[0])
# 前のルールに戻す置き換え（号機どうしの差もセンサー以外と同じく7日の平均にする）
PEER_AS_SENSOR = ('is_sensor = name.startswith("sensor") or EQUIP_PEER.match(name) is not None', 'is_sensor = name.startswith("sensor")')
FLOOR = ('rel = 0.003 if', 'rel = 0.001 if')
for old, _ in (PEER_AS_SENSOR, FLOOR):
    assert SCORE.count(old) == 1, old  # 02を書き換えたら、ここも合わせる

sd = load_table("series_daily").fillna({"keys": ""})
sens = sd[sd.series.str.startswith(SENSOR)]
fh = pd.read_csv(DATA / "02_manufacturing_iot/failure_history.csv", parse_dates=["occurred_at"])
fails = fh[(fh.event_type == "故障") & (fh.occurred_at >= sens.date.min())].assign(day=lambda x: x.occurred_at.dt.normalize())


def run(*changes):
    code = SCORE
    for old, new in changes:
        code = code.replace(old, new)
    ns = {"np": np, "pd": pd}; exec(code, ns)
    parts = []
    for (dom, name, keys), g in sens.groupby(["domain", "series", "keys"]):
        sc = ns["score"](g, name).dropna(how="all")
        sc["s"] = sc[["spike", "drift"]].abs().max(axis=1)
        sc["kind"] = np.where(sc.spike.abs() >= sc.drift.abs(), "spike", "drift")
        sc["dir"] = np.sign(np.where(sc.kind == "spike", sc.spike, sc.drift))
        parts.append(sc.reset_index().assign(domain=dom, series=name, keys=keys))
    scores = pd.concat(parts, ignore_index=True)
    return scores, sensor_alarms(make_episodes(scores, 5), fails[["equipment_id", "day"]])


def lead(alarms, eq):
    day = fails[fails.equipment_id == eq].day.iloc[0]
    a = alarms[(alarms.equipment_id == eq) & (alarms.start <= day) & (alarms.start >= day - pd.Timedelta(days=30))]
    return "鳴らない" if a.empty else ("当日" if a.start.min() == day else f"{(day - a.start.min()).days}日前")


rows, kept = [], {}
for label, changes in [("前のルール（号機どうしの差も7日平均）", [PEER_AS_SENSOR]), ("いまのルール", []),
                       ("いまのルールで揺れの下限を0.3%から0.1%にする", [FLOOR])]:
    scores, alarms = run(*changes)
    kept[label] = scores
    rows.append({"点数の付け方": label, "センサーの警報": len(alarms), "当たり": int(alarms.hit.sum()), "空振り": int((~alarms.hit).sum()),
                 **{f.equipment_id: lead(alarms, f.equipment_id) for f in fails.itertuples()}})
print(pd.DataFrame(rows).to_string(index=False))

print("\n包装機1号機のシール温度（日平均）。8月までと、9月1日から故障の前の稼働日まで")
m = sd[sd.series == "sensor_mean:PKG-01:temperature_c"].set_index("date").value
before, sep = m[:"2026-08-31"].tail(28), m["2026-09-01":"2026-09-23"]
noise = (before - before.median()).abs().median() * 1.4826
print(f"8月までの28稼働日：中央値{before.median():.2f}℃、日ごとの揺れ（MAD×1.4826）{noise:.3f}℃")
print(f"9月：中央値との差は{(sep - before.median()).min():.2f}〜{(sep - before.median()).max():.2f}℃（揺れの{abs((sep - before.median()).max()) / noise:.0f}〜{abs((sep - before.median()).min()) / noise:.0f}倍）")
print(f"点数を割る揺れの下限：中央値の0.3%＝{before.median() * 0.003:.2f}℃")

print("\n2号機との差（peer:PKG-01-PKG-02:temperature_c）の点数。前のルールと、いまのルール")
name = "peer:PKG-01-PKG-02:temperature_c"
a, b = [kept[k][kept[k].series == name].set_index("date").s for k in ("前のルール（号機どうしの差も7日平均）", "いまのルール")]
v = sd[sd.series == name].set_index("date").value
print(pd.DataFrame({"差(℃)": v, "前": a, "いま": b})["2026-08-31":"2026-09-24"].dropna(subset=["差(℃)"]).round(2).to_string())

print("\nセンサーの警報の中身（設備ごと）。前のルールと、いまのルール")
for k in ("前のルール（号機どうしの差も7日平均）", "いまのルール"):
    al = sensor_alarms(make_episodes(kept[k], 5), fails[["equipment_id", "day"]])
    print(k); print(al.sort_values("start").to_string(index=False))


def replay(change):
    """テーブルの写しを一時フォルダに作り、そこで02（書き換えた版）と05を動かす。元のテーブルは変えない"""
    tmp = Path(tempfile.mkdtemp()) / "Tables"
    shutil.copytree(TABLES, tmp)
    common = open("src/_common.py", encoding="utf-8").read() + f"\nTABLES = Path(r'{tmp}')\n"
    for nb, ch in (("02_異常を見つける", change), ("05_事件にまとめる", None)):
        body = open(f"src/{nb}.py", encoding="utf-8").read()
        if ch:
            assert body.count(ch[0]) == 1
            body = body.replace(*ch)
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(common + body, nb, "exec"), {"__name__": "__main__"})
    out = [pd.read_parquet(tmp / f"{n}.parquet") for n in ("episodes", "release_checks", "incidents", "incident_members")]
    shutil.rmtree(tmp.parent)
    return out


print("\n前のルールで、事件のまとめまで動かし直す（数分かかります）")
now = load_table("incidents")
ep, rc, inc, mem = replay(PEER_AS_SENSOR)
print(f"警報{len(ep) + len(rc)}件、事件{len(inc)}件、証拠が2種類以上{int(inc.corroborated.sum())}件、一度でも要確認に出た事件{int(inc.first_review.notna().sum())}件"
      f"（いまのルールでは{int(now.first_review.notna().sum())}件）")
cols = ["incident_id", "first_review", "review_end", "domains", "records", "anomalies"]
ever, ever_now = inc[inc.first_review.notna()], now[now.first_review.notna()]
print("前のルールでだけ要確認に出る事件"); print(ever[~ever.incident_id.isin(ever_now.incident_id)][cols].to_string(index=False))
print("いまのルールでだけ要確認に出る事件"); print(ever_now[~ever_now.incident_id.isin(ever.incident_id)][cols].to_string(index=False))
