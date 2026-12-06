# %% [markdown]
# # 金額にする（06）
# 「何日早く気づけたか」を、「いくらの損を防げたか」に直します。
#
# 置いた前提（どれもデータから取れる値だけを使っています）：
# - 仕組みが鳴った日の翌日から、その設備を止めて点検したとする
# - 回収：鳴った日の翌日以降に作られ、回収・交換になったロットは防げたとする。1袋の損は、交換品の原価（`products.unit_cost`）で数える。送料や対応の人件費は入れないので、少なめの見積もりになる
# - 故障：故障の代わりに予防保全をしたとする。防げた金額は「故障の修理費 − その設備の予防保全の修理費（中央値）」。止まった時間も同じように比べる
# - 故障の30日前から前日までに、その設備のセンサーの系列が鳴ったときだけ「防げた」とする。故障の当日に初めて鳴ったものと、鳴らなかったものは0円
# - アプリ：Androidの決済完了率が、ふだん（直前28日の中央値）より下がった分を失った注文とし、鳴った日の翌日から修正版までの分を防げたとする。1件の金額は受注の平均
#
# この前提には裏があります。「鳴ったら翌日に止めて点検する」のなら、何も起きていないのに鳴ったときも止めて点検することになります。
# 後半で、空振りの回数とその点検コストを数え、防げた金額から引きます。

# %%
import glob
import json

ep = pd.concat([load_table("episodes"), load_table("release_checks")], ignore_index=True)


def first_alarm(prefixes, after, before):
    h = ep[ep.series.str.startswith(tuple(prefixes)) & (ep.end >= after) & (ep.start <= before)].sort_values("start")
    return (h.start.iloc[0], h.series.iloc[0]) if len(h) else (pd.NaT, None)


rows = []
pl = pd.read_csv(DATA / "02_manufacturing_iot/production_lots.csv", parse_dates=["production_date"])
pr = pd.read_csv(DATA / "01_retail_ec/products.csv").set_index("product_id")
fh = pd.read_csv(DATA / "02_manufacturing_iot/failure_history.csv", parse_dates=["occurred_at"])
pm = fh[fh.event_type == "予防保全"].groupby("equipment_id")[["repair_cost_jpy", "downtime_minutes"]].median()

# %% [markdown]
# ## 回収（焙煎機2号機）

# %%
rec = pl[pl.hold_status == "回収・交換対象"].copy()
rec["loss"] = rec.produced_qty * rec.product_id.map(pr.unit_cost)
found = pd.Timestamp("2026-07-21")
day, s = first_alarm(["sensor_mean:RST-02:temperature", "sensor_max:RST-02:temperature", "lot_oos:RST-02"], pd.Timestamp("2026-07-01"), found)
saved = rec[rec.production_date > day]
rows.append(dict(incident="焙煎機2号機の温度ずれ→回収", alarm=day, found=found, first_series=s,
                 detail=f"回収{len(saved)}/{len(rec)}ロット・{saved.produced_qty.sum():,}/{rec.produced_qty.sum():,}袋",
                 saved_jpy=int(saved.loss.sum()), actual_loss_jpy=int(rec.loss.sum())))

# %% [markdown]
# ## 故障 → 予防保全に置き換え

# %%
SENSOR = ("sensor_mean:", "sensor_max:", "peer:")
sensor_from = ep[ep.series.str.startswith(SENSOR)].start.min() - pd.Timedelta(days=30)  # センサーのある期間の故障だけを見る
for f in fh[(fh.event_type == "故障") & (fh.occurred_at >= sensor_from)].sort_values("occurred_at").itertuples():
    eq, found = f.equipment_id, f.occurred_at.normalize()
    h = ep[ep.series.str.startswith(SENSOR) & ep.series.str.contains(eq) & (ep.start >= found - pd.Timedelta(days=30)) & (ep.start <= found)]
    h = h.sort_values(["start", "days"], ascending=[True, False])
    if h.empty:
        rows.append(dict(incident=f"{eq} {f.failure_mode}", alarm=pd.NaT, found=found, first_series=None, detail="見逃し",
                         saved_jpy=0, actual_loss_jpy=int(f.repair_cost_jpy)))
        continue
    day, s = h.start.iloc[0], h.series.iloc[0]
    if day >= found:
        rows.append(dict(incident=f"{eq} {f.failure_mode}", alarm=day, found=found, first_series=s, detail="当日に鳴った（予兆はつかめていない）",
                         saved_jpy=0, actual_loss_jpy=int(f.repair_cost_jpy)))
        continue
    dc = int(f.repair_cost_jpy - pm.loc[eq, "repair_cost_jpy"])
    dm = int(f.downtime_minutes - pm.loc[eq, "downtime_minutes"])
    rows.append(dict(incident=f"{eq} {f.failure_mode}", alarm=day, found=found, first_series=s,
                     detail=f"停止{f.downtime_minutes}分 → {int(pm.loc[eq, 'downtime_minutes'])}分（差{dm}分）",
                     saved_jpy=max(dc, 0), actual_loss_jpy=int(f.repair_cost_jpy)))

# %% [markdown]
# ## アプリの決済不具合

# %%
ev = []
for fp in sorted(glob.glob(str(DATA / "08_app_logs/events/*"))):
    with open(fp, encoding="utf-8") as fh_:
        for line in fh_:
            e = json.loads(line)
            if "eventId" in e or e.get("event_name") not in ("begin_checkout", "purchase"):
                continue
            ev.append(((e.get("device") or {}).get("platform"), e["event_name"], e["event_timestamp"]))
ev = pd.DataFrame(ev, columns=["plat", "name", "ts"])
ev["date"] = pd.to_datetime(ev.ts, utc=True).dt.tz_convert("Asia/Tokyo").dt.tz_localize(None).dt.normalize()
a = ev[ev.plat == "Android"].groupby(["date", "name"]).size().unstack(fill_value=0)
a["conv"] = a.purchase / a.begin_checkout
base = a.conv.loc[:"2026-09-15"].tail(28).median()
bug = a.loc["2026-09-16":"2026-09-22"].copy()
bug["lost"] = (bug.begin_checkout * (base - bug.conv)).clip(lower=0)
o = pd.concat(pd.read_csv(f, usecols=["channel", "total_incl_tax"]) for f in glob.glob(str(DATA / "01_retail_ec/orders/*_2026.csv")))
aov = o[o.channel == "オンラインストア"].total_incl_tax.mean()
found = pd.Timestamp("2026-09-22")
day, s = first_alarm(["checkout_conv:Android", "peer:checkout_conv", "inq_cat:注文・決済", "app_error", "release_check:Android"], pd.Timestamp("2026-09-16"), found)
saved = bug.loc[bug.index > day, "lost"].sum()
rows.append(dict(incident="アプリ5.4.0 Android決済不具合", alarm=day, found=found, first_series=s,
                 detail=f"失った注文{bug.lost.sum():.0f}件のうち{saved:.0f}件（ふだんの完了率{base:.0%}）",
                 saved_jpy=int(saved * aov), actual_loss_jpy=int(bug.lost.sum() * aov)))

# %% [markdown]
# ## 防げた金額

# %%
cost = pd.DataFrame(rows)
cost["lead_days"] = (cost.found - cost.alarm).dt.days.astype("Int64")  # 見逃しは空
save_table(cost, "cost")
print(cost[["incident", "alarm", "found", "lead_days", "detail", "saved_jpy"]].to_string(index=False))
print(f"\n防げた金額の合計{cost.saved_jpy.sum():,}円")

# %% [markdown]
# ## 空振りの回数と、その点検コスト
# 設備ごとに、センサーの系列（日平均・日最大・相手との差）の異常の区間をまとめて「警報」にします。同じ設備の区間は、3日以内の隙間ならひとつの警報と数えます。温度と振動が同じ週に鳴っても、点検に行くのは1回だからです。
#
# - 当たり：警報が始まった日から30日以内（当日を含む）に、その設備の故障記録がある。そのうち、故障の前日までに始まったものを「故障より前」として分けて出す
# - 空振り：それ以外
# - 最大値が1日だけ：日最大の系列だけが、1日だけ鳴った警報。続かなかった短い山で、空振りの中身を見る手がかりになる
#
# 置いた前提：
# - 空振り1回のコストは、その設備の予防保全1回分（修理費と停止時間の中央値）とする。見るだけで済む点検はもっと軽いので、多めの見積もりになる
# - 止めたあいだに作れなかった分の損は入れない。停止時間は分のまま別に出す
# - 相手との差の系列（`peer:RST-02-RST-01`など）は、名前の先頭の設備の警報として数える
# - センサーのデータは2026年5月〜10月の6か月分だけなので、数えているのもこの6か月の警報。上の「防げた金額」も同じ6か月の事件

# %%
sens = ep[ep.series.str.startswith(SENSOR)].copy()
sens["equipment_id"] = sens.series.str.extract(r"^[a-z_]+:([A-Z]{3}-\d{2})", expand=False)
sens = sens.dropna(subset=["equipment_id"]).sort_values(["equipment_id", "start"])
fails = fh[fh.event_type == "故障"].assign(day=lambda x: x.occurred_at.dt.normalize())

alarms = []
for eq, g in sens.groupby("equipment_id"):
    cur = None
    for r in g.itertuples():
        one_day_max = r.series.startswith("sensor_max:") and r.days == 1
        if cur and r.start <= cur["end"] + pd.Timedelta(days=3):
            cur["end"] = max(cur["end"], r.end)
            cur["max_1day_only"] &= one_day_max
        else:
            cur = dict(equipment_id=eq, start=r.start, end=r.end, max_1day_only=one_day_max)
            alarms.append(cur)
alarms = pd.DataFrame(alarms)
alarms["hit"] = [((fails.equipment_id == a.equipment_id) & (fails.day >= a.start) & (fails.day <= a.start + pd.Timedelta(days=30))).any()
                 for a in alarms.itertuples()]
alarms["hit_before"] = [((fails.equipment_id == a.equipment_id) & (fails.day > a.start) & (fails.day <= a.start + pd.Timedelta(days=30))).any()
                        for a in alarms.itertuples()]

alarm_load = alarms.groupby("equipment_id").agg(alarms=("hit", "size"), hits=("hit", "sum"), hits_before=("hit_before", "sum")).reset_index()
alarm_load["false_alarms"] = alarm_load.alarms - alarm_load.hits
alarm_load["false_max_1day_only"] = (alarms[~alarms.hit].groupby("equipment_id").max_1day_only.sum()
                                     .reindex(alarm_load.equipment_id).fillna(0).astype(int).values)
alarm_load["inspect_cost_jpy"] = alarm_load.equipment_id.map(pm.repair_cost_jpy).astype(int)
alarm_load["inspect_minutes"] = alarm_load.equipment_id.map(pm.downtime_minutes).round().astype(int)
alarm_load["false_cost_jpy"] = alarm_load.false_alarms * alarm_load.inspect_cost_jpy
alarm_load["false_minutes"] = alarm_load.false_alarms * alarm_load.inspect_minutes
save_table(alarm_load, "alarm_load")
print(alarm_load.rename(columns={"equipment_id": "設備", "alarms": "警報", "hits": "当たり", "hits_before": "うち故障より前", "false_alarms": "空振り",
                                 "false_max_1day_only": "空振りのうち最大値が1日だけ", "inspect_cost_jpy": "点検1回(円)",
                                 "inspect_minutes": "点検1回(分)", "false_cost_jpy": "空振りのコスト(円)",
                                 "false_minutes": "空振りの停止(分)"}).to_string(index=False))

# %% [markdown]
# ## ここまでで見えるもの
# 防げた金額から、空振りの点検コストを引きます。

# %%
saved, wasted = int(cost.saved_jpy.sum()), int(alarm_load.false_cost_jpy.sum())
print(f"警報{alarm_load.alarms.sum()}回のうち、当たり{alarm_load.hits.sum()}回（故障より前に鳴ったもの{alarm_load.hits_before.sum()}回）、空振り{alarm_load.false_alarms.sum()}回"
      f"（空振りのうち、最大値が1日だけ鳴ったもの{alarm_load.false_max_1day_only.sum()}回）")
print(f"防げた金額{saved:,}円 − 空振りの点検コスト{wasted:,}円（停止{alarm_load.false_minutes.sum():,}分） = 差し引き{saved - wasted:,}円")
