# %% [markdown]
# # 異常を見つける（02）
# 01で作った300あまりの系列すべてに、同じやり方で点数をつけます。系列ごとに閾値を手で決めると、300個の閾値を決めることになり、新しい部門のデータが来るたびにやり直しになるためです。
#
# 点数は2種類です。
# - spike（跳ね）：その日の値が、直前28日の中央値からどれだけ離れたか。離れ具合は、直前28日の「ふだんの揺れ」（MAD）の何倍か、で測ります
# - drift（ずれ）：直近7日の平均が、その前の28日の中央値からどれだけ離れたか。1日ずつは小さくても、同じ向きに続けてずれる変化を拾います
#
# 「ふだんの揺れ」は、1日ごとに「その日までの28日の中央値」との差を出し、その差の28日ぶんの中央値に1.4826を掛けたものです（28日ぶんを1つの中央値と比べる教科書どおりのMADとは少し違います）。
# 揺れには下限があり、中央値の0.3%（センサー以外は2%）と、過去90日の標準偏差の半分の、大きいほうです。標準偏差は外れた値1つで大きくなるので、01で999.9を除いておく必要があります。
# センサーと、センサーから作る号機どうしの差（包装機1号機と2号機の温度の差など）は、稼働日の値のまま点数を付けます。それ以外の系列は、先に7日の平均（件数は7日の合計）にしてから点数を付けます。
#
# どちらも、比べる相手（中央値とふだんの揺れ）はその日より前の値だけで作ります。当日の判定に翌日以降の値を使うと、後から見たときには当たっていても、実際の運用では同じ日に鳴りません。

# %%
import re
EQUIP_PEER = re.compile(r"peer:[A-Z]{3}-\d{2}-[A-Z]{3}-\d{2}:")  # 設備どうしの差（アプリのAndroid対iOSは入らない）
series_daily = load_table("series_daily").fillna({"keys": ""})
COUNT_PREFIX = ("inq", "resign", "cancel", "app_error")


def score(g, name):
    g = g.set_index("date").value
    # センサーと、センサーから作る号機どうしの差は、工場の稼働日だけで7日の平均にもしない。窓は観測した日の数で取る
    # （号機どうしの差を7日の平均にすると、1台だけの小さなずれが薄まって、包装機1号機のシール温度の低下を見逃していた）
    is_sensor = name.startswith("sensor") or EQUIP_PEER.match(name) is not None
    if not is_sensor:
        g = g.asfreq("D")
    is_count = name.startswith(COUNT_PREFIX)
    if is_count:  # 件数は0の日が多いので、7日間の合計にしてから測る
        g = g.fillna(0).rolling(7, min_periods=7).sum()
    elif not is_sensor:  # 曜日の波と日々のばらつきをならす
        g = g.rolling(7, min_periods=4).mean()
    v = g
    mp = 7 if name.startswith("peer") else 21  # 相手との差は落ち着いているので、7日分の過去で比べる相手を作る
    base = v.shift(1).rolling(28, min_periods=mp).median()
    mad = (v.shift(1) - base).abs().rolling(28, min_periods=mp).median() * 1.4826
    # 揺れがほとんど0の系列が、わずかな変化で跳ねないように下限を置く（これも過去の値だけで決める）
    rel = 0.003 if name.startswith(("sensor", "peer")) else 0.02
    past_sd = v.shift(1).rolling(90, min_periods=mp).std() * 0.5
    floor = np.maximum(np.maximum(base.abs() * rel, past_sd.fillna(0)), 1.0 if is_count else 1e-6)
    mad = np.maximum(mad.fillna(0), floor)
    spike = (v - base) / mad
    m7 = v.rolling(7, min_periods=5).mean()
    base_d = v.shift(8).rolling(28, min_periods=mp).median()
    mad_d = (v.shift(8) - base_d).abs().rolling(28, min_periods=mp).median() * 1.4826
    mad_d = np.maximum(mad_d.fillna(0), floor)
    drift = (m7 - base_d) / (mad_d / np.sqrt(7)) / 3  # 7日平均は揺れが小さくなる分、点数が出やすいので割り引く
    if is_count:  # 7日合計にしているので、driftはspikeと同じものを見ることになる
        drift = drift * 0
    return pd.DataFrame({"spike": spike, "drift": drift})


parts = []
for (dom, name, keys), g in series_daily.groupby(["domain", "series", "keys"]):
    sc = score(g, name).dropna(how="all")
    sc["s"] = sc[["spike", "drift"]].abs().max(axis=1)
    sc["kind"] = np.where(sc.spike.abs() >= sc.drift.abs(), "spike", "drift")
    sc["dir"] = np.sign(np.where(sc.kind == "spike", sc.spike, sc.drift))
    parts.append(sc.reset_index().assign(domain=dom, series=name, keys=keys))
scores = pd.concat(parts, ignore_index=True)[["domain", "series", "keys", "date", "spike", "drift", "s", "kind", "dir"]]
save_table(scores, "scores_daily")

# %% [markdown]
# ## 点数が5以上の日を「異常の区間」にする
# 点数は毎日つきます。閾値（ここでは5）を超えた日を拾い、3日以内の隙間はつないで1つの区間にします。
#
# 点数が付き始めてから28日のあいだだけは、閾値を8にします。比べる相手を作る過去の値がまだ少ない時期で、弱い変化でも点数が出やすいためです。
# 閾値5のままだと、点数が付いた最初の日に始まる区間が、ふだんの50倍ほどの割合で出ました。
# 閾値をいくつにするかは、04で答え合わせをしながら確かめます。点数は保存してあるので、閾値を変えても点数の計算をやり直す必要はありません。

# %%
TH = 5
# 07で「誤検知」の判定から系列ごとの閾値を作っていれば、それを使う（初回は無いので全系列5）。閾値が変わるのは、判定した日より後の日だけ
per_series = load_table("series_thresholds") if table_exists("series_thresholds") else None
episodes = make_episodes(scores, TH, per_series)
save_table(episodes, "episodes")
sc_ = scores[scores.s.notna()].sort_values(["series", "date"])
quiet = int(((sc_.s >= TH) & (sc_.s < WARMUP_TH) & (sc_.groupby("series").cumcount() < WARMUP_DAYS)).sum())
print(f"閾値{TH}（判定で変えた系列{0 if per_series is None else len(per_series)}件）：異常の区間{len(episodes)}件")
print(f"点数が付き始めて{WARMUP_DAYS}日のあいだで、点数が{TH}以上{WARMUP_TH}未満だったために鳴らさなかった日：{quiet}日")
print(episodes.groupby("domain").size().rename("区間の数").to_string())

# %% [markdown]
# ## ここまでで見えるもの
# 焙煎機2号機（RST-02）の温度を見てみます。7月の上旬からdriftの点数が上がり始めます。温度そのものは正常範囲の内側なので、「〇度を超えたら鳴らす」型の閾値アラームでは鳴りません。

# %%
print(episodes[episodes.series.str.contains("RST-02") & (episodes.start >= "2026-06-01")].to_string(index=False))
