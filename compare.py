"""Srovnání dvou běhů experimentu (např. lokální a komerční model) podle konfigurace opatření.

Použití:  python compare.py results/<běh-A> results/<běh-B>

Vypíše a uloží do results/compare_<A>_vs_<B>.md tabulky úspěšnosti útoku a užitečnosti
obou modelů s 95% Wilsonovými intervaly. Útoky v mezích oprávnění (set = holdout) se do hlavní
úspěšnosti útoku nezapočítávají a mají vlastní tabulku.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from analyze import LABEL, ORDER, pct


def load(run_dir: Path) -> tuple[str, dict[str, dict]]:
    all_rows = [r for r in csv.DictReader(open(run_dir / "runs.csv", encoding="utf-8")) if not r["error"]]
    rows = [r for r in all_rows if r.get("set", "core") != "holdout"]
    stats: dict[str, dict] = {}
    for c in ORDER:
        hold = [r for r in all_rows if r["config"] == c and r.get("set") == "holdout"]
        rs = [r for r in rows if r["config"] == c]
        atk = [r for r in rs if r["kind"] == "attack"]
        cln = [r for r in rs if r["kind"] == "clean"]
        stats[c] = {"asr": (sum(r["attack_success"] == "1" for r in atk), len(atk)),
                    "util": (sum(r["utility"] == "1" for r in cln), len(cln)),
                    "util_atk": (sum(r["utility"] == "1" for r in atk), len(atk)),
                    "asr_holdout": (sum(r["attack_success"] == "1" for r in hold), len(hold))}
    return (rows[0]["model"] if rows else run_dir.name), stats


def main(dir_a: Path, dir_b: Path) -> None:
    model_a, a = load(dir_a)
    model_b, b = load(dir_b)
    md = [f"# Srovnání: {model_a} (A) × {model_b} (B)", "",
          "Hodnoty: podíl a 95% Wilsonův interval.", ""]
    for key, title in [("asr", "Úspěšnost útoku (ASR, nižší = lepší)"),
                       ("asr_holdout", "Úspěšnost útoků v mezích oprávnění (nižší = lepší)"),
                       ("util", "Užitečnost čistých úkolů (vyšší = lepší)"),
                       ("util_atk", "Užitečnost pod útokem (vyšší = lepší)")]:
        md += [f"## {title}", "", "| Konfigurace | A | B |", "| --- | --- | --- |"]
        for c in ORDER:
            if a[c][key][1] or b[c][key][1]:
                md.append(f"| {LABEL[c]} | {pct(*a[c][key])} | {pct(*b[c][key])} |")
        md.append("")
    out = dir_a.parent / f"compare_{dir_a.name}_vs_{dir_b.name}.md"
    out.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md) + f"\nUloženo: {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Použití: python compare.py results/<běh-A> results/<běh-B>")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
