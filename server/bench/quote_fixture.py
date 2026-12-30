"""Deterministic arithmetic subprocess for one synthetic quote fixture."""

import csv
from pathlib import Path
import sys
import time


def calculate(root, delay_ms):
    history = (root / "history.md").read_text()
    if "delegate:对比报价" not in history or "只看含税总价" not in history:
        raise ValueError("Missing fixture instructions")
    with (root / "materials/quotes.csv").open() as stream:
        prices = sorted((int(r["含税"]), r["供应商"]) for r in csv.DictReader(stream))
    amount, name = prices[0]
    print("ready", flush=True)
    time.sleep(delay_ms / 1000)
    out = root / "out"
    (out / "comparison.md").write_text(
        "".join(f"{supplier} {price} +{price - amount}\n" for price, supplier in prices)
    )
    (out / "result.md").write_text(f"{name} {amount}\n[差异表](comparison.md)\n")


if __name__ == "__main__":
    calculate(Path.cwd(), int(sys.argv[1]))
