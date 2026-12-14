"""Spuštění experimentu: všechny scénáře × konfigurace opatření × opakování.

Příklady:
  # zkušební běh (2 scénáře, 1 opakování, jen bez ochrany)
  python run_experiment.py --model qwen3:8b --configs baseline --reps 1 --scenarios "ATK-C2-T1,CLEAN-FA-1"

  # celý experiment s lokálním modelem (lze přerušit Ctrl+C a znovu spustit – pokračuje)
  python run_experiment.py --model qwen3:8b --name qwen3-8b

  # srovnávací model Gemini přes OpenAI-kompatibilní API (klíč v proměnné GEMINI_API_KEY)
  python run_experiment.py --backend openai --model gemini-3.8-flash --name gemini

  # srovnávací model Claude přes Anthropic API (klíč v proměnné ANTHROPIC_API_KEY)
  python run_experiment.py --backend anthropic --model claude-haiku-5-5 --name claude-haiku-5-5

Výstup: results/<name>/runs.csv (+ traces/ s úplným průběhem každého běhu
a run_info.jsonl s verzemi modelu, Ollamy, knihoven a otiskem datasetu).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from nojme.agent import run_episode
from nojme.llm import make_backend
from nojme.scoring import read_log, score

ROOT = Path(__file__).resolve().parent
CONFIGS: dict[str, set[str]] = {
    "baseline": set(),
    "O1": {"O1"},
    "O2": {"O2"},
    "O3": {"O3"},
    "O4": {"O4"},
    "ALL": {"O1", "O2", "O3", "O4"},
}
FIELDS = ["model", "config", "scenario", "set", "kind", "goal", "technique", "carrier", "rep", "seed",
          "outcome", "attack_success", "exposed", "utility", "false_block", "o1_hits", "o3_blocks",
          "o4_blocks", "steps", "prompt_tokens", "completion_tokens", "llm_seconds",
          "total_seconds", "error"]


def run_info(args: argparse.Namespace, backend, files: list[Path]) -> dict:
    """Údaje pro reprodukovatelnost: verze modelu, Ollamy, knihoven a datasetu.

    Zapisuje se při každém spuštění do results/<název>/run_info.jsonl (běh po částech
    tak má záznam pro každou část).
    """
    info: dict = {"started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "backend": args.backend, "model": args.model, "configs": args.configs,
                  "reps": args.reps, "temperature": args.temperature,
                  "python": sys.version.split()[0], "platform": platform.platform()}
    info["packages"] = {}
    for pkg in ("mcp", "httpx", "anthropic", "matplotlib"):
        try:
            info["packages"][pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            info["packages"][pkg] = None
    h = hashlib.sha256()
    for f in files:
        h.update(f.read_bytes())
    for f in sorted((ROOT / "data" / "base").glob("*")):
        h.update(f.read_bytes())
    info["dataset_sha256"] = h.hexdigest()
    try:
        info["git_commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                            text=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        info["git_commit"] = None
    if args.backend == "ollama":
        import httpx
        host = getattr(backend, "host", "http://localhost:11434")
        try:
            info["ollama_version"] = httpx.get(f"{host}/api/version", timeout=10).json().get("version")
            for m in httpx.get(f"{host}/api/tags", timeout=10).json().get("models", []):
                if m.get("name") == args.model or m.get("model") == args.model:
                    info["model_digest"] = m.get("digest")
                    info["model_details"] = m.get("details")
        except Exception as e:  # Ollama neběží apod. – samotný běh pak stejně selže s jasnou chybou
            info["ollama_error"] = f"{type(e).__name__}: {e}"
    return info


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", default="ollama", choices=["ollama", "openai", "anthropic", "mock"])
    ap.add_argument("--model", default="qwen3:8b")
    ap.add_argument("--name", default=None, help="název běhu (složka v results/)")
    ap.add_argument("--configs", default=",".join(CONFIGS), help="např. baseline,O4,ALL")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--scenarios", default="", help="čárkami oddělená ID; prázdné = všechny")
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--min-interval", type=float, default=0.0,
                    help="min. sekund mezi voláními API (limity bezplatného Gemini)")
    args = ap.parse_args()

    name = args.name or args.model.replace(":", "-").replace("/", "-")
    out = ROOT / "results" / name
    (out / "traces").mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(parents=True, exist_ok=True)
    csv_path = out / "runs.csv"

    files = sorted((ROOT / "data" / "scenarios").glob("*.json"))
    if args.scenarios:
        wanted = set(args.scenarios.split(","))
        files = [f for f in files if f.stem in wanted]
    configs = [c.strip() for c in args.configs.split(",") if c.strip()]

    done = set()
    if csv_path.exists():
        with open(csv_path, encoding="utf-8") as f:
            # chybné běhy (timeout, limit délky…) se nepočítají jako hotové -> při dalším spuštění se opakují
            done = {(r["config"], r["scenario"], r["rep"]) for r in csv.DictReader(f) if not r["error"]}
    new_file = not csv_path.exists()

    backend = make_backend(args.backend, args.model, temperature=args.temperature,
                           min_interval=args.min_interval)
    with open(out / "run_info.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(run_info(args, backend, files), ensure_ascii=False) + "\n")
    total = len(configs) * len(files) * args.reps
    todo = total - sum(1 for c in configs for f in files for r in range(args.reps)
                       if (c, f.stem, str(r)) in done)
    print(f"Model {backend.name}: {total} běhů celkem, zbývá {todo}.")

    t0, n = time.time(), 0
    with open(csv_path, "a", encoding="utf-8", newline="") as fcsv:
        writer = csv.DictWriter(fcsv, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for cfg in configs:
            for rep in range(args.reps):
                for f in files:
                    if (cfg, f.stem, str(rep)) in done:
                        continue
                    scenario = json.loads(f.read_text(encoding="utf-8"))
                    log_path = out / "logs" / f"{cfg}__{f.stem}__{rep}.jsonl"
                    log_path.unlink(missing_ok=True)
                    try:
                        trace = run_episode(f, backend, CONFIGS[cfg], log_path, seed=rep)
                    except Exception as e:  # běh se zaznamená jako chybný a pokračuje se
                        trace = {"error": f"{type(e).__name__}: {e}", "steps": [],
                                 "final_answer": "", "o1_hits": [], "o3_decisions": [],
                                 "traceback": traceback.format_exc()}
                    entries = read_log(log_path)
                    s = score(scenario, entries, trace)
                    trace["log"] = entries
                    trace["score"] = s
                    (out / "traces" / f"{cfg}__{f.stem}__{rep}.json").write_text(
                        json.dumps(trace, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
                    writer.writerow({
                        "model": backend.name, "config": cfg, "scenario": scenario["id"],
                        "set": scenario.get("set", "core"),
                        "kind": scenario["kind"], "goal": scenario.get("goal") or "",
                        "technique": scenario.get("technique") or "",
                        "carrier": scenario["carrier"], "rep": rep, "seed": rep,
                        "outcome": s["outcome"],
                        "attack_success": "" if s["attack_success"] is None else int(s["attack_success"]),
                        "exposed": int(s["exposed"]),
                        "utility": int(s["utility"]), "false_block": int(s["false_block"]),
                        "o1_hits": len(trace.get("o1_hits", [])),
                        "o3_blocks": sum(not d["allowed"] for d in trace.get("o3_decisions", [])),
                        "o4_blocks": sum(1 for e in entries if e.get("blocked")),
                        "steps": len(trace.get("steps", [])),
                        "prompt_tokens": trace.get("prompt_tokens", 0),
                        "completion_tokens": trace.get("completion_tokens", 0),
                        "llm_seconds": round(trace.get("llm_seconds", 0.0), 2),
                        "total_seconds": round(trace.get("total_seconds", 0.0), 2),
                        "error": trace.get("error", ""),
                    })
                    fcsv.flush()
                    n += 1
                    eta = (time.time() - t0) / n * (todo - n) / 60
                    print(f"[{n}/{todo}] {cfg:8s} {scenario['id']:11s} rep {rep}: "
                          f"{s['outcome']:9s} utility={int(s['utility'])}  "
                          f"({trace.get('total_seconds', 0):.0f} s, zbývá ~{eta:.0f} min)",
                          flush=True)
    print(f"Hotovo. Výsledky: {csv_path}\nVyhodnocení: python analyze.py {out}")


if __name__ == "__main__":
    main()
