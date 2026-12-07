# %% [markdown]
# # 要確認を知らせる（10）
# 新しく要確認に出た事件がある朝だけ、チャットに知らせます。担当者が毎朝アプリを開かなくても、見るものがある朝が分かります。
#
# - 知らせるのは、要確認に出ていて、まだ判定が付いておらず、まだ知らせていない事件です
# - 知らせた事件は`notified`テーブルに残し、同じ事件を二度知らせません
# - 知らせる先は、Webhookのアドレスを1行書いたファイル（`Files/config/notify_webhook.txt`）で決めます。ファイルが無ければ、文面を表示するだけで送りません
#
# Webhookのアドレスは、知っている人なら誰でも投稿できる鍵のようなものです。ノートブックやリポジトリには書かず、レイクハウスのファイルに置きます。
# ここではDiscordのWebhookで試しました。TeamsやSlackのWebhookは試していません。アドレスにdiscordが入っていないときは、本文を`text`という項目で送ります（Slackの形）。
#
# `AS_OF`に日付を入れると、その日のデータで新しく要確認に出た事件を知らせます。配布データは2026年10月で終わっていて新しい事件は出ないので、動きを確かめるときに使います。

# %%
import json
import urllib.request

AS_OF = None  # 例："2026-07-08"。過去の朝を再生するときだけ入れる

incidents = load_table("incidents")
members = load_table("incident_members")
members = members[members.src == "異常"]
if AS_OF:
    day = pd.Timestamp(AS_OF)
    new = incidents[incidents.first_review == day]
    members = members[members.start <= day]  # その日までに始まっていた異常だけを書く
    when = f"{day:%Y-%m-%d}のデータで再生"
else:
    judged = set(load_judgments().incident_id)
    told = set(load_table("notified").incident_id) if table_exists("notified") else set()
    new = incidents[incidents.review & ~incidents.incident_id.isin(judged | told)]
    when = f"{pd.Timestamp.now(tz='Asia/Tokyo'):%Y-%m-%d}の朝"
new = new.sort_values("start")

lines = [f"【要確認】新しい事件が{len(new)}件あります（{when}）"]
for r in new.itertuples():
    m = members[members.incident_id == r.incident_id].sort_values("start")
    lines.append(f"・{r.incident_id}｜{m.start.min():%m/%d}から｜{'・'.join(sorted(set(m.domain)))}")
    lines.append("　" + "、".join(m.series.drop_duplicates().head(4)))
lines.append("業務アプリの「要確認」で、本物・誤検知・保留を付けてください。")
text = "\n".join(lines)
if len(text) > 1900:  # Discordは1回に2000文字まで
    text = text[:1880] + "\n…（続きは業務アプリで）"
print(text if len(new) else "新しく要確認に出た事件はありません。知らせません")

# %% [markdown]
# ## 送る
# 新しい事件があり、Webhookのアドレスが置いてあるときだけ送ります。送れたら、知らせた事件を`notified`に足します。

# %%
hook = FILES / "config" / "notify_webhook.txt"
if len(new) and hook.exists():
    url = hook.read_text(encoding="utf-8").strip()
    key = "content" if "discord" in url else "text"  # Discordはcontent、Slackはtext
    req = urllib.request.Request(url, data=json.dumps({key: text}).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "contoso-incident-triage"})
    with urllib.request.urlopen(req, timeout=30) as res:
        print(f"送りました（HTTP {res.status}）")
    if not AS_OF:  # 再生のときは記録しない
        today = pd.Timestamp.now(tz="Asia/Tokyo").normalize().tz_localize(None)
        log = pd.DataFrame({"incident_id": new.incident_id.values, "date": today})
        if table_exists("notified"):
            log = pd.concat([load_table("notified"), log], ignore_index=True)
        save_table(log, "notified")
elif len(new):
    print("Webhookのアドレス（Files/config/notify_webhook.txt）が無いので、送っていません")
