# %% [markdown]
# # 日次の系列を作る（01）
# 8つの部門のデータは、形がばらばらです（センサーは1分ごと、受注は1件ずつ、問い合わせは文章、アプリはJSONのログ）。
# このままでは同じやり方で異常を探せないので、すべてを「1日に1つの数」の形にそろえます。
#
# できあがる表`series_daily`の列：
# - `domain`：部門（製造・品質・問い合わせ・受注・配送・アプリ・人事・エネルギー）
# - `series`：指標の名前（例`sensor_mean:RST-02:temperature_c`＝ 焙煎機2号機の温度の日平均）
# - `keys`：あとで部門をまたいでつなぐときに使うID（設備・商品・店舗・端末）
# - `date`、`value`：日付と値

# %%
import glob
import json

rows = []


def add(df, domain, series_col, keys_col, date_col, value_col):
    d = df[[series_col, keys_col, date_col, value_col]].copy()
    d.columns = ["series", "keys", "date", "value"]
    d["domain"] = domain
    d["date"] = pd.to_datetime(d["date"]).dt.normalize()
    rows.append(d)

# %% [markdown]
# ## 製造：センサー
# 設備ごとの温度・振動・電流などを、稼働中（`status == "RUN"`）の値だけで日平均と日最大にします。止まっている時間の値を混ぜると、平常の形がぼやけるためです。
#
# 1分ごとの値には、計測の失敗でできた値が混ざっています。配布元のREADMEにも「実際のIoTデータと同様に、欠損・異常値・重複などの品質の問題を含みます」とあります。中を見ると、温度の999.9と電流の-1.0が10個ずつあり、前後は正常なのに1分だけ振動が10倍以上になる値もありました。
# これをそのまま日最大にすると、設備は何も変わっていないのに警報が鳴ります。最初に作った版では、包装機1号機が故障の13日前に鳴ったように見えましたが、鳴らしていたのは9月11日の999.9の1分値でした。そこで、次の3つをしてから集計します。
#
# - 温度の999.9と電流の-1.0は、計測できなかった印として除く
# - 日平均は、その日の値の下1%と上1%を、1%点と99%点の値に置き換えてから平均する
# - 日最大は、いちばん大きい値ではなく99%点（99パーセンタイル）にする。系列の名前は`sensor_max`のままにしている
#
# こうすると、稼働時間の1%（1日におよそ5〜10分）までの外れた値では、日平均も日最大もほとんど動きません。
# 引き換えに、それより短い異常は、この日次の系列では見えなくなります。短い異常は、1分ごとの値に設備の警報条件（`sensor_definitions.csv`）をあてて見るほうが向いています。

# %%
s = pd.concat(pd.read_csv(f, parse_dates=["timestamp"]) for f in sorted(glob.glob(str(DATA / "02_manufacturing_iot/sensor_readings/*.csv"))))
s = s[s.status == "RUN"]
s["date"] = s.timestamp.dt.normalize()
metrics = ["temperature_c", "vibration_mm_s", "current_a", "pressure_kpa", "speed_rpm"]
long = s.melt(id_vars=["equipment_id", "date"], value_vars=metrics, var_name="metric").dropna()
ERROR_VALUES = {"temperature_c": 999.9, "current_a": -1.0}  # 計測できなかった印
n_all = len(long)
long = long[long.value != long.metric.map(ERROR_VALUES)]
print(f"計測できなかった印の値を{n_all - len(long)}個除きました")
key = ["equipment_id", "metric", "date"]
q = long.groupby(key).value.quantile([0.01, 0.99]).unstack().set_axis(["p01", "p99"], axis=1)
long = long.join(q, on=key)
long["trimmed"] = long.value.clip(long.p01, long.p99)  # 下1%と上1%を切りそろえる
g = long.groupby(key).agg(mean=("trimmed", "mean"), max=("p99", "first")).reset_index()
for stat in ["mean", "max"]:
    t = g.assign(series=lambda x: f"sensor_{stat}:" + x.equipment_id + ":" + x.metric,
                 keys=lambda x: "equipment=" + x.equipment_id)
    add(t, "製造", "series", "keys", "date", stat)

# %% [markdown]
# ## 品質：製造ロット
# 設備ごとに、不良率（1000袋あたり）と、焙煎色が規格の外にあるロットの数を数えます。

# %%
pl = pd.read_csv(DATA / "02_manufacturing_iot/production_lots.csv", parse_dates=["production_date"])
pl["oos"] = ((pl.roast_color_agtron < pl.roast_spec_min) | (pl.roast_color_agtron > pl.roast_spec_max)).astype(int)
q = pl.groupby(["equipment_id", "production_date"]).agg(defect=("defect_qty", "sum"), qty=("produced_qty", "sum"), oos=("oos", "sum")).reset_index()
q["defect_rate"] = q.defect / q.qty * 1000
for col in ["defect_rate", "oos"]:
    t = q.assign(series=lambda x: f"lot_{col}:" + x.equipment_id, keys=lambda x: "equipment=" + x.equipment_id)
    add(t, "品質", "series", "keys", "production_date", col)

# %% [markdown]
# ## 問い合わせ
# 分類・小分類・商品ごとの1日の件数にします。件数が0の日も「0件」として埋めます（埋めないと、静かな日が抜けて平常がわからなくなります）。
#
# 問い合わせの本文には、お客さまが書いたロット番号が混ざっています。`L260712-R2-03`のような番号が、全角のハイフンや空白入りで書かれていることもあるので、正規表現で表記をそろえてから、どの設備で作ったロットかを引きます。

# %%
iq = pd.read_json(DATA / "06_customer_support/inquiries.jsonl", lines=True)
iq["date"] = pd.to_datetime(iq.received_at).dt.normalize()
cal = pd.date_range(iq.date.min(), iq.date.max(), freq="D")


def count_series(df, col, prefix, keyname, domain, min_total=30):
    c = df.groupby([col, "date"]).size().rename("value").reset_index()
    keep = c.groupby(col).value.sum()
    keep = keep[keep >= min_total].index
    c = c[c[col].isin(keep)]
    full = pd.MultiIndex.from_product([keep, cal], names=[col, "date"])
    c = c.set_index([col, "date"]).reindex(full, fill_value=0).reset_index()
    c["series"] = prefix + ":" + c[col].astype(str)
    c["keys"] = (keyname + "=" + c[col].astype(str)) if keyname else ""
    add(c, domain, "series", "keys", "date", "value")


count_series(iq, "category", "inq_cat", "", "問い合わせ")
count_series(iq, "subcategory", "inq_sub", "", "問い合わせ")
count_series(iq.dropna(subset=["product_id"]), "product_id", "inq_product", "product", "問い合わせ")
iq["has_lot"] = iq.lot_no.notna().map({True: "lot_mentioned", False: "no_lot"})
count_series(iq[iq.has_lot == "lot_mentioned"], "has_lot", "inq", "", "問い合わせ", 1)

LOT_RE = r"L\s*(\d{6})\s*[-ー－]?\s*(R1|R2|D|O|P)\s*[-ー－]?\s*(\d{2})"
ext = iq.body.fillna("").str.extract(LOT_RE)
iq["lot_norm"] = iq.lot_no.where(iq.lot_no.notna(), "L" + ext[0] + "-" + ext[1] + "-" + ext[2])
iq["lot_equipment"] = iq.lot_norm.map(pl.set_index("lot_id").equipment_id)
print("ロットを特定できた問い合わせ", iq.lot_equipment.notna().sum(), "件（ロット番号の列に書かれていた分", iq.lot_no.notna().sum(), "件）")
count_series(iq.dropna(subset=["lot_equipment"]), "lot_equipment", "inq_lot_equip", "equipment", "問い合わせ", 5)

# %% [markdown]
# ## 受注・配送
# 店舗ごとの売上、チャネルごとのキャンセル数、配送の遅れた割合（全体と都道府県ごと）にします。

# %%
o = pd.concat(pd.read_csv(f) for f in glob.glob(str(DATA / "01_retail_ec/orders/*.csv")))
o["date"] = pd.to_datetime(o.order_datetime).dt.normalize()
o["store_id"] = o.store_id.fillna("NA")
sales = o.groupby(["store_id", "date"]).total_incl_tax.sum().reset_index()
sales = sales.assign(series=lambda x: "sales:" + x.store_id, keys=lambda x: "store=" + x.store_id)
add(sales, "受注", "series", "keys", "date", "total_incl_tax")
canc = o[o.order_status == "キャンセル"].groupby(["channel", "date"]).size().rename("value").reset_index()
canc = canc.assign(series=lambda x: "cancel:" + x.channel, keys="")
add(canc, "受注", "series", "keys", "date", "value")
sh = o.dropna(subset=["delivered_date"]).copy()
sh["ddate"] = pd.to_datetime(sh.delivered_date)
sh["late"] = (sh.ddate > pd.to_datetime(sh.promised_delivery_date)).astype(float)
late = sh.groupby("ddate").late.mean().rename("value").reset_index().assign(series="late_rate:all", keys="")
add(late, "配送", "series", "keys", "ddate", "value")
latep = sh.groupby(["shipping_prefecture", "ddate"]).late.mean().rename("value").reset_index()
latep = latep.assign(series=lambda x: "late_rate:" + x.shipping_prefecture, keys=lambda x: "pref=" + x.shipping_prefecture)
add(latep, "配送", "series", "keys", "ddate", "value")

# %% [markdown]
# ## アプリ
# 操作ログ（JSON）は、途中で形式が変わっています（古い版は`eventId`・`name`・`ts`、新しい版は`event_name`・`device`）。両方を読んで、端末ごとのエラー数と決済完了率（購入 ÷ 決済開始）にします。

# %%
ev = []
for f in sorted(glob.glob(str(DATA / "08_app_logs/events/*"))):
    with open(f, encoding="utf-8") as fh:
        for line in fh:
            e = json.loads(line)
            if "eventId" in e:
                ev.append(("4.9.3", "legacy", e.get("name"), pd.to_datetime(e.get("ts"), unit="ms", utc=True)))
            else:
                dv = e.get("device") or {}
                ev.append((dv.get("app_version"), dv.get("platform"), e.get("event_name"), pd.to_datetime(e.get("event_timestamp"), utc=True, errors="coerce")))
ev = pd.DataFrame(ev, columns=["ver", "plat", "name", "ts"]).dropna(subset=["ts"])
ev["date"] = ev.ts.dt.tz_convert("Asia/Tokyo").dt.tz_localize(None).dt.normalize()
er = ev[ev.name == "error"].groupby(["plat", "date"]).size().rename("value").reset_index()
er = er.assign(series=lambda x: "app_error:" + x.plat, keys=lambda x: "platform=" + x.plat)
add(er, "アプリ", "series", "keys", "date", "value")
fun = ev[ev.name.isin(["begin_checkout", "purchase"])].groupby(["plat", "date", "name"]).size().unstack(fill_value=0).reset_index()
fun["value"] = fun.purchase / fun.begin_checkout.where(fun.begin_checkout > 0)
fun = fun.dropna(subset=["value"]).assign(series=lambda x: "checkout_conv:" + x.plat, keys=lambda x: "platform=" + x.plat)
add(fun, "アプリ", "series", "keys", "date", "value")

# %% [markdown]
# ## 同じ種類どうしの差
# 焙煎機は1号機と2号機、包装機も1号機と2号機、アプリはAndroidとiOSがあります。同じ種類どうしの差を系列にしておくと、季節や曜日の波が打ち消し合い、片方だけに起きた変化が見えやすくなります。アプリのように過去のログが短いときにも使えます。

# %%
gm = g.pivot_table(index=["metric", "date"], columns="equipment_id", values="mean")
for a_, b_ in [("RST-02", "RST-01"), ("PKG-01", "PKG-02")]:
    d = (gm[a_] - gm[b_]).dropna().rename("value").reset_index()
    d = d.assign(series=lambda x: f"peer:{a_}-{b_}:" + x.metric, keys=f"equipment={a_};equipment={b_}")
    add(d, "製造", "series", "keys", "date", "value")
fp = fun.pivot_table(index="date", columns="plat", values="value")
if {"Android", "iOS"} <= set(fp.columns):
    d = (fp["Android"] - fp["iOS"]).dropna().rename("value").reset_index()
    d = d.assign(series="peer:checkout_conv:Android-iOS", keys="platform=Android;platform=iOS")
    add(d, "アプリ", "series", "keys", "date", "value")

# %% [markdown]
# ## 人事・エネルギー
# 退職の申し出（理由ごとの件数）、拠点ごとの残業時間の平均、拠点ごとの1日の電力量にします。

# %%
rs = pd.read_csv(DATA / "04_hr_attendance/resignations.csv")
rs["date"] = pd.to_datetime(rs.notice_date).dt.normalize()
cal = pd.date_range(rs.date.min(), rs.date.max(), freq="D")
count_series(rs, "reason_category", "resign", "", "人事", 5)
at = pd.read_csv(DATA / "04_hr_attendance/attendance.csv", usecols=["site_id", "work_date", "overtime_minutes"])
ot = at.groupby(["site_id", "work_date"]).overtime_minutes.mean().rename("value").reset_index()
ot = ot.assign(series=lambda x: "overtime:" + x.site_id, keys=lambda x: "store=" + x.site_id)
add(ot, "人事", "series", "keys", "work_date", "value")
en = pd.concat(pd.read_csv(f) for f in glob.glob(str(DATA / "05_facility_energy/energy_usage_30min/*.csv")))
en["date"] = pd.to_datetime(en.timestamp).dt.normalize()
ed = en.groupby(["site_id", "date"]).electricity_kwh.sum().rename("value").reset_index()
ed = ed.assign(series=lambda x: "kwh:" + x.site_id, keys=lambda x: "store=" + x.site_id)
add(ed, "エネルギー", "series", "keys", "date", "value")

# %% [markdown]
# ## 保存して確かめる

# %%
series_daily = pd.concat(rows, ignore_index=True)[["domain", "series", "keys", "date", "value"]]
save_table(series_daily, "series_daily")
print(series_daily.groupby("domain").series.nunique().rename("系列の数").to_string())
print("系列の数の合計", series_daily.series.nunique())
