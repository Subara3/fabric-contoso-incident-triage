# %% [markdown]
# # 事件にまとめる（05）
# 02と03で出した異常の区間は、ひとつずつ見ると「温度が上がった」「苦情が増えた」というばらばらの知らせです。
# そこで、次の2つがそろう異常どうしをつないで、ひとつの出来事の原因と結果としてまとめます。まとめたものを「事件」と呼びます。
#
# 1. 時期が近い：区間が前後10日以内で重なる（値上げは告知が先に出るので45日、閉店は退職の申し出が先に出るので60日）。販促だけは向きを見て、販促の始まりから終わりの10日後までに始まった異常にだけつなぐ（販促より前に始まった異常の理由にはならないため）
# 2. IDかテーマでつながる：同じ設備・商品・店舗・端末。または、その設備で作った商品、アプリと「注文・決済」の問い合わせ、のように業務でつながるもの
#
# 会社が記録している出来事（価格改定・アプリのリリース・故障・開店と閉店・販促）も一緒につなぎます。
#
# 事件を3つに分けます。
# - 裏付けあり：異常が2種類以上の証拠で出ている。証拠の種類は部門で数える。製造だけは、センサーの種類（温度、振動、電流など）で数える。振動と電流が同じ設備で一緒に動いたのなら、1種類だけが動いたときより本物である見込みが高い。会社の記録は証拠に数えない
# - 説明のつく事件：販促・価格改定・開店と閉店・故障の記録に結びついた事件。理由が会社の予定表に書いてあるか、故障としてすでに分かっているもの
# - 要確認：裏付けがあり、説明のつかない事件。担当者が見るのはこれだけ
#
# アプリのリリースは扱いを変えます。リリースの直後に決済が落ちたのなら、リリースは「説明」ではなく「疑う理由」です。
# リリースから14日以内に始まった異常は、1つの部門だけでも要確認に入れます。
#
# 最後に、過去の毎朝を1日ずつ再生します。その日の朝までに分かっていたことだけで事件をまとめ直し、どの事件がいつ要確認に出て、いつ外れたかを記録します。
# 故障の記録は故障が起きた日に初めて分かるので、故障の前の朝には「説明」に使えません。

# %%
ep = pd.concat([load_table("episodes"), load_table("release_checks")], ignore_index=True).fillna({"keys": ""})
ep["src"] = "異常"

# ----記録された出来事----
ev = []
ph = pd.read_csv(DATA / "01_retail_ec/product_price_history.csv", parse_dates=["valid_from"])
ph = ph.assign(prev=ph.sort_values("valid_from").groupby("product_id").unit_price.shift(1))
ph = ph[ph.prev.notna()]
ph["up"] = ph.unit_price > ph.prev
for day, g in ph.groupby("valid_from"):
    ev.append(dict(domain="価格", series=f"price_change:{'値上げ' if g.up.mean() > .5 else '値下げ'}{len(g)}品",
                   keys=";".join("product=" + g.product_id), start=day, end=day))
ar = pd.read_csv(DATA / "08_app_logs/app_releases.csv", parse_dates=["release_date"])
for (ver, day), g in ar.groupby(["app_version", "release_date"]):
    ev.append(dict(domain="リリース", series=f"release:{ver} {g.release_note.iloc[-1]}", keys=";".join("platform=" + g.platform), start=day, end=day))
fh = pd.read_csv(DATA / "02_manufacturing_iot/failure_history.csv", parse_dates=["occurred_at"])
for r in fh[fh.event_type == "故障"].itertuples():
    ev.append(dict(domain="故障記録", series=f"failure:{r.equipment_id} {r.failure_mode}", keys="equipment=" + r.equipment_id,
                   start=r.occurred_at.normalize(), end=r.occurred_at.normalize()))
st = pd.read_csv(DATA / "01_retail_ec/stores.csv", parse_dates=["open_date", "close_date"])
for r in st.itertuples():
    for col, label in [("open_date", "開店"), ("close_date", "閉店")]:
        d = getattr(r, col)
        if pd.notna(d) and d >= pd.Timestamp("2024-01-01"):
            ev.append(dict(domain="店舗", series=f"store_{label}:{r.store_id} {r.store_name}", keys="store=" + r.store_id, start=d, end=d))
# 販促：値引きがあり、期間が31日以内のものだけを記録にする（値引きのないフェアや、終わりのないクーポンは出来事として扱わない）
# オンラインストアが対象の販促は、注文が増えて配送が混むので、配送のテーマにもつなぐ（下のTOPICS）
pm = pd.read_csv(DATA / "01_retail_ec/promotions.csv", parse_dates=["start_date", "end_date"])
pm = pm[pm.discount_type.isin(["割引率", "値引額"]) & pm.end_date.notna() & ((pm.end_date - pm.start_date).dt.days <= 31)]
for r in pm.itertuples():
    online = r.channel in ("オンラインストア", "全チャネル")
    text = f"{r.promotion_name} {r.note if isinstance(r.note, str) else ''}"
    k = (["store=W01"] if online else []) + ["store=" + x.store_id for x in st.itertuples() if x.store_name in text]
    ev.append(dict(domain="販促", series=f"{'promo_online' if online else 'promo_store'}:{r.promotion_name}", keys=";".join(k),
                   start=r.start_date, end=r.end_date))
allx = pd.concat([ep, pd.DataFrame(ev).assign(src="記録")], ignore_index=True)

# %% [markdown]
# ## つながりの規則
# 系列の名前から、テーマ（`topic=`）の札を付けます。設備と商品は、製造ロットの表で「その商品の3割以上をその設備で作っている」ときにつながるとします。

# %%
pl = pd.read_csv(DATA / "02_manufacturing_iot/production_lots.csv")
share = pl.groupby(["equipment_id", "product_id"]).size() / pl.groupby("product_id").size()
made_on = {(e, p) for (e, p), v in share.items() if v >= 0.3}

TOPICS = {
    "app": ("inq_cat:注文・決済", "inq_cat:アプリ・会員", "inq_sub:アプリ不具合", "inq_sub:決済エラー", "checkout_conv", "app_error", "release"),
    "delivery": ("late_rate", "inq_sub:配送遅延", "inq_cat:配送・お届け", "promo_online"),
    "price": ("inq_cat:ご意見・ご要望", "inq_sub:ご要望", "price_change"),
    "closure": ("resign:店舗閉鎖", "store_閉店"),
    "quality": ("inq_sub:味・香り", "inq_cat:商品品質", "inq:lot_mentioned", "inq_lot_equip", "lot_oos", "lot_defect_rate"),
}


def tags(r):
    t = {k for k in str(r["keys"]).split(";") if k}
    for topic, prefixes in TOPICS.items():
        if r["series"].startswith(prefixes):
            t.add("topic=" + topic)
    return t


def ids(t, kind):
    return {x.split("=", 1)[1] for x in t if x.startswith(kind + "=")}


def linked(a, b):
    if a & b:
        return True
    return (any((e, p) in made_on for e in ids(a, "equipment") for p in ids(b, "product"))
            or any((e, p) in made_on for e in ids(b, "equipment") for p in ids(a, "product")))


PAD = {"価格": 45, "店舗": 60}


def near(a, b):
    if (a.domain == "販促") != (b.domain == "販促"):  # 片方だけが販促のとき：販促が先、相手が後
        promo, other = (a, b) if a.domain == "販促" else (b, a)
        return promo.start <= other.start <= promo.end + pd.Timedelta(days=10)
    if (a.domain == "リリース") != (b.domain == "リリース"):  # 片方だけがリリースのとき：リリースが先、相手は14日以内
        rel, other = (a, b) if a.domain == "リリース" else (b, a)
        return rel.start <= other.start <= rel.start + pd.Timedelta(days=14)
    pa, pb = pd.Timedelta(days=PAD.get(a.domain, 10)), pd.Timedelta(days=PAD.get(b.domain, 10))
    return a.start - pa <= b.end and b.start - pb <= a.end


allx["tags"] = allx.apply(tags, axis=1)

# %% [markdown]
# ## つなぐ
# 「AとBがつながり、BとCがつながれば、A・B・Cはひとつの事件」とまとめます（Union-Findという、グループをまとめていく手順です）。
# つながりの組は先に全部出しておき、あとで「その日までに分かっていたもの」だけを使ってまとめ直せるようにします。

# %%
import hashlib

EXPLAINS = ("価格", "販促", "店舗", "故障記録")  # 異常の理由になる記録
PLANNED = ("価格", "販促", "店舗")  # 会社が前もって決めている予定。当日より前から分かっている
allx = allx.reset_index(drop=True)
n = len(allx)
rows = list(allx.itertuples())
order = sorted(range(n), key=lambda i: rows[i].start)
edges = []
for k, i in enumerate(order):
    for j in order[k + 1:]:
        if rows[j].start > rows[i].end + pd.Timedelta(days=130):
            break
        if near(rows[i], rows[j]) and linked(rows[i].tags, rows[j].tags):
            edges.append((i, j))
is_anom = [r.src == "異常" for r in rows]
# いつ分かるか：異常と、故障・リリースの記録は始まった日。予定は最初から
known = [pd.Timestamp("2000-01-01") if r.domain in PLANNED else r.start for r in rows]


def group_of(active):
    """activeな行だけを使ってつなぎ、行ごとのグループ番号を返す"""
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    for i, j in edges:
        if active[i] and active[j]:
            par[find(i)] = find(j)
    return [find(i) if active[i] else -1 for i in range(n)]


METRIC = {"temperature_c": "温度", "vibration_mm_s": "振動", "current_a": "電流", "pressure_kpa": "圧力", "speed_rpm": "回転数"}


def evidence(r):
    """証拠の種類。部門で数える。製造だけはセンサーの種類まで分ける"""
    if r.domain == "製造":
        m = r.series.split(":")[-1]
        return "製造:" + METRIC.get(m, m)
    return r.domain


def state_of(idx):
    """グループに入っている行の番号から、裏付け・説明・リリース直後かどうかを出す"""
    doms = {evidence(rows[i]) for i in idx if is_anom[i]}
    recs = {rows[i].domain for i in idx if not is_anom[i]}
    explained = bool(recs & set(EXPLAINS))
    after_release = "リリース" in recs
    by_dom = {}
    for e in sorted(doms):
        d, _, m = e.partition(":")
        by_dom.setdefault(d, []).append(m)
    label = "・".join(d + (f"（{'・'.join(m)}）" if m != [""] else "") for d, m in by_dom.items())
    return dict(n_domains=len(doms), domains=label, explained=explained, after_release=after_release,
                review=bool(doms) and (len(doms) >= 2 or after_release) and not explained)


def members_of(grp):
    out = {}
    for i, g in enumerate(grp):
        if g >= 0:
            out.setdefault(g, []).append(i)
    return out


# %% [markdown]
# ## 毎朝を再生する
# 何かが新しく分かった日ごとに、その日までに分かっていた行だけで事件をまとめ直します。
# 異常の行ごとに、初めて要確認の事件に入った日と、そこから外れた日を覚えておきます。

# %%
first_review, review_end = [pd.NaT] * n, [pd.NaT] * n
for d in sorted(set(known)):
    grp = group_of([k <= d for k in known])
    for idx in members_of(grp).values():
        rv = state_of(idx)["review"]
        for i in idx:
            if not is_anom[i]:
                continue
            if rv and pd.isna(first_review[i]):
                first_review[i] = d
            if rv:
                review_end[i] = pd.NaT  # また要確認に戻った
            elif pd.notna(first_review[i]) and pd.isna(review_end[i]):
                review_end[i] = d

# %% [markdown]
# ## 事件の一覧
# すべての行を使ってまとめたものが、今日の事件の一覧です。

# %%
out, members = [], []
for idx in members_of(group_of([True] * n)).values():
    g = allx.loc[idx]
    an = g[g.src == "異常"]
    if an.empty:
        continue  # 記録だけで、異常を伴わないものは出さない
    # 事件の番号は、始まりの日と最初の異常の系列名から作る（作り直しても同じ事件には同じ番号が付き、判定が引き継がれる）
    head = an.sort_values(["start", "series"]).series.iloc[0]
    iid = f"INC-{g.start.min():%Y%m%d}-{hashlib.md5(head.encode()).hexdigest()[:6]}"
    s = state_of(idx)
    fr = pd.Series([first_review[i] for i in idx if is_anom[i]]).min()
    re_ = pd.Series([review_end[i] for i in idx if is_anom[i]]).max()
    out.append(dict(incident_id=iid, start=g.start.min(), end=g.end.max(), n_anomalies=len(an),
                    n_domains=s["n_domains"], domains=s["domains"],  # n_domainsは証拠の種類の数
                    records=" | ".join(g[g.src == "記録"].series.head(3)),
                    anomalies=" | ".join(an.sort_values("peak", ascending=False).series.drop_duplicates().head(5)),
                    peak=an.peak.max(),
                    # 業務アプリは「corroborated かつ explained でない」ものを要確認として出す
                    corroborated=s["n_domains"] >= 2 or s["after_release"], explained=s["explained"],
                    after_release=s["after_release"], review=s["review"],
                    first_review=fr, review_end=pd.NaT if s["review"] else re_))
    members.append(g[["domain", "series", "keys", "start", "end", "peak", "src"]].assign(incident_id=iid))
incidents = pd.DataFrame(out)
incidents = incidents.sort_values(["corroborated", "n_domains", "peak"], ascending=False).reset_index(drop=True)
save_table(incidents, "incidents")
save_table(pd.concat(members, ignore_index=True), "incident_members")

# %% [markdown]
# ## ここまでで見えるもの
# 一度でも要確認に出た事件を、出た日の順に並べます。「外れた日」が入っているものは、あとで会社の記録に結びついた事件です。
# 焙煎機2号機の件は、故障の記録が付く前の朝に、製造と品質の2部門で要確認に出ています。グラインダーとチラーは、同じ設備の2種類のセンサーで出ています。

# %%
multi = incidents.n_domains >= 2
print(f"事件{len(incidents)}件（証拠が2種類以上{multi.sum()}件、そのうち説明のつくもの{(multi & incidents.explained).sum()}件、今日の要確認{incidents.review.sum()}件）")
ever = incidents[incidents.first_review.notna()].sort_values("first_review")
print(f"一度でも要確認に出た事件{len(ever)}件")
print(ever[["incident_id", "first_review", "review_end", "domains", "records", "anomalies"]].to_string(index=False))
