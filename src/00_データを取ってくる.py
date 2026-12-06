# %% [markdown]
# # データを取ってくる（00）
# コンテストで配られているContoso Coffeeのダミーデータ（ZIP、約54MB）を、レイクハウスの`Files/raw`に取ってきて展開します。
#
# 出典：Zenn × Microsoft Fabric記事投稿コンテスト ダミーデータ（日本マイクロソフト株式会社）, CC BY 4.0

# %%
import urllib.request
import zipfile

URL = "https://static.zenn.studio/permanent/contest/microsoft-fabric-2026/contoso-coffee-dummy-data.zip"
raw = FILES / "raw"
raw.mkdir(parents=True, exist_ok=True)
zp = raw / "contoso-coffee-dummy-data.zip"
if not zp.exists():
    # Pythonの既定の名乗り（Python-urllib）だと、配布元に403で断られることがある
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req) as r:
        zp.write_bytes(r.read())
with zipfile.ZipFile(zp) as z:
    z.extractall(raw)
print(f"{zp.stat().st_size / 1e6:.1f} MBを展開しました")

# %% [markdown]
# ## ここまでで見えるもの
# 8つの部門のフォルダ（01〜08）と、共通のマスタ（00）が並びます。
# 中のREADMEに「出来事を仕込んだが、いつ何が起きたかは書いていない。データから探して」とあります。このハンズオンでは、それを探す仕組みを作ります。

# %%
for p in sorted(DATA.iterdir()):
    n = sum(1 for _ in p.rglob("*")) if p.is_dir() else ""
    print(p.name, n)
