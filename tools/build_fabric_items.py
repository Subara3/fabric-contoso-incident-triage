"""handson/notebooks/*.ipynb から、fab import 用のフォルダを作る（元のファイルは読むだけ）。

使い方:
  python build_fabric_items.py <handsonフォルダ> <出力フォルダ> <workspace_id> <lakehouse_id> [lakehouse_name] [kernel]

出力:
  <出力>/<ノートブック名>.Notebook/notebook-content.ipynb   … Python ノートブック（jupyter カーネル）＋既定レイクハウス
  <出力>/pipeline_template/pipeline-content.json            … notebookId を後で差し込むひな形（01→02→03→05→06）
  <出力>/schedule_daily_0600_jst.json                        … fab job run-sch -i に渡すスケジュール

メタデータの値は microsoft/fabric-toolbox の実例（Deploy_FUAM.ipynb、00_Deploy_FCA.Notebook）と同じ形。
JSON は ASCII・BOM なしで書く（fab は既定の文字コードでファイルを開くため）。
"""
import json
import sys
import uuid
from pathlib import Path

PIPELINE_ORDER = ["01", "07", "02", "03", "05", "06"]  # 07で前日までの判定から閾値を作り、02がそれを使う


def patch_notebook(nb, workspace_id, lakehouse_id, lakehouse_name, kernel):
    cell_meta = {"language": "python", "language_group": "jupyter_python"}
    nb["metadata"] = {
        "kernel_info": {"name": "jupyter", "jupyter_kernel_name": kernel},
        "kernelspec": {"name": "jupyter", "display_name": "Jupyter", "language": "Jupyter"},
        "language_info": {"name": "python"},
        "microsoft": dict(cell_meta),
        "dependencies": {
            "lakehouse": {
                "default_lakehouse": lakehouse_id,
                "default_lakehouse_name": lakehouse_name,
                "default_lakehouse_workspace_id": workspace_id,
                "known_lakehouses": [{"id": lakehouse_id}],
            }
        },
    }
    for cell in nb["cells"]:
        cell.setdefault("id", uuid.uuid4().hex)
        cell.setdefault("metadata", {})["microsoft"] = dict(cell_meta)
        if cell["cell_type"] == "code":
            cell["outputs"], cell["execution_count"] = [], None
    return nb


def main():
    handson, out = Path(sys.argv[1]), Path(sys.argv[2])
    workspace_id, lakehouse_id = sys.argv[3], sys.argv[4]
    lakehouse_name = sys.argv[5] if len(sys.argv) > 5 else "contoso_lh"
    kernel = sys.argv[6] if len(sys.argv) > 6 else "python3.11"

    names = []
    for src in sorted((handson / "notebooks").glob("*.ipynb")):
        nb = patch_notebook(json.loads(src.read_text(encoding="utf-8")), workspace_id, lakehouse_id, lakehouse_name, kernel)
        folder = out / f"{src.stem}.Notebook"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "notebook-content.ipynb").write_text(json.dumps(nb, ensure_ascii=True, indent=1), encoding="ascii")
        names.append(src.stem)
        print("wrote", folder)

    activities, prev = [], None
    for prefix in PIPELINE_ORDER:
        name = next(n for n in names if n.startswith(prefix))
        act = {
            "name": f"nb{prefix}",
            "type": "TridentNotebook",
            "dependsOn": [{"activity": prev, "dependencyConditions": ["Succeeded"]}] if prev else [],
            "policy": {"timeout": "0.02:00:00", "retry": 0, "retryIntervalInSeconds": 30,
                       "secureOutput": False, "secureInput": False},
            "typeProperties": {"notebookId": f"<<notebookId:{name}>>", "workspaceId": workspace_id},
        }
        activities.append(act)
        prev = act["name"]
    tpl = out / "pipeline_template"
    tpl.mkdir(parents=True, exist_ok=True)
    (tpl / "pipeline-content.json").write_text(
        json.dumps({"properties": {"activities": activities}}, ensure_ascii=True, indent=2), encoding="ascii")

    schedule = {"enabled": True, "configuration": {
        "type": "Daily", "startDateTime": "2026-12-07T00:00:00", "endDateTime": "2027-12-31T23:59:00",
        "localTimeZoneId": "Tokyo Standard Time", "times": ["06:00"]}}
    (out / "schedule_daily_0600_jst.json").write_text(json.dumps(schedule, indent=2), encoding="ascii")
    print("wrote", tpl, "and schedule json")


if __name__ == "__main__":
    main()
