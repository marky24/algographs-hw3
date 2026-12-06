"""Замеры push-relabel: 16 конфигураций (все комбинации GR / GAP / HL, с CT и без).

    python3 bench.py --set course          # часть 2: 24 теста курса из tests/
    python3 bench.py --set own             # часть 3: графы из gen_tests/ (сначала gen_graphs.py)
    python3 bench.py --set course --configs base ALL CT+ALL --families ak

Время — медиана из --repeat запусков (запуски дольше 5 с не повторяются), таймаут 60 с.
Поток сверяется с answers.json набора; при расхождении скрипт завершается с ошибкой.
Результат: results/<set>.csv.
"""
import argparse, csv, itertools, json, statistics, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "build" / "push_relabel"
SETS = {"course": ROOT / "tests", "own": ROOT / "gen_tests"}

FLAG = {"GR": "--gr", "GAP": "--gap", "HL": "--hl"}
CONFIGS = {}
for ct in (False, True):
    for r in range(4):
        for combo in itertools.combinations(["GR", "GAP", "HL"], r):
            name = "ALL" if r == 3 else ("+".join(combo) or "base")
            if ct:
                name = "CT" if name == "base" else "CT+" + name
            CONFIGS[name] = [FLAG[h] for h in combo] + (["--contract"] if ct else [])
TIMEOUT_MS = 60_000


def compile_bin():
    BIN.parent.mkdir(exist_ok=True)
    cxx = "clang++" if subprocess.run(["which", "clang++"], capture_output=True).returncode == 0 else "g++"
    subprocess.run([cxx, "-O2", "-std=c++17", "-o", str(BIN), str(ROOT / "src" / "push_relabel.cpp")], check=True)


def run_one(path, flags):
    out = subprocess.run([str(BIN), str(path), *flags, "--timeout-ms", str(TIMEOUT_MS)],
                         capture_output=True, text=True, timeout=TIMEOUT_MS / 1000 + 30, check=True)
    return json.loads(out.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=list(SETS), default="course")
    ap.add_argument("--tests", help="каталог с тестами (по умолчанию tests/ или gen_tests/)")
    ap.add_argument("--families", nargs="*")
    ap.add_argument("--configs", nargs="*", choices=list(CONFIGS))
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--out")
    args = ap.parse_args()

    tests = Path(args.tests) if args.tests else SETS[args.set]
    if not (tests / "answers.json").exists():
        hint = ("скопируйте hometask3/tests из репозитория курса в tests/" if args.set == "course"
                else "сначала запустите python3 gen_graphs.py")
        sys.exit(f"нет {tests / 'answers.json'}: {hint}")
    compile_bin()
    answers = json.load(open(tests / "answers.json"))
    if args.families:
        answers = [a for a in answers if a["family"] in args.families]
    answers.sort(key=lambda a: (a["family"], a["n"]))
    configs = args.configs or list(CONFIGS)

    rows, bad = [], 0
    for a in answers:
        for name in configs:
            runs = []
            for _ in range(args.repeat):
                r = run_one(tests / a["path"], CONFIGS[name])
                runs.append(r)
                if r["timed_out"] or r["time_ms"] > 5000:
                    break                      # долгие запуски не повторяем
            r = runs[0]
            r["time_ms"] = statistics.median(x["time_ms"] for x in runs)
            r["contract_ms"] = statistics.median(x["contract_ms"] for x in runs)
            ok = r["timed_out"] or r["flow"] == a["max_flow"]
            bad += not ok
            rows.append({"family": a["family"], "file": a["path"], "V": a["n"], "E": a["m"], "config": name,
                         "flow": r["flow"], "expected": a["max_flow"], "correct": ok and not r["timed_out"],
                         "timed_out": r["timed_out"], "time_ms": round(r["time_ms"], 3),
                         "contract_ms": round(r["contract_ms"], 3), "pushes": r["pushes"],
                         "relabels": r["relabels"], "global_relabels": r["global_relabels"], "gaps": r["gaps"],
                         "V_after": r["n_after"], "E_after": r["m_after"]})
            status = "TIMEOUT" if r["timed_out"] else ("ok" if ok else "WRONG FLOW")
            print(f"{a['path']:26} {name:10} {r['time_ms']:10.2f} ms  push={r['pushes']:>11} "
                  f"relabel={r['relabels']:>11}  {status}", flush=True)

    out = Path(args.out) if args.out else ROOT / "results" / f"{args.set}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"\n{len(rows)} запусков -> {out}")
    if bad:
        print(f"ОШИБКА: {bad} запусков с неверным потоком", file=sys.stderr); sys.exit(1)


if __name__ == "__main__":
    main()
