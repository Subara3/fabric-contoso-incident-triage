# %% [markdown]
# # 判定を当時に付けていたら（08）
# 07の決まりでは、閾値が変わるのは判定した日より後の日だけです。配布データは2026年10月で終わっているので、いま付けた判定は過去の警報を変えません。
#
# そこで、過去を再生して確かめます。事件が初めて要確認に出た日（05の`first_review`）の7日後に、担当者がいまと同じ判定を付けていたとします。
# そのとき、誤検知と判定された系列の警報が、その後どれだけ減ったかを数えます。本物の事件に入っていた警報まで消えていないかも見ます。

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
