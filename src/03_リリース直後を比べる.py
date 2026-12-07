# %% [markdown]
# # リリース直後を比べる（03）
# アプリのログは2か月ぶんしかありません。02の物差しは「直前28日」を使うので、ログが始まってすぐの出来事には物差しが間に合いません。
#
# そこで、アプリを新しくした日から14日のあいだ、同じ日の新しい版のログ（イベント数）と、ひとつ前の版のログを比べます。同じ日どうしなので、曜日や季節の違いを気にせずにすみ、過去の物差しがなくても初日から判定できます。
#
# - 決済完了率：新しい版の 購入 ÷ 決済開始 が、前の版より低いか（片側フィッシャーの正確検定）
# - エラー：利用量（その版のイベント数）の割に、新しい版のエラーが多いか（二項検定）
#
# p値が0.01を下回った日を、異常として記録します。点数は`-log10(p)`（p=0.0001なら4）です。

# %%
import glob
import json
from scipy.stats import fisher_exact, binomtest

rel = pd.read_csv(DATA / "08_app_logs/app_releases.csv", parse_dates=["release_date"])
ev = []
for f in sorted(glob.glob(str(DATA / "08_app_logs/events/*"))):
    with open(f, encoding="utf-8") as fh:
        for line in fh:
            e = json.loads(line)
            if "eventId" in e:  # 古い形式のログは版の情報がないので使わない
                continue
            d = e.get("device") or {}
            ev.append((d.get("platform"), d.get("app_version"), e["event_name"], e["event_timestamp"]))
ev = pd.DataFrame(ev, columns=["plat", "ver", "name", "ts"])
ev["date"] = pd.to_datetime(ev.ts, utc=True).dt.tz_convert("Asia/Tokyo").dt.tz_localize(None).dt.normalize()
cnt = ev.groupby(["plat", "ver", "date", "name"]).size().unstack(fill_value=0)

out = []
for plat, g in rel.sort_values("release_date").groupby("platform"):
    vers = g.app_version.tolist()
    for i in range(1, len(vers)):
        new, old, day0 = vers[i], vers[i - 1], g.release_date.iloc[i]
        for day in pd.date_range(day0, day0 + pd.Timedelta(days=13)):
            try:
                n, o = cnt.loc[(plat, new, day)], cnt.loc[(plat, old, day)]
            except KeyError:
                continue
            # ログの欠けで購入が決済開始を上回る日があるので、分母は大きいほうに合わせる
            nb = max(n.get("begin_checkout", 0), n.get("purchase", 0), 1)
            ob = max(o.get("begin_checkout", 0), o.get("purchase", 0), 1)
            tests = {"conv": fisher_exact([[n.get("purchase", 0), nb - n.get("purchase", 0)],
                                           [o.get("purchase", 0), ob - o.get("purchase", 0)]], alternative="less").pvalue}
            ne, oe = n.get("error", 0), o.get("error", 0)
            if ne + oe > 0:
                share = n.sum() / (n.sum() + o.sum())
                tests["error"] = binomtest(int(ne), int(ne + oe), share, alternative="greater").pvalue
            for k, p in tests.items():
                if p < 0.01:
                    out.append(dict(domain="アプリ", series=f"release_check:{plat}:{new}対{old}:{k}", keys=f"platform={plat}",
                                    start=day, end=day, peak=round(-np.log10(p), 1), kind="新旧比較",
                                    dir="下" if k == "conv" else "上", days=1))
release_checks = pd.DataFrame(out, columns=["domain", "series", "keys", "start", "end", "peak", "kind", "dir", "days"])
save_table(release_checks, "release_checks")

# %% [markdown]
# ## ここまでで見えるもの
# Androidの5.4.0が、出した日（9/16）からエラーで鳴ります。iOSは鳴りません。

# %%
print(release_checks.to_string(index=False) if len(release_checks) else "なし")
