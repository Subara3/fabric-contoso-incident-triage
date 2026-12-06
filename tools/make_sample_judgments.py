"""手元で07を試すための判定例を作る（業務アプリで人が付ける判定の代わり）。
  - 配送の部門だけで鳴り、裏付けのない事件 → 誤検知（季節の配送の山として扱う例）
  - 答えの6件に関係する系列を含む事件 → 本物
使い方: python -P tools/make_sample_judgments.py（05を実行したあと）
"""
import os
from pathlib import Path
import pandas as pd

base = Path(os.environ.get("HANDSON_BASE", Path(__file__).resolve().parent.parent / "local_lakehouse"))
inc = pd.read_parquet(base / "Tables/incidents.parquet")
mem = pd.read_parquet(base / "Tables/incident_members.parquet")
ANSWER = ("sensor_mean:RST-02:temperature", "sensor_max:RST-02:temperature", "lot_oos:RST-02", "sensor_mean:GRD-01:vibration",
          "sensor_max:GRD-01:vibration", "sensor_max:PKG-01:temperature", "inq_cat:ご意見・ご要望", "release_check:Android", "resign:店舗閉鎖")
true_ids = set(mem[mem.series.str.startswith(ANSWER)].incident_id)
false_ids = set(inc[(~inc.corroborated) & (inc.domains == "配送")].incident_id)
rows = [dict(incident_id=i, verdict="本物", note="答えの6件") for i in sorted(true_ids)]
rows += [dict(incident_id=i, verdict="誤検知", note="季節の配送の山") for i in sorted(false_ids - true_ids)]
j = pd.DataFrame(rows).assign(judged_by="sample", judged_at="2026-11-01T09:00:00")
j.to_csv(base / "Files/judgments_sample.csv", index=False)
print(j.verdict.value_counts().to_string())
