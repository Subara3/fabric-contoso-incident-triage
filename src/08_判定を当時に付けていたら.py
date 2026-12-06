# %% [markdown]
# # 判定を当時に付けていたら（08）
# 07の決まりでは、閾値が変わるのは判定した日より後の日だけです。配布データは2026年10月で終わっているので、いま付けた判定は過去の警報を変えません。
#
# そこで、過去を再生して確かめます。事件が初めて要確認に出た日（05の`first_review`）の7日後に、担当者がいまと同じ判定を付けていたとします。
# そのとき、誤検知と判定された系列の警報が、その後どれだけ減ったかを数えます。本物の事件に入っていた警報まで消えていないかも見ます。
#
# 後半では、要確認ではなく「センサーの警報をすべて点検する」運用で同じことを確かめます。点検して何も無かった警報を、そのたびに誤検知と判定していたとします。

# %%
DELAY_DAYS = 7
scores = load_table("scores_daily")
incidents = load_table("incidents")
members = load_table("incident_members")
judgments = load_judgments()
sim = incidents[incidents.first_review.notna()][["incident_id", "first_review"]].merge(judgments[["incident_id", "verdict"]], on="incident_id")
sim["judged_at"] = sim.first_review + pd.Timedelta(days=DELAY_DAYS)
print(sim.sort_values("first_review").to_string(index=False))
print("、".join(f"{k}{v}件" for k, v in sim.verdict.value_counts().items()))

# %%
th = thresholds_from(sim, members)
before, after = make_episodes(scores, 5), make_episodes(scores, 5, th)
rows = []
for r in th.itertuples():
    b = before[(before.series == r.series) & (before.end >= r.from_date)]
    a = after[(after.series == r.series) & (after.end >= r.from_date)]
    gone = b[~b.start.isin(a.start)]
    # 消えた警報が入っていた事件のうち、証拠が2種類以上あったもの
    hit = members[(members.series == r.series) & members.start.isin(gone.start)].merge(incidents[["incident_id", "n_domains"]], on="incident_id")
    rows.append(dict(series=r.series, from_date=r.from_date, days_left=(scores.date.max() - r.from_date).days,
                     alarms_before=len(b), alarms_after=len(a), lost_in_corroborated=int((hit.n_domains >= 2).sum())))
replay = pd.DataFrame(rows, columns=["series", "from_date", "days_left", "alarms_before", "alarms_after", "lost_in_corroborated"])
save_table(replay, "judgment_replay")

# %% [markdown]
# ## ここまでで見えるもの
# 閾値を上げた系列ごとに、判定した日からデータの最後の日までの警報の数を、上げる前と後で比べます。
# `lost_in_corroborated`は、消えた警報のうち、証拠が2種類以上ある事件に入っていたものの数です。0でなければ、判定の返しが本物の裏付けを消したおそれがあります。

# %%
print(replay.to_string(index=False) if len(replay) else "閾値を上げた系列はありません")
print(f"異常の区間{len(before)}件 → {len(after)}件")

# %% [markdown]
# ## センサーの警報をすべて点検する運用で再生する
# 06では、センサーの警報が鳴るたびに点検する運用の空振りを数えました。この運用に判定の返しを足します。
#
# - 警報を始まった日の順に見る。当たり（30日以内にその設備が故障した）なら、その警報の系列は閾値を上げない
# - 空振りなら、点検した担当者が誤検知と判定したとする。その警報の系列の閾値を、警報が始まった日の翌日から8に上げる
# - 閾値を上げたら、それより後の警報を作り直して続ける
#
# 空振りがどれだけ減るかと、当たりの警報まで消えていないかを見ます。

# %%
fh = pd.read_csv(DATA / "02_manufacturing_iot/failure_history.csv", parse_dates=["occurred_at"])
fails = fh[fh.event_type == "故障"].assign(day=lambda x: x.occurred_at.dt.normalize())
pm = fh[fh.event_type == "予防保全"].groupby("equipment_id").repair_cost_jpy.median()
base = sensor_alarms(make_episodes(scores, 5), fails)

th_all, seen, protected = NO_THRESHOLDS.copy(), set(), set()
while True:
    alarms = sensor_alarms(make_episodes(scores, 5, th_all), fails)
    todo = alarms[[(a.equipment_id, a.start) not in seen for a in alarms.itertuples()]]
    if todo.empty:
        break
    a = todo.iloc[0]
    seen.add((a.equipment_id, a.start))
    if a.hit:
        protected |= a.series
        continue
    new = [s for s in sorted(a.series) if s not in protected and s not in set(th_all.series)]
    th_all = pd.concat([th_all, pd.DataFrame({"series": new, "threshold": 8.0, "from_date": a.start + pd.Timedelta(days=1),
                                               "reason": "誤検知の判定"})], ignore_index=True)

cost_of = lambda al: int(al[~al.hit].equipment_id.map(pm).sum())
all_replay = pd.DataFrame([
    dict(mode="判定を返さない", alarms=len(base), hits=int(base.hit.sum()), hits_before=int(base.hit_before.sum()),
         false_alarms=int((~base.hit).sum()), false_cost_jpy=cost_of(base)),
    dict(mode="空振りのたびに判定を返す", alarms=len(alarms), hits=int(alarms.hit.sum()), hits_before=int(alarms.hit_before.sum()),
         false_alarms=int((~alarms.hit).sum()), false_cost_jpy=cost_of(alarms)),
])
save_table(all_replay, "judgment_replay_all")
print(th_all[["series", "from_date"]].to_string(index=False))
print()
print(all_replay.rename(columns={"mode": "運用", "alarms": "警報", "hits": "当たり", "hits_before": "うち故障より前", "false_alarms": "空振り",
                                 "false_cost_jpy": "空振りの点検コスト"}).to_string(index=False))

