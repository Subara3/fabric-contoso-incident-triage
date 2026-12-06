"""ノートブックの中身を、手元のパソコンで順に動かして確かめる。
local_lakehouse/ を Fabric のレイクハウスの代わりに使う。
使い方: python -P tools/run_local.py [ZIPのパス]   （ZIPを渡すとダウンロードせずにそれを使う）
"""
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
base = HERE / "local_lakehouse"
os.environ["HANDSON_BASE"] = str(base)
if len(sys.argv) > 1:
    raw = base / "Files" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    if not (raw / "contoso-coffee-dummy-data.zip").exists():
        shutil.copy(sys.argv[1], raw / "contoso-coffee-dummy-data.zip")

common = (HERE / "src" / "_common.py").read_text(encoding="utf-8")
only = sys.argv[2:]  # 番号を渡すとそれだけ動かす（例 04 05）
for f in sorted((HERE / "src").glob("[0-9]*.py")):
    if only and f.name[:2] not in only:
        continue
    if f.name.startswith("07") and not (base / "Files" / "judgments_sample.csv").exists():
        exec(compile((HERE / "tools" / "make_sample_judgments.py").read_text(encoding="utf-8"), "make_sample_judgments.py", "exec"), {"__name__": "__main__", "__file__": str(HERE / "tools" / "make_sample_judgments.py")})
    print(f"\n==================== {f.stem} ====================", flush=True)
    t = time.time()
    exec(compile(common + "\n" + f.read_text(encoding="utf-8"), str(f), "exec"), {"__name__": "__main__"})
    print(f"（{time.time() - t:.0f} 秒）")
