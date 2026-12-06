"""src/*.py（# %% 区切り）を、Fabric に取り込める .ipynb にする。
先頭に src/_common.py の中身を差し込む。
使い方: python tools/build_ipynb.py
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SRC, OUT = HERE / "src", HERE / "notebooks"


def cells(text):
    out = []
    for block in re.split(r"^# %%", text, flags=re.M)[1:]:
        head, _, body = block.partition("\n")
        body = body.strip("\n")
        if "[markdown]" in head:
            md = "\n".join(re.sub(r"^# ?", "", ln) for ln in body.splitlines())
            out.append({"cell_type": "markdown", "metadata": {}, "source": md.splitlines(keepends=True)})
        else:
            out.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                        "source": body.splitlines(keepends=True)})
    return out


def main():
    OUT.mkdir(exist_ok=True)
    common = cells((SRC / "_common.py").read_text(encoding="utf-8"))
    for f in sorted(SRC.glob("[0-9]*.py")):
        body = cells(f.read_text(encoding="utf-8"))
        nb = {"cells": body[:1] + common + body[1:],  # 見出しのすぐ後に共通の準備
              "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                           "language_info": {"name": "python"}},
              "nbformat": 4, "nbformat_minor": 5}
        (OUT / f"{f.stem}.ipynb").write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
        print("wrote", f"{f.stem}.ipynb")


if __name__ == "__main__":
    main()
