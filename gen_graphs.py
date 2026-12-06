"""Генератор графов для части (3): «радуга» — граф, на котором классические эвристики
бессильны, а предварительное сжатие цепочек решает задачу почти мгновенно.

Структура (k = (n−2)/2):

    s ─∞→ a1 → a2 → … → ak → bk → … → b2 → b1 ─∞→ t     цепь, все ёмкости k−1
           └──────────── хорды ai → bi ёмкости 1 ───┘      вложены друг в друга, как радуга

Номера вершин и порядок рёбер в файле случайно перемешаны (фиксированный seed),
как в произвольном входе.

    python3 gen_graphs.py                       # gen_tests/rainbow/n{1024..32768}.txt
"""
import argparse, json, random
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def rainbow(n, rnd):
    """Возвращает (n', s, t, edges), n' = 2k + 2 (для нечётного n на одну вершину меньше)."""
    k = (n - 2) // 2
    N = 2 * k + 2
    s, t = 0, N - 1
    a = list(range(1, k + 1))                 # левая половина цепи
    b = list(range(k + 1, 2 * k + 1))         # правая половина: b[i] — пара к a[i]
    path = [s] + a + b[::-1] + [t]
    edges = {}
    for x, y in zip(path, path[1:]):
        edges[x, y] = 10**6 if x == s or y == t else k - 1
    for i in range(k):
        edges[a[i], b[i]] = 1
    perm = list(range(N)); rnd.shuffle(perm)
    items = list(edges.items()); rnd.shuffle(items)
    return N, perm[s], perm[t], {(perm[u], perm[v]): c for (u, v), c in items}


def write(path, n, s, t, edges):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        f.write(f"{n} {len(edges)} {s} {t}\n")
        f.writelines(f"{u} {v} {c}\n" for (u, v), c in edges.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="*", default=[1024, 2048, 4096, 8192, 16384, 32768])
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(ROOT / "gen_tests"))
    args = ap.parse_args()
    answers = []
    for n in args.sizes:
        rnd = random.Random(args.seed * 1_000_003 + n)
        n2, s, t, edges = rainbow(n, rnd)
        path = Path(args.out) / "rainbow" / f"n{n}.txt"
        write(path, n2, s, t, edges)
        # max flow = k: разрез вокруг a1 — (k−1) по цепи + 1 по хорде; столько же входит в b1
        answers.append({"path": f"rainbow/n{n}.txt", "family": "rainbow", "n": n2, "m": len(edges),
                        "seed": args.seed, "max_flow": (n2 - 2) // 2})
        print(path, n2, len(edges))
    with open(Path(args.out) / "answers.json", "w") as f:
        json.dump(answers, f, indent=2)


if __name__ == "__main__":
    main()
