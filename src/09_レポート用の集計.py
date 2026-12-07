# %% [markdown]
# # レポート用の集計（09）
# Power BIのレポートに出す数字を、小さなテーブルにまとめます。
# レポートの側では計算をせず、ここで作ったテーブルをそのままグラフにします。
#
# - `report_funnel`：警報から要確認まで、段階ごとの件数
# - `report_domain`：部門ごとの警報の件数
# - `report_lead`：要確認に出たのが、故障や修正の何日前だったか
# - `report_cost`：点検のきっかけごとの、防げた金額と空振りの点検費
#
# 列の名前は、グラフにそのまま出るので日本語にしています。

# %%
ep = pd.concat([load_table("episodes"), load_table("release_checks")], ignore_index=True)
incidents = load_table("incidents")
cost = load_table("cost")
cost_summary = load_table("cost_summary")

report_funnel = pd.DataFrame({
    "順番": [1, 2, 3, 4],
    "段階": ["1 警報", "2 事件", "3 証拠が2種類以上", "4 要確認に出た"],
    "件数": [len(ep), len(incidents), int(incidents.corroborated.sum()), int(incidents.first_review.notna().sum())],
})
save_table(report_funnel, "report_funnel")
print(report_funnel.to_string(index=False))

# %%
report_domain = (ep.groupby("domain").size().rename("警報の件数").reset_index()
                 .rename(columns={"domain": "部門"}).sort_values("警報の件数", ascending=False))
save_table(report_domain, "report_domain")
print(report_domain.to_string(index=False))

# %%
# 同じ出来事（焙煎機2号機の故障と回収）が2行あるので、回収の行は外す
lead = cost[cost.review_lead_days.notna() & ~cost.incident.str.contains("回収")]
report_lead = pd.DataFrame({
    "事件": lead.incident.values,
    "要確認に出た日": pd.to_datetime(lead.review_day).dt.date.values,
    "何日前に要確認に出たか": lead.review_lead_days.astype(int).values,
})
save_table(report_lead, "report_lead")
print(report_lead.to_string(index=False))

# %%
report_cost = pd.DataFrame({
    "点検のきっかけ": cost_summary["mode"].values,
    "防げた金額": cost_summary.saved_jpy.values,
    "回収を除いた防げた金額": cost_summary.saved_without_recall_jpy.values,
    "空振りの点検の回数": cost_summary.false_checks.values,
    "空振りの点検費": cost_summary.check_cost_jpy.values,
})
save_table(report_cost, "report_cost")
print(report_cost.to_string(index=False))
