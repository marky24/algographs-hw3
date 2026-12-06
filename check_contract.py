"""Проверка корректности: поток не зависит от эвристик, в том числе от сжатия цепочек.

Генерируются «опасные» для сжатия графы (цепочки, встречные рёбра и 2-циклы, кольца,
пучки параллельных цепочек, s и t внутри цепочек, последовательно-параллельные графы,
тупики, «радуга», крайние случаи, переполнение int32 после склейки ёмкостей) и на каждом
все 16 конфигураций (base/GR/GAP/HL и их комбинации, с --contract и без) сравниваются
с независимым оракулом — алгоритмом Эдмондса–Карпа на исходном графе.

    python3 check_contract.py [--small 3000] [--seed 12345]
"""
import collections, itertools, json, os, random, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "build" / "push_relabel"
N_SMALL = int(sys.argv[sys.argv.index("--small") + 1]) if "--small" in sys.argv else 3000
SEED = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 12345
TMP = tempfile.mkdtemp(prefix="pr_check_")
SRC = os.path.join(TMP, "g.txt")
HEUR = ["--gr", "--gap", "--hl"]
CONF = [list(c) + ct for ct in ([], ["--contract"]) for r in range(4) for c in itertools.combinations(HEUR, r)]
rnd = random.Random(SEED)

def cap():
    return rnd.choice([1, 1, 2, 3, rnd.randint(1, 20), rnd.randint(1, 1000), 10**6])


class G:
    """Граф в формате задания: без петель и кратных рёбер в одну сторону."""
    def __init__(self):
        self.n = 0; self.e = {}
    def v(self):
        self.n += 1; return self.n - 1
    def add(self, u, w, c=None):
        if u != w and (u, w) not in self.e: self.e[u, w] = cap() if c is None else c
    def chain(self, u, w, length, c=None):
        """u -> x1 -> ... -> x_{length-1} -> w"""
        prev = u
        for _ in range(length - 1):
            x = self.v(); self.add(prev, x, c); prev = x
        self.add(prev, w, c)


# ------------------------------------------------------------ генераторы
def g_subdivide():           # случайный граф, рёбра подразбиты на цепочки
    g = G(); k = rnd.randint(2, 8); core = [g.v() for _ in range(k)]
    for _ in range(rnd.randint(1, 3 * k)):
        u, w = rnd.sample(core, 2); g.chain(u, w, rnd.randint(1, 5))
    return g, core[0], core[1]

def g_antiparallel():        # цепочки со встречными рёбрами и 2-циклами
    g = G(); s, t = g.v(), g.v(); path = [s] + [g.v() for _ in range(rnd.randint(1, 10))] + [t]
    for a, b in zip(path, path[1:]):
        g.add(a, b)
        if rnd.random() < .4: g.add(b, a)
    for _ in range(rnd.randint(0, 4)):        # висячие 2-циклы x <-> y
        x = rnd.choice(path); y = g.v(); g.add(x, y); g.add(y, x)
    return g, s, t

def g_rings():               # кольца из вершин степени 2, в т.ч. через s и t
    g = G(); s, t = g.v(), g.v(); g.chain(s, t, rnd.randint(1, 4))
    for _ in range(rnd.randint(1, 4)):
        ring = [g.v() for _ in range(rnd.randint(2, 6))]
        mode = rnd.random()
        if mode < .3: ring[0] = s
        elif mode < .5: ring[0] = t
        elif mode < .7: g.add(rnd.choice([s, t]), ring[1])           # кольцо прицеплено одним ребром
        for a, b in zip(ring, ring[1:] + ring[:1]): g.add(a, b)
    return g, s, t

def g_bundle():              # пучки параллельных цепочек + прямые и встречные рёбра
    g = G(); s, t = g.v(), g.v(); hubs = [s, t] + [g.v() for _ in range(rnd.randint(0, 3))]
    for _ in range(rnd.randint(1, 4)):
        u, w = rnd.sample(hubs, 2)
        for _ in range(rnd.randint(2, 6)): g.chain(u, w, rnd.randint(2, 4))
        if rnd.random() < .5: g.add(u, w)
        if rnd.random() < .3: g.add(w, u)
    return g, s, t

def g_st_in_chain():         # s и t сами внутри цепочек (1 вход, 1 выход)
    g = G(); a, s, b, t, c = [g.v() for _ in range(5)]
    g.chain(a, s, rnd.randint(1, 3)); g.chain(s, b, rnd.randint(1, 3))
    g.chain(b, t, rnd.randint(1, 3)); g.chain(t, c, rnd.randint(1, 3))
    if rnd.random() < .5: g.chain(c, a, rnd.randint(1, 3))      # большой цикл через s и t
    if rnd.random() < .5: g.chain(s, t, rnd.randint(1, 3))
    return g, s, t

def g_series_parallel():     # случайный SP-граф, иногда с перевёрнутыми рёбрами
    g = G(); s, t = g.v(), g.v()
    def build(u, w, depth):
        r = rnd.random()
        if depth == 0 or r < .25: g.add(u, w); return
        if r < .6:
            m = g.v(); build(u, m, depth - 1); build(m, w, depth - 1)
        else:
            for _ in range(rnd.randint(2, 3)):
                m = g.v(); build(u, m, depth - 1); build(m, w, depth - 1)
    build(s, t, rnd.randint(1, 4))
    for (u, w) in list(g.e):
        if rnd.random() < .1:
            c = g.e.pop((u, w)); g.add(w, u, c)
    return g, s, t

def g_deadends():            # тупики: цепочки в никуда, в s, из t
    g = G(); s, t = g.v(), g.v(); mid = [g.v() for _ in range(rnd.randint(1, 4))]
    for x in mid: g.chain(s, x, rnd.randint(1, 3)); g.chain(x, t, rnd.randint(1, 3))
    for _ in range(rnd.randint(1, 5)):
        x = rnd.choice([s, t] + mid); kind = rnd.random()
        if kind < .33: g.chain(x, g.v(), rnd.randint(1, 4))          # в тупик
        elif kind < .66: g.chain(g.v(), x, rnd.randint(1, 4))        # из источника-тупика
        else: g.chain(rnd.choice(mid + [t]), s, rnd.randint(1, 3)) if rnd.random() < .5 else g.chain(t, rnd.choice(mid + [s]), rnd.randint(1, 3))
    return g, s, t

def g_rainbow():             # «радуга» как в ak, со случайными ёмкостями
    g = G(); s, t = g.v(), g.v(); k = rnd.randint(1, 8)
    a = [g.v() for _ in range(k)]; b = [g.v() for _ in range(k)]
    path = [s] + a + b[::-1] + [t]
    for x, y in zip(path, path[1:]): g.add(x, y)
    for i in range(k):
        if rnd.random() < .8: g.add(a[i], b[i])
    return g, s, t

def g_noise(base):           # любой генератор + случайные лишние рёбра
    g, s, t = base()
    for _ in range(rnd.randint(1, 4)):
        if g.n >= 2: g.add(*rnd.sample(range(g.n), 2))
    return g, s, t

GENS = [g_subdivide, g_antiparallel, g_rings, g_bundle, g_st_in_chain, g_series_parallel, g_deadends, g_rainbow]

def edge_cases():
    g = G(); s, t = g.v(), g.v(); yield "m=0", g, s, t
    g = G(); s, t = g.v(), g.v(); g.add(s, t, 7); yield "только s->t", g, s, t
    g = G(); s, t = g.v(), g.v(); g.add(t, s, 7); yield "только t->s", g, s, t
    g = G(); s, t = g.v(), g.v(); g.chain(s, t, 30, 5); yield "длинная цепь s..t", g, s, t
    g = G(); s, t = g.v(), g.v(); g.chain(s, t, 5, 3); g.add(s, t, 4); yield "цепь + прямое s->t", g, s, t
    g = G(); s, t = g.v(), g.v(); g.chain(t, s, 5); yield "цепь t..s (поток 0)", g, s, t
    g = G(); s, t = g.v(), g.v(); x = g.v(); g.add(s, x, 5); g.add(x, s, 5); g.add(x, t, 2); yield "2-цикл у s", g, s, t
    g = G(); s, t = g.v(), g.v(); g.v(); g.v(); g.add(s, t, 1); yield "изолированные вершины", g, s, t

def overflow_cases():
    for k in [2148, 3000, 5000]:              # k * 10^6 > 2^31 - 1
        g = G(); s, t = g.v(), g.v()
        for _ in range(k): g.chain(s, t, 2, 10**6)
        yield f"{k} параллельных путей по 10^6", g, s, t, k * 10**6
    g = G(); s, t = g.v(), g.v(); u, w = g.v(), g.v()
    for _ in range(4000): g.chain(u, w, 3, 10**6)
    g.add(s, u, 10**6); g.add(w, t, 10**6); g.add(s, w, 10**6)
    yield "переполнение внутри, поток 10^6", g, s, t, 10**6

# ------------------------------------------------------------ проверки
def write(g, s, t, path):
    with open(path, "w") as f:
        f.write(f"{g.n} {len(g.e)} {s} {t}\n" + "".join(f"{u} {w} {c}\n" for (u, w), c in g.e.items()))

def ek(n, e, s, t):
    """Эдмондс–Карп: независимый оракул."""
    capd = collections.defaultdict(int); adj = collections.defaultdict(set)
    for (u, w), c in e.items(): capd[u, w] += c; adj[u].add(w); adj[w].add(u)
    f = 0
    while True:
        par = {s: None}; q = collections.deque([s])
        while q and t not in par:
            u = q.popleft()
            for w in adj[u]:
                if w not in par and capd[u, w] > 0: par[w] = u; q.append(w)
        if t not in par: return f
        b, v = float("inf"), t
        while par[v] is not None: b = min(b, capd[par[v], v]); v = par[v]
        v = t
        while par[v] is not None: capd[par[v], v] -= b; capd[v, par[v]] += b; v = par[v]
        f += b

def run(path, flags):
    return json.loads(subprocess.run([str(BIN), path, *flags], capture_output=True, text=True, check=True).stdout)

def check(name, g, s, t, want=None):
    write(g, s, t, SRC)
    if want is None: want = ek(g.n, g.e, s, t)
    res = [run(SRC, c) for c in CONF]
    ok = all(r["flow"] == want for r in res)
    info = dict(name=name, n=g.n, m=len(g.e), want=want,
                n_after=res[-1]["n_after"], flows={" ".join(c) or "base": r["flow"] for c, r in zip(CONF, res)})
    return ok, info

def main():
    if not BIN.exists():
        sys.exit("сначала соберите: clang++ -O2 -std=c++17 -o build/push_relabel src/push_relabel.cpp")
    stats = collections.Counter(); shrink = collections.Counter(); fails = []
    for name, g, s, t in edge_cases():
        ok, info = check(name, g, s, t); stats["крайние случаи"] += 1
        if not ok: fails.append(info)
    for i in range(N_SMALL):
        gen = GENS[i % len(GENS)]
        g, s, t = g_noise(gen) if rnd.random() < .3 else gen()
        ok, info = check(gen.__name__, g, s, t)
        stats[gen.__name__] += 1; shrink[gen.__name__] += info["n"] - info["n_after"]
        if not ok: fails.append(info); print("FAIL", info); print(open(SRC).read()); break
    for i in range(24):                       # средние графы: десятки кусков между общими s и t
        gen = GENS[i % len(GENS)]
        parts = [gen() for _ in range(rnd.randint(20, 60))]
        g = G(); s, t = g.v(), g.v()
        for pg, ps, pt in parts:
            off = g.n; g.n += pg.n
            rename = lambda x: s if x == ps else t if x == pt else x + off
            for (u, w), c in pg.e.items(): g.add(rename(u), rename(w), c)
        ok, info = check("средний/" + gen.__name__, g, s, t); stats["средние (n в сотни–тысячи)"] += 1
        if not ok: fails.append(info); print("FAIL", info["name"], info["flows"]); break
    for name, g, s, t, want in overflow_cases():
        ok, info = check(name, g, s, t, want); stats["переполнение int32"] += 1
        if not ok: fails.append(info); print("FAIL", name, info["flows"])

    print(f"конфигураций на граф: {len(CONF)}; проверено графов: {sum(stats.values())}")
    for k, v in stats.items():
        print(f"  {k:28} {v:5}" + (f"   (в среднем сжато вершин: {shrink[k] / v:.1f})" if k in shrink else ""))
    print("расхождений:", len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
