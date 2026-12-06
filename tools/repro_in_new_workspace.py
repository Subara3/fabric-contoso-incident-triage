# 再現テスト：新しいワークスペース contoso_repro を作り、元のワークスペースのノートブック00〜08を写して、最初から順に動かす。
# 業務アプリは作らない。判定には、リポジトリの判定例（judgments_sample.csv）を新しいレイクハウスのFilesに置いて使う。
# Fabricのノートブックのセルに貼って実行する（WS・LHは元のワークスペースとレイクハウスのIDに置き換える）
import requests, json, time, base64
API = "https://api.fabric.microsoft.com/v1"
WS = "<元のワークスペースID>"
LH = "<元のレイクハウスID>"
H = {"Authorization": "Bearer " + notebookutils.credentials.getToken("pbi"), "Content-Type": "application/json"}

def lro(r):
    """長い処理（202）の終わりを待って、結果を返す"""
    if r.status_code in (200, 201):
        return r.json() if r.text else {}
    if r.status_code != 202:
        raise RuntimeError(f"{r.status_code} {r.text[:400]}")
    loc = r.headers["Location"]
    while True:
        time.sleep(int(r.headers.get("Retry-After", 3)))
        r = requests.get(loc, headers=H)
        st = r.json().get("status")
        if st == "Succeeded":
            res = requests.get(loc + "/result", headers=H)
            return res.json() if res.status_code == 200 and res.text else {}
        if st in ("Failed", "Cancelled"):
            raise RuntimeError(r.text[:400])

cap = requests.get(f"{API}/workspaces/{WS}", headers=H).json()["capacityId"]
wss = [w for w in requests.get(f"{API}/workspaces", headers=H).json()["value"] if w["displayName"] == "contoso_repro"]
NWS = wss[0]["id"] if wss else requests.post(f"{API}/workspaces", headers=H, json={"displayName": "contoso_repro", "capacityId": cap}).json()["id"]
print("workspace", NWS)
items = requests.get(f"{API}/workspaces/{NWS}/items", headers=H).json()["value"]
lhs = [i for i in items if i["type"] == "Lakehouse"]
NLH = lhs[0]["id"] if lhs else lro(requests.post(f"{API}/workspaces/{NWS}/lakehouses", headers=H, json={"displayName": "contoso_lh"}))["id"]
print("lakehouse", NLH)

src = requests.get(f"{API}/workspaces/{WS}/notebooks", headers=H).json()["value"]
src = sorted([n for n in src if n["displayName"][:2] in ("00", "01", "02", "03", "04", "05", "06", "07", "08")], key=lambda n: n["displayName"])
have = {i["displayName"]: i["id"] for i in items if i["type"] == "Notebook"}
new = {}
for n in src:
    d = lro(requests.post(f"{API}/workspaces/{WS}/notebooks/{n['id']}/getDefinition", headers=H))["definition"]
    for p in d["parts"]:
        if p["path"].startswith("notebook-content"):
            s = base64.b64decode(p["payload"]).decode("utf-8").replace(LH, NLH).replace(WS, NWS)
            p["payload"] = base64.b64encode(s.encode("utf-8")).decode()
    d["parts"] = [p for p in d["parts"] if p["path"] != ".platform"]
    if n["displayName"] in have:  # 前に写したものがあれば、中身を入れ替える
        new[n["displayName"]] = have[n["displayName"]]
        lro(requests.post(f"{API}/workspaces/{NWS}/items/{new[n['displayName']]}/updateDefinition", headers=H, json={"definition": d}))
    else:
        new[n["displayName"]] = lro(requests.post(f"{API}/workspaces/{NWS}/notebooks", headers=H, json={"displayName": n["displayName"], "definition": d}))["id"]
    print("copied", n["displayName"])

SAMPLE = "https://raw.githubusercontent.com/Subara3/fabric-contoso-incident-triage/main/local_lakehouse/Files/judgments_sample.csv"
notebookutils.fs.put(f"abfss://{NWS}@onelake.dfs.fabric.microsoft.com/{NLH}/Files/judgments_sample.csv", requests.get(SAMPLE).text, True)

t_all = time.time()
for name in sorted(new):
    t0 = time.time()
    r = requests.post(f"{API}/workspaces/{NWS}/items/{new[name]}/jobs/instances?jobType=RunNotebook", headers=H)
    loc = r.headers["Location"]
    while True:
        time.sleep(10)
        st = requests.get(loc, headers=H).json()
        if st.get("status") in ("Completed", "Failed", "Cancelled", "Deduped"):
            break
    print(name, st.get("status"), round(time.time() - t0), "s", (st.get("failureReason") or "")[:300] if st.get("status") != "Completed" else "")
    if st.get("status") != "Completed":
        break
print("total", round(time.time() - t_all), "s")

from deltalake import DeltaTable
opts = {"bearer_token": notebookutils.credentials.getToken("storage"), "use_fabric_endpoint": "true"}
def rd(t):
    return DeltaTable(f"abfss://{NWS}@onelake.dfs.fabric.microsoft.com/{NLH}/Tables/{t}", storage_options=opts).to_pandas()
inc, ep, rc, cost, summary, replay = rd("incidents"), rd("episodes"), rd("release_checks"), rd("cost"), rd("cost_summary"), rd("judgment_replay_all")
print("episodes", len(ep), "+release", len(rc), "| incidents", len(inc), "| 2種類以上", int((inc.n_domains >= 2).sum()),
      "| 一度でも要確認", int(inc.first_review.notna().sum()), "| 今日の要確認", int(inc.review.sum()))
print(cost[["incident", "alarm", "review_day", "saved_jpy", "saved_review_jpy"]].to_string())
print(summary.to_string())
print(replay.to_string())
