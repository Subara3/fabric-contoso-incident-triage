# %% [markdown]
# # 判定を検知に返す（07）
# 業務アプリで、担当者が事件ごとに「本物」「誤検知」「保留」を付けます。判定はSQL databaseの`judgments`テーブルに入り、OneLakeにも自動で写されます。
# このノートブックは、その判定を読んで系列ごとの閾値を作ります。
#
# 決まりは2つです。
# - 「誤検知」と判定された事件に含まれていて、「本物」と判定された事件には一度も出てこない系列は、閾値を5から8に上げる
# - 閾値が変わるのは、判定した日より後の日だけ。判定する前の警報と事件は書き換えない
#
# 04の表で見たとおり、閾値8は強い変化だけが鳴る高さです。誤検知を出した系列でも、大きく動いたときには知らせが届きます。
#
# 判定のテーブルは、レイクハウスに`judgments`という名前のショートカットを作って読みます（作り方は記事を見てください）。

# %%
judgments = load_judgments()
print(judgments.verdict.value_counts().to_string())

# %%
if table_exists("incident_members"):
    members = load_table("incident_members")
    series_thresholds = thresholds_from(judgments, members)
    lost = sorted(set(judgments.incident_id) - set(members.incident_id))
    if lost:  # 事件がほかの事件とつながると番号が変わり、前の番号に付けた判定は使われなくなる
        print(f"今の事件の一覧に無い番号の判定が{len(lost)}件あります（使われません）：{'、'.join(lost[:5])}")
else:  # 初めての朝は、まだ事件の一覧が無い。閾値は全系列5のまま
    series_thresholds = NO_THRESHOLDS.copy()
save_table(series_thresholds, "series_thresholds")
print(series_thresholds.to_string(index=False))

# %% [markdown]
# ## ここまでで見えるもの
# 閾値を上げた系列と、効き始める日を見ます。「本物」と判定された事件に一度でも出てきた系列は、閾値が上がりません。
#
# 毎朝のパイプラインでは、01の次にこの07を動かし、続く02がこの閾値を使います。配布データは2026年10月で終わっているので、いま判定を付けても、過去の警報は変わりません。
# 判定をその当時に付けていたら警報がどう変わったかは、08で確かめます。

# %%
if table_exists("scores_daily"):  # 初めての朝は、比べる点数がまだ無い
    scores = load_table("scores_daily")
    before, after = make_episodes(scores, 5), make_episodes(scores, 5, series_thresholds)
    print(f"異常の区間{len(before)}件 → {len(after)}件（データの最後の日は{scores.date.max().date()}）")
