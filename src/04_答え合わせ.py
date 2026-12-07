# %% [markdown]
# # 答え合わせ（04）
# 仕組みが本当に事件を拾えているかを、先に手で見つけておいた答えと照らし合わせて確かめます。
# 答えは、データを集計して見つけた6件です（配布元は答えを公開していないので、これは筆者が見つけたものです）。
#
# | 事件 | 始まり | 発覚 |
# |---|---|---|
# | 焙煎機2号機の温度ずれ → 51ロットの回収 | 2026-07-08 | 07-21の故障 |
# | グラインダーの軸受（振動が上がる） | 2026-06-04 | 06-18の故障 |
# | 包装機1号機のシール温度が下がる | 2026-09-01 | 09-24の故障 |
# | 値上げへの苦情 | 2025-03-01 | 2025-05-31 |
# | アプリ5.4.0のAndroid決済不具合 | 2026-09-16 | 09-22の修正版 |
# | 店舗閉鎖による退職 | 2025-10-01 | 2025-12-31 |
#
# 「拾えた」とみなすのは、その事件に関係する系列が、始まりの7日前から発覚の30日後までのあいだに鳴ったときです。
#
# 「何日早いか」を出すのは、発覚の日が会社の記録に残っている4件（故障記録の日、修正版を出した日）だけです。
# 値上げへの苦情と店舗閉鎖による退職は、「この日に会社が気づいた」という記録がありません。上の表の発覚は筆者が置いた期間の終わりなので、拾えたかどうかだけを見ます。

# %%
scores = load_table("scores_daily")
release_checks = load_table("release_checks")

# 並びは（名前、始まり、発覚、関係する系列、発覚の日が会社の記録にあるか）
TRUTH = [
    ("焙煎機2号機の温度ずれ→回収", "2026-07-08", "2026-07-21", ["sensor_mean:RST-02:temperature", "sensor_max:RST-02:temperature", "peer:RST-02-RST-01:temperature", "lot_oos:RST-02"], True),
    ("グラインダーの軸受", "2026-06-04", "2026-06-18", ["sensor_mean:GRD-01:vibration", "sensor_max:GRD-01:vibration"], True),
    ("包装機1号機のシール温度", "2026-09-01", "2026-09-24", ["sensor_mean:PKG-01:temperature", "sensor_max:PKG-01:temperature", "peer:PKG-01-PKG-02:temperature"], True),
    ("値上げへの苦情", "2025-03-01", "2025-05-31", ["inq_cat:ご意見・ご要望", "inq_sub:ご要望"], False),
    ("アプリ5.4.0 Android決済不具合", "2026-09-16", "2026-09-22", ["checkout_conv:Android", "peer:checkout_conv", "release_check:Android", "app_error:Android", "inq_cat:注文・決済", "inq_sub:決済エラー"], True),
    ("店舗閉鎖による退職", "2025-10-01", "2025-12-31", ["resign:店舗閉鎖"], False),
]


def check(ep, truth=None):
    rows, matched = [], pd.Series(False, index=ep.index)
    for name, start, found, prefixes, recorded in (truth or TRUTH):
        s, f = pd.Timestamp(start), pd.Timestamp(found)
        m = ep.series.str.startswith(tuple(prefixes)) & (ep.end >= s - pd.Timedelta(days=7)) & (ep.start <= f + pd.Timedelta(days=30))
        matched |= m
        first = ep[m].start.min()
        rows.append(dict(事件=name, 発覚=f.date(), 最初に鳴った日=first.date() if pd.notna(first) else "見逃し",
                         何日早いか=(f - first).days if pd.notna(first) and recorded else None,
                         鳴った系列=" | ".join(ep[m].sort_values("start").series.unique()[:3])))
    out = pd.DataFrame(rows)
    out["何日早いか"] = out["何日早いか"].astype("Int64")  # 記録のない事件は空にする
    return out, matched

# %% [markdown]
# ## 閾値を変えてみる
# 閾値を下げると見逃しは減りますが、答えの外で鳴る区間が増えます。上げるとその逆です。
# 「答えの外」には、まだ誰も気づいていない本物の事件も混ざっているので、すべてが誤検知とは限りません。05で、部門をまたいで裏付けがあるかどうかを見て絞ります。
#
# `THRESHOLDS`を書き換えて、もう一度実行してみてください。

# %%
THRESHOLDS = [3, 4, 5, 6, 8]
summary = []
for th in THRESHOLDS:
    ep = pd.concat([make_episodes(scores, th), release_checks], ignore_index=True)
    r, matched = check(ep)
    weeks = (ep.start.max() - ep.start.min()).days / 7
    summary.append(dict(閾値=th, 拾えた答え=f"{(r.最初に鳴った日 != '見逃し').sum()}/{len(r)}",
                        異常の区間=len(ep), 答えの外=int((~matched).sum()), 週あたり=round(len(ep) / weeks, 1)))
summary = pd.DataFrame(summary)
print(summary.to_string(index=False))

# %% [markdown]
# ## 閾値5の成績表
# 「何日早いか」は、故障や修正版の日（発覚）より何日前に鳴ったかです。発覚の日が記録にない2件は空にしています。

# %%
ep5 = pd.concat([make_episodes(scores, 5), release_checks], ignore_index=True)
scorecard, _ = check(ep5)
print(scorecard.to_string(index=False))
save_table(scorecard.astype({"発覚": str, "最初に鳴った日": str}).rename(columns={
    "事件": "incident", "発覚": "found", "最初に鳴った日": "first_alarm", "何日早いか": "lead_days", "鳴った系列": "series"}), "scorecard")

# %% [markdown]
# ## 故障6件を、厳しい見方で数える
# 上の表は「発覚の30日後までに鳴れば拾えた」とする、ゆるい見方です。故障のあとで鳴っても拾えたことになります。
# 故障の記録には2025年からの故障が27件あります。そのうち、センサーのデータがある期間（2026年5月〜10月）に起きた6件について、もっと厳しく数えます。
#
# - 早く鳴った：故障の30日前から前日までに、その設備のセンサーの系列が鳴った
# - 当日：故障の当日に初めて鳴った。知らせにはなるが、予兆はつかめていない
# - 見逃し：どちらもない
#
# 最初に鳴った系列と、その異常が続いた日数も出します。
# 「初日から」は、その系列に点数が付き始めた最初の日から鳴っていたものです。データが始まる前から異常だったのかもしれないので、「何日早いか」は「少なくとも何日」と読みます。

# %%
SENSOR = ("sensor_mean:", "sensor_max:", "peer:")


first_scored = scores[scores.s.notna()].groupby("series").date.min()


def strict_check(ep, items):
    """items：（名前、発覚の日、設備ID または 関係する系列の先頭）"""
    rows = []
    for name, found, target in items:
        f = pd.Timestamp(found)
        if isinstance(target, str):  # 設備：その設備のセンサーの系列（相手との差を含む）
            m = ep.series.str.startswith(SENSOR) & ep.series.str.contains(target)
        else:
            m = ep.series.str.startswith(target)
        h = ep[m & (ep.start >= f - pd.Timedelta(days=30)) & (ep.start <= f)].sort_values(["start", "days"], ascending=[True, False])
        if h.empty:
            rows.append(dict(事件=name, 発覚=f.date(), 結果="見逃し", 最初に鳴った日=None, 何日早いか=None, 最初に鳴った系列=None, 続いた日数=None, 初日から=False))
            continue
        a = h.iloc[0]
        lead = (f - a.start).days
        rows.append(dict(事件=name, 発覚=f.date(), 結果="早く鳴った" if lead >= 1 else "当日", 最初に鳴った日=a.start.date(),
                         何日早いか=lead, 最初に鳴った系列=a.series, 続いた日数=int(a.days),
                         初日から=bool(a.start <= first_scored.get(a.series, a.start - pd.Timedelta(days=1)))))
    out = pd.DataFrame(rows)
    out["何日早いか"] = out["何日早いか"].astype("Int64")
    out["続いた日数"] = out["続いた日数"].astype("Int64")
    return out


def save_strict(df, name):
    save_table(df.fillna({"最初に鳴った日": "", "最初に鳴った系列": ""}).astype({"発覚": str, "最初に鳴った日": str}).rename(columns={
        "事件": "incident", "発覚": "found", "結果": "result", "最初に鳴った日": "first_alarm", "何日早いか": "lead_days",
        "最初に鳴った系列": "series", "続いた日数": "episode_days", "初日から": "from_first_day"}), name)


fh = pd.read_csv(DATA / "02_manufacturing_iot/failure_history.csv", parse_dates=["occurred_at"])
sensor_from = scores[scores.series.str.startswith("sensor_mean:")].date.min()
fails = fh[(fh.event_type == "故障") & (fh.occurred_at >= sensor_from)].sort_values("occurred_at")
FAILS = [(f"{r.equipment_id} {r.failure_mode}", r.occurred_at.normalize(), r.equipment_id) for r in fails.itertuples()]
failures = strict_check(ep5, FAILS)
print(f"故障の記録にある故障{(fh.event_type == '故障').sum()}件のうち、センサーに点数が付き始めた{sensor_from.date()}以降の{len(FAILS)}件")
print(failures.to_string(index=False))
print("\n" + "、".join(f"{k}{v}件" for k, v in failures.結果.value_counts().reindex(["早く鳴った", "当日", "見逃し"], fill_value=0).items()))
save_strict(failures, "scorecard_failures")

# %% [markdown]
# ## 閾値を選ぶ事件と、試す事件を分ける
# ここまでの成績は、6件を全部見たうえで閾値5を選んだものです。答えを見て決めた閾値がその答えに当たるのは当然なので、これだけでは「次の事件も拾える」とは言えません。
# そこで、事件を発覚の日で2つに分けます。
#
# - 選ぶ：2026-07-31までに発覚した事件だけを使い、全部拾える中でいちばん大きい閾値を選ぶ
# - 試す：選んだ閾値で、2026-08-01以降に発覚した故障（故障記録の日）とアプリの不具合（修正版の日）を、上の厳しい見方で数える
#
# 分けたのは閾値だけです。点数の付け方（28日の窓、揺れの下限、外れた値の除き方）は全期間のデータを見ながら決めたので、まったく知らないデータでの成績ではありません。
# 特に、号機どうしの差を7日の平均にしない直しは、試す側の包装機1号機を見逃したのを見てから入れたものです。試す側の包装機1号機の「早く鳴った」は、答えを見たあとの成績です。

# %%
SPLIT = pd.Timestamp("2026-08-01")
train = [x for x in TRUTH if pd.Timestamp(x[2]) < SPLIT]
chosen = None
for th in sorted(THRESHOLDS):
    r, _ = check(pd.concat([make_episodes(scores, th), release_checks], ignore_index=True), train)
    if (r.最初に鳴った日 != "見逃し").all():
        chosen = th
print(f"選ぶ：{SPLIT.date()}より前に発覚した{len(train)}件をすべて拾える、いちばん大きい閾値は{chosen}")

APP = ("checkout_conv:Android", "peer:checkout_conv", "release_check:Android", "app_error:Android", "inq_cat:注文・決済", "inq_sub:決済エラー")
TEST = [x for x in FAILS if x[1] >= SPLIT] + [("アプリ5.4.0 Android決済不具合", "2026-09-22", APP)]
ep_t = pd.concat([make_episodes(scores, chosen), release_checks], ignore_index=True)
tested = strict_check(ep_t, TEST)
print(f"\n試す：閾値{chosen}で、{SPLIT.date()}以降に発覚した{len(TEST)}件")
print(tested.to_string(index=False))
later = ep_t[ep_t.start >= SPLIT]
weeks = (later.start.max() - SPLIT).days / 7
print(f"\n同じ期間に鳴った異常の区間は{len(later)}件（週あたり{len(later) / weeks:.1f}件）。そのうちセンサーの系列は{later.series.str.startswith(SENSOR).sum()}件")
save_strict(tested, "scorecard_test")
