// Push-relabel (Goldberg–Tarjan) для величины максимального потока + эвристики.
//
//   push_relabel <graph.txt> [--gr] [--gap] [--hl] [--contract] [--timeout-ms N]
//
//   без флагов   — базовая версия: активные вершины обрабатываются в порядке FIFO
//                  («произвольный» порядок), discharge с current arc;
//   --hl         — highest label: всегда берём активную вершину с максимальной высотой;
//   --gap        — gap relabeling: опустел уровень k  =>  все вершины k < h < V поднимаются на V;
//   --gr         — global relabeling: обратный BFS от t по остаточной сети
//                  (в начале и далее после каждых V обычных relabel);
//   --contract   — предварительное сжатие цепочек: вершина v ∉ {s,t} ровно с одним входящим
//                  ребром u->v и одним исходящим v->w (u != w) заменяется ребром u->w
//                  ёмкости min; если u->w уже есть, ёмкости складываются. Повторяем до упора.
//
// Нужна только величина потока, поэтому вершины с h >= V больше не обрабатываются
// (их избыток всё равно ушёл бы обратно в s). Ответ — exc(t).
//
// Печатает одну JSON-строку: flow, pushes (все, включая насыщение рёбер из s),
// relabels (только обычные), global_relabels, gaps, time_ms (сжатие + push-relabel, без
// чтения файла и построения CSR), contract_ms, n_after, m_after, timed_out.

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

using namespace std;
using i64 = long long;
using Clock = chrono::steady_clock;

// ---------------------------------------------------------------- чтение графа
struct Reader {
    vector<char> buf; size_t pos = 0;
    explicit Reader(const char* path) {
        FILE* f = fopen(path, "rb");
        if (!f) { fprintf(stderr, "cannot open %s\n", path); exit(2); }
        fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
        buf.resize(sz + 1);
        size_t got = fread(buf.data(), 1, sz, f); buf[got] = 0; fclose(f);
    }
    i64 next() {
        while (buf[pos] && (buf[pos] < '0' || buf[pos] > '9') && buf[pos] != '-') pos++;
        bool neg = false; if (buf[pos] == '-') { neg = true; pos++; }
        i64 x = 0; while (buf[pos] >= '0' && buf[pos] <= '9') x = x * 10 + (buf[pos++] - '0');
        return neg ? -x : x;
    }
};

struct Graph {
    int n, s, t;
    vector<int> eu, ev; vector<i64> ec;
};

// ---------------------------------------------------------------- сжатие цепочек
// Вершина с одним входом и одним выходом пропускает ровно столько, сколько в неё втекло,
// и не больше min(c1, c2): пара рёбер u->v->w эквивалентна одному ребру u->w ёмкости min.
// Ёмкости после склейки параллельных рёбер могут превысить 2^31, поэтому всё в int64.
void contractChains(Graph& g) {          // меняет граф на месте
    int n = g.n, m = (int)g.eu.size();
    vector<int> indeg(n, 0), outdeg(n, 0);
    for (int i = 0; i < m; i++) { outdeg[g.eu[i]]++; indeg[g.ev[i]]++; }
    vector<int> stack;
    for (int v = 0; v < n; v++)
        if (v != g.s && v != g.t && indeg[v] == 1 && outdeg[v] == 1) stack.push_back(v);
    if (stack.empty()) return;                    // нечего сжимать: O(V + E) и выходим

    struct E { int u, w; i64 c; bool alive; };
    vector<E> es; es.reserve(m + stack.size());
    unordered_map<uint64_t, int> id; id.reserve(2 * (m + stack.size()));
    vector<vector<int>> inL(n), outL(n);          // списки рёбер с ленивым удалением
    auto key = [n](int u, int w) { return (uint64_t)u * (uint64_t)n + (uint64_t)w; };
    for (int i = 0; i < m; i++) {
        es.push_back({g.eu[i], g.ev[i], g.ec[i], true});
        id[key(g.eu[i], g.ev[i])] = i; outL[g.eu[i]].push_back(i); inL[g.ev[i]].push_back(i);
    }
    vector<char> removed(n, 0);
    auto liveOf = [&](vector<int>& L) { for (int e : L) if (es[e].alive) return e; return -1; };
    while (!stack.empty()) {
        int v = stack.back(); stack.pop_back();
        if (removed[v] || v == g.s || v == g.t || indeg[v] != 1 || outdeg[v] != 1) continue;
        int e1 = liveOf(inL[v]), e2 = liveOf(outL[v]);
        int u = es[e1].u, w = es[e2].w;
        if (u == w) continue;                     // 2-цикл u -> v -> u: не сжимаем
        i64 c = es[e1].c < es[e2].c ? es[e1].c : es[e2].c;
        es[e1].alive = es[e2].alive = false;
        id.erase(key(u, v)); id.erase(key(v, w));
        removed[v] = 1; inL[v].clear(); outL[v].clear();
        outdeg[u]--; indeg[w]--;
        auto it = id.find(key(u, w));
        if (it != id.end()) es[it->second].c += c;            // параллельное ребро: складываем
        else {
            int e = (int)es.size(); es.push_back({u, w, c, true}); id[key(u, w)] = e;
            outL[u].push_back(e); inL[w].push_back(e); outdeg[u]++; indeg[w]++;
        }
        stack.push_back(u); stack.push_back(w);
    }
    // перенумерация оставшихся вершин (чтобы граница высот стала n')
    vector<int> nid(n, -1); int n2 = 0;
    for (int v = 0; v < n; v++) if (!removed[v]) nid[v] = n2++;
    Graph r; r.n = n2; r.s = nid[g.s]; r.t = nid[g.t];
    for (auto& e : es) if (e.alive) { r.eu.push_back(nid[e.u]); r.ev.push_back(nid[e.w]); r.ec.push_back(e.c); }
    g = std::move(r);
}

// ---------------------------------------------------------------- алгоритм
struct PushRelabel {
    int n, s, t;
    // CSR: дуги вершины v — [first[v], first[v+1]); rev[a] — парная обратная дуга
    vector<int> first, to, rev;
    vector<i64> rescap;               // остаточная пропускная способность
    vector<int> h, cur;
    vector<i64> ex;

    bool useGR, useGap, useHL;
    i64 pushes = 0, relabels = 0, globalRelabels = 0, gaps = 0;
    i64 relabelsSinceGR = 0;

    // FIFO
    vector<int> q; size_t qh = 0; vector<char> inQ;
    // highest label: списки активных вершин по уровням
    vector<int> aHead, aNext; int maxActive = -1;
    // gap: двусвязные списки всех вершин по уровням < n
    vector<int> lHead, lNext, lPrev; int maxLevel = 0;

    // таймаут
    Clock::time_point deadline; bool hasDeadline = false, timedOut = false; i64 tick = 0;

    PushRelabel(const Graph& g, bool gr, bool gap, bool hl)
        : n(g.n), s(g.s), t(g.t), useGR(gr), useGap(gap), useHL(hl) {
        int m = (int)g.eu.size();
        first.assign(n + 1, 0);
        for (int i = 0; i < m; i++) { first[g.eu[i] + 1]++; first[g.ev[i] + 1]++; }
        for (int v = 0; v < n; v++) first[v + 1] += first[v];
        to.resize(2 * m); rev.resize(2 * m); rescap.resize(2 * m);
        vector<int> fill(first.begin(), first.end() - 1);
        for (int i = 0; i < m; i++) {
            int a = fill[g.eu[i]]++, b = fill[g.ev[i]]++;
            to[a] = g.ev[i]; rescap[a] = g.ec[i]; rev[a] = b;
            to[b] = g.eu[i]; rescap[b] = 0;       rev[b] = a;
        }
        h.assign(n, 0); cur.assign(n, 0); ex.assign(n, 0);
        inQ.assign(n, 0);
        aHead.assign(n, -1); aNext.assign(n, -1);
        lHead.assign(n, -1); lNext.assign(n, -1); lPrev.assign(n, -1);
    }

    bool checkTime() {
        if (!hasDeadline) return false;
        if ((++tick & 0xFFFF) == 0 && Clock::now() > deadline) timedOut = true;
        return timedOut;
    }

    // ---- структуры уровней (gap)
    void levelAdd(int v) {
        int k = h[v];
        lPrev[v] = -1; lNext[v] = lHead[k];
        if (lHead[k] >= 0) lPrev[lHead[k]] = v;
        lHead[k] = v;
        if (k > maxLevel) maxLevel = k;
    }
    void levelRemove(int v) {
        int k = h[v];
        if (lPrev[v] >= 0) lNext[lPrev[v]] = lNext[v]; else lHead[k] = lNext[v];
        if (lNext[v] >= 0) lPrev[lNext[v]] = lPrev[v];
    }

    // ---- активные вершины
    void activate(int v) {               // v стала активной (ex>0, h<n, v != s,t)
        if (useHL) {
            aNext[v] = aHead[h[v]]; aHead[h[v]] = v;
            if (h[v] > maxActive) maxActive = h[v];
        } else if (!inQ[v]) {
            inQ[v] = 1; q.push_back(v);
        }
    }

    // ---- global relabeling: h = dist до t в остаточной сети, недостижимые -> n
    void globalRelabel() {
        globalRelabels++; relabelsSinceGR = 0;
        vector<int> bfs; bfs.reserve(n);
        for (int v = 0; v < n; v++) h[v] = n;
        h[t] = 0; bfs.push_back(t);
        for (size_t i = 0; i < bfs.size(); i++) {
            int v = bfs[i];
            for (int a = first[v]; a < first[v + 1]; a++) {
                int w = to[a];
                // дуга w -> v (это rev[a]) должна быть остаточной
                if (h[w] == n && w != s && rescap[rev[a]] > 0) { h[w] = h[v] + 1; bfs.push_back(w); }
            }
        }
        h[s] = n;
        rebuild();
    }

    void rebuild() {
        if (useHL) { fill(aHead.begin(), aHead.end(), -1); maxActive = -1; }
        else { q.clear(); qh = 0; fill(inQ.begin(), inQ.end(), 0); }
        if (useGap) { fill(lHead.begin(), lHead.end(), -1); maxLevel = 0; }
        for (int v = 0; v < n; v++) {
            cur[v] = first[v];
            if (h[v] < n) {
                if (useGap && v != s) levelAdd(v);
                if (v != t && ex[v] > 0) activate(v);
            }
        }
    }

    // ---- gap: уровень k опустел -> всех выше k (и ниже n) поднимаем на n
    void gap(int k) {
        gaps++;
        for (int j = k + 1; j <= maxLevel; j++) {
            for (int u = lHead[j]; u >= 0; u = lNext[u]) h[u] = n;
            lHead[j] = -1;
            if (useHL) aHead[j] = -1;    // активные с этих уровней больше не нужны
        }
        maxLevel = k - 1 < 0 ? 0 : k - 1;
        if (useHL && maxActive > k) maxActive = k;
    }

    // ---- обычный relabel вершины v (все допустимые дуги исчерпаны)
    void relabel(int v) {
        relabels++; relabelsSinceGR++;
        int old = h[v], nh = 2 * n;
        for (int a = first[v]; a < first[v + 1]; a++)
            if (rescap[a] > 0 && h[to[a]] + 1 < nh) nh = h[to[a]] + 1;
        cur[v] = first[v];
        if (useGap) {
            levelRemove(v);
            if (lHead[old] < 0) {        // уровень old опустел: gap
                h[v] = n;
                gap(old);
                return;
            }
        }
        h[v] = nh < n ? nh : n;
        if (useGap && h[v] < n) levelAdd(v);
    }

    // ---- discharge: проталкиваем избыток v, пока он есть, поднимая v при необходимости
    void discharge(int v) {
        while (ex[v] > 0 && h[v] < n) {
            if (checkTime()) return;
            int end = first[v + 1];
            int a = cur[v];
            for (; a < end; a++) {
                if (rescap[a] > 0) {
                    int w = to[a];
                    if (h[v] == h[w] + 1) {
                        i64 d = ex[v] < rescap[a] ? ex[v] : rescap[a];
                        rescap[a] -= d; rescap[rev[a]] += d;
                        bool wasIdle = ex[w] == 0;
                        ex[v] -= d; ex[w] += d; pushes++;
                        if (wasIdle && w != t && w != s && h[w] < n) activate(w);
                        if (ex[v] == 0) break;
                    }
                }
            }
            cur[v] = a < end ? a : end;
            if (ex[v] > 0) relabel(v);
            // при global relabeling высоты пересчитываются между discharge'ами
            if (useGR && relabelsSinceGR >= n) return;
        }
    }

    i64 run() {
        h[s] = n;
        // инициализация: насыщаем все дуги из s
        for (int a = first[s]; a < first[s + 1]; a++) {
            i64 c = rescap[a]; if (c == 0) continue;
            int w = to[a];
            rescap[a] = 0; rescap[rev[a]] += c; ex[w] += c; ex[s] -= c; pushes++;
        }
        if (useGR) globalRelabel(); else rebuild();

        if (useHL) {
            while (maxActive >= 0 && !timedOut) {
                int v = aHead[maxActive];
                if (v < 0) { maxActive--; continue; }
                aHead[maxActive] = aNext[v];
                if (ex[v] == 0 || h[v] != maxActive) continue;   // устаревшая запись
                discharge(v);
                if (h[v] < n && ex[v] > 0) activate(v);          // прервались ради GR
                if (useGR && relabelsSinceGR >= n) globalRelabel();
            }
        } else {
            while (qh < q.size() && !timedOut) {
                int v = q[qh++]; inQ[v] = 0;
                if (qh > (1u << 20) && qh * 2 > q.size()) { q.erase(q.begin(), q.begin() + qh); qh = 0; }
                if (ex[v] == 0 || h[v] >= n) continue;
                discharge(v);
                if (h[v] < n && ex[v] > 0) activate(v);
                if (useGR && relabelsSinceGR >= n) globalRelabel();
            }
        }
        return ex[t];
    }
};

int main(int argc, char** argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s graph.txt [--gr] [--gap] [--hl] [--contract] [--timeout-ms N]\n", argv[0]);
        return 2;
    }
    bool gr = false, gap = false, hl = false, contract = false; i64 timeoutMs = 0;
    for (int i = 2; i < argc; i++) {
        string a = argv[i];
        if (a == "--gr") gr = true;
        else if (a == "--gap") gap = true;
        else if (a == "--hl") hl = true;
        else if (a == "--contract") contract = true;
        else if (a == "--timeout-ms" && i + 1 < argc) timeoutMs = atoll(argv[++i]);
        else { fprintf(stderr, "unknown arg %s\n", a.c_str()); return 2; }
    }
    Reader rd(argv[1]);
    Graph g;
    g.n = (int)rd.next(); int m = (int)rd.next(); g.s = (int)rd.next(); g.t = (int)rd.next();
    g.eu.resize(m); g.ev.resize(m); g.ec.resize(m);
    for (int i = 0; i < m; i++) { g.eu[i] = (int)rd.next(); g.ev[i] = (int)rd.next(); g.ec[i] = rd.next(); }

    // время = сжатие (если включено) + сам push-relabel; чтение файла и построение
    // списков смежности (CSR) не входят — они одинаковы для всех конфигураций
    double contractMs = 0;
    if (contract) {
        auto c0 = Clock::now();
        contractChains(g);
        contractMs = chrono::duration<double, milli>(Clock::now() - c0).count();
    }
    PushRelabel pr(g, gr, gap, hl);
    auto t0 = Clock::now();
    if (timeoutMs > 0) {
        pr.hasDeadline = true;
        pr.deadline = t0 + chrono::milliseconds(timeoutMs) - chrono::microseconds((i64)(contractMs * 1000));
    }
    i64 flow = pr.run();
    double ms = contractMs + chrono::duration<double, milli>(Clock::now() - t0).count();

    printf("{\"flow\": %lld, \"pushes\": %lld, \"relabels\": %lld, \"global_relabels\": %lld, "
           "\"gaps\": %lld, \"time_ms\": %.3f, \"contract_ms\": %.3f, \"n_after\": %d, \"m_after\": %d, "
           "\"timed_out\": %s}\n",
           flow, pr.pushes, pr.relabels, pr.globalRelabels, pr.gaps, ms, contractMs, g.n,
           (int)g.eu.size(), pr.timedOut ? "true" : "false");
    return 0;
}
