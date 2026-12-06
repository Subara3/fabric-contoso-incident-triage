# %% [markdown]
# # 事件にまとめる（05）
# 02と03で出した異常の区間は、ひとつずつ見ると「温度が上がった」「苦情が増えた」というばらばらの知らせです。
# そこで、次の2つがそろう異常どうしをつないで、ひとつの出来事の原因と結果としてまとめます。まとめたものを「事件」と呼びます。
#
# 1. 時期が近い：区間が前後10日以内で重なる（値上げは告知が先に出るので45日、閉店は退職の申し出が先に出るので60日）。販促だけは向きを見て、販促の始まりから終わりの10日後までに始まった異常にだけつなぐ（販促より前に始まった異常の理由にはならないため）
# 2. IDかテーマでつながる：同じ設備・商品・店舗・端末。または、その設備で作った商品、アプリと「注文・決済」の問い合わせ、のように業務でつながるもの
#
# 会社が記録している出来事（価格改定・アプリのリリース・故障・開店と閉店・販促）も一緒につなぎます。記録に結びつけば、異常の理由の手がかりになります。
# 記録に結びついた事件を「説明のつく事件」とします。ブラックフライデーのあとの配送の遅れのように、理由が会社の予定表に書いてあるものです。
# つながった部門が2つ以上ある事件を「裏付けあり」とします。1つの部門のデータだけで鳴ったものより、本物である見込みが高いからです。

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
    pa, pb = pd.Timedelta(days=PAD.get(a.domain, 10)), pd.Timedelta(days=PAD.get(b.domain, 10))
    return a.start - pa <= b.end and b.start - pb <= a.end


allx["tags"] = allx.apply(tags, axis=1)

# %% [markdown]
# ## つなぐ
# 「AとBがつながり、BとCがつながれば、A・B・Cはひとつの事件」とまとめます（Union-Findという、グループをまとめていく手順です）。

# %%
import hashlib

n = len(allx)
par = list(range(n))


def find(i):
    while par[i] != i:
        par[i] = par[par[i]]
        i = par[i]
    return i


rows = list(allx.itertuples())
order = sorted(range(n), key=lambda i: rows[i].start)
for k, i in enumerate(order):
    for j in order[k + 1:]:
        if rows[j].start > rows[i].end + pd.Timedelta(days=130):
            break
        if near(rows[i], rows[j]) and linked(rows[i].tags, rows[j].tags):
            par[find(i)] = find(j)
allx["group"] = [find(i) for i in range(n)]

out, members = [], []
for _, g in allx.groupby("group"):
    an = g[g.src == "異常"]
    if an.empty:
        continue  # 記録だけで、異常を伴わないものは出さない
    # 事件の番号は、始まりの日と最初の異常の系列名から作る（作り直しても同じ事件には同じ番号が付き、判定が引き継がれる）
    head = an.sort_values(["start", "series"]).series.iloc[0]
    iid = f"INC-{g.start.min():%Y%m%d}-{hashlib.md5(head.encode()).hexdigest()[:6]}"
    out.append(dict(incident_id=iid, start=g.start.min(), end=g.end.max(), n_anomalies=len(an),
                    n_domains=g.domain.nunique(), domains="・".join(sorted(set(g.domain))),
                    records=" | ".join(g[g.src == "記録"].series.head(3)),
                    anomalies=" | ".join(an.sort_values("peak", ascending=False).series.drop_duplicates().head(5)),
                    peak=an.peak.max()))
    members.append(g[["domain", "series", "keys", "start", "end", "peak", "src"]].assign(incident_id=iid))
incidents = pd.DataFrame(out)
incidents["corroborated"] = incidents.n_domains >= 2
incidents["explained"] = incidents.records != ""  # 会社の記録に結びついた（説明のつく）事件
incidents = incidents.sort_values(["corroborated", "n_domains", "peak"], ascending=False).reset_index(drop=True)
save_table(incidents, "incidents")
save_table(pd.concat(members, ignore_index=True), "incident_members")

# %% [markdown]
# ## ここまでで見えるもの
# 裏付けのある事件が上に並びます。焙煎機2号機の件では、センサー（製造）・規格外ロット（品質）・ロット番号つきの苦情（問い合わせ）・故障記録が、ひとつの事件にまとまります。

# %%
print(f"事件{len(incidents)}件（2部門以上で裏付けあり{incidents.corroborated.sum()}件、そのうち会社の記録で説明のつくもの{(incidents.corroborated & incidents.explained).sum()}件）")
print(incidents[incidents.corroborated][["start", "end", "domains", "records", "anomalies"]].to_string(index=False))
