# %% [markdown]
# # 判定を検知に返す（07）
# 業務アプリで、担当者が事件ごとに「本物」「誤検知」「保留」を付けます。判定はSQL databaseの`judgments`テーブルに入り、OneLakeにも自動で写されます。
# このノートブックは、その判定を読んで系列ごとの閾値を作ります。
#
# 決まりは1つだけです。
# - 「誤検知」と判定された事件に含まれていて、「本物」と判定された事件には一度も出てこない系列は、閾値を5から8に上げる
#
# 04の表で見たとおり、閾値8は強い変化だけが鳴る高さです。誤検知を出した系列でも、大きく動いたときには知らせが届きます。
#
# 判定のテーブルは、レイクハウスに`judgments`という名前のショートカットを作って読みます（作り方は記事を見てください）。

# %%
if table_exists("judgments"):
    judgments = load_table("judgments")
else:  # 手元で試すとき：動作確認用の判定例
    judgments = pd.read_csv(FILES / "judgments_sample.csv")
    print("judgmentsのショートカットが無いので、判定例（Files/judgments_sample.csv：記事で調べた要確認9件の判定）を使います")
judgments.columns = [c.lower() for c in judgments.columns]  # SQL databaseから来ると列名の大小が変わることがある
# 業務アプリは英数字で保存する（GraphQLの決まり）。ここで日本語にそろえる
judgments["verdict"] = judgments.verdict.replace({"real": "本物", "false_positive": "誤検知", "hold": "保留"})
judgments = judgments.sort_values("judged_at").groupby("incident_id").tail(1)  # 同じ事件は最後の判定を使う
print(judgments.verdict.value_counts().to_string())

# %%
if table_exists("incident_members"):
    members = load_table("incident_members")
    members = members[members.src == "異常"]
    j = members.merge(judgments[["incident_id", "verdict"]], on="incident_id")
    per = j.groupby("series").verdict.agg(n_false=lambda x: (x == "誤検知").sum(), n_true=lambda x: (x == "本物").sum())
    raise_ = per[(per.n_false >= 1) & (per.n_true == 0)]
    series_thresholds = raise_.reset_index()[["series"]].assign(threshold=8.0, reason="誤検知の判定")
else:  # 初めての朝は、まだ事件の一覧が無い。閾値は全系列5のまま
    series_thresholds = pd.DataFrame({"series": pd.Series(dtype=str), "threshold": pd.Series(dtype=float), "reason": pd.Series(dtype=str)})
save_table(series_thresholds, "series_thresholds")
print(series_thresholds.to_string(index=False))

# %% [markdown]
# ## ここまでで見えるもの
# 閾値を上げた系列があると、通知の数がどれだけ減るかを見ます。「本物」と判定された事件に一度でも出てきた系列は、閾値が上がりません。
#
# 毎朝のパイプラインでは、01の次にこの07を動かし、続く02がこの閾値を使って事件の一覧を作り直します。

# %%
if table_exists("scores_daily"):  # 初めての朝は、比べる点数がまだ無い
    scores = load_table("scores_daily")
    rc = load_table("release_checks")
    before = pd.concat([make_episodes(scores, 5), rc], ignore_index=True)
    after = pd.concat([make_episodes(scores, 5, series_thresholds.set_index("series").threshold.to_dict()), rc], ignore_index=True)
    print(f"異常の区間{len(before)}件 → {len(after)}件")
    print(pd.DataFrame({"前": before.groupby("domain").size(), "後": after.groupby("domain").size()}).fillna(0).astype(int).to_string())
