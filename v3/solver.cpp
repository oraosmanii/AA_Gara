// Street Cleaning - zgjidhje deterministe (pa randomness) ne kohe polinomiale.
//
// Ideja:
//  1. Cdo rruge (M ose O) i caktohet tipit me te vogel te automjetit qe e pastron
//     pa humbje uji: R=10 -> S, R=20 -> M, R=30 -> L. Keshtu humbja e ujit = 0.
//  2. Per cdo tip automjeti ndertohen rruget me "path scanning" lakmitar:
//     nga nyja aktuale gjejme me Dijkstra rrugen me te afert te papastruar te tipit,
//     shkojme aty, e pastrojme, vazhdojme. Para cdo hapi kontrollojme se
//     automjeti mund te kthehet ne depo brenda kohes T (distanca me Dijkstra te kundert).
//  3. Rruget qe nje tip nuk i arrin (mungese kohe) i kalojne tipit me te madh:
//     te detyrueshmet gjithmone, opsionalet vetem nese rrit pikesh (alpha).
//
// Kompleksiteti: per cdo rruge te pastruar bejme nje Dijkstra O((N+M) log N),
// pra gjithsej O(M (N+M) log N) - polinomial. Nuk ka asnje element te rastit;
// barazimet zgjidhen me indeksin me te vogel.
//
// Perdorimi: ./solver input.txt output.txt

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <queue>
#include <string>
#include <fstream>
#include <sstream>
#include <iostream>
#include <algorithm>
#include <functional>

using namespace std;
typedef long long ll;
const ll INF = (ll)4e18;

struct Street { int a, b, d, c, len, req; char cat; };
struct Arc { int to, street; };

int N, M, C, S;
ll T;
double alpha;
long long dijkstraRuns = 0, heapPops = 0;   // matje: kontrolli i kufirit polinomial
vector<Street> st;
vector<char> fleet;
// grafi i drejtuar (CSR): harqet dalese dhe hyrese
vector<int> outStart, inStart;
vector<Arc> outArc, inArc;   // inArc[k].to = nyja e fillimit te harkut

int capOf(char t) { return t == 'S' ? 10 : (t == 'M' ? 20 : 30); }
int classOfCap(int cap) { return cap / 10 - 1; }      // 10->0, 20->1, 30->2
const char TYPE_NAME[3] = {'S', 'M', 'L'};

void buildGraph() {
    vector<int> outDeg(N, 0), inDeg(N, 0);
    for (auto &s : st) {
        outDeg[s.a]++; inDeg[s.b]++;
        if (s.d == 2) { outDeg[s.b]++; inDeg[s.a]++; }
    }
    outStart.assign(N + 1, 0); inStart.assign(N + 1, 0);
    for (int v = 0; v < N; v++) { outStart[v + 1] = outStart[v] + outDeg[v]; inStart[v + 1] = inStart[v] + inDeg[v]; }
    outArc.resize(outStart[N]); inArc.resize(inStart[N]);
    vector<int> po(outStart.begin(), outStart.end() - 1), pi(inStart.begin(), inStart.end() - 1);
    for (int j = 0; j < M; j++) {
        auto &s = st[j];
        outArc[po[s.a]++] = {s.b, j}; inArc[pi[s.b]++] = {s.a, j};
        if (s.d == 2) { outArc[po[s.b]++] = {s.a, j}; inArc[pi[s.a]++] = {s.b, j}; }
    }
}

// Dijkstra i plote nga burimi (reverse=true: distanca deri te burimi)
void dijkstraFull(int src, bool reverse, vector<ll> &dist, vector<int> &viaStreet, vector<int> &viaNode) {
    dist.assign(N, INF); viaStreet.assign(N, -1); viaNode.assign(N, -1);
    priority_queue<pair<ll, int>, vector<pair<ll, int>>, greater<pair<ll, int>>> pq;
    dist[src] = 0; pq.push({0, src}); dijkstraRuns++;
    const vector<int> &start = reverse ? inStart : outStart;
    const vector<Arc> &arcs = reverse ? inArc : outArc;
    while (!pq.empty()) {
        auto [d, u] = pq.top(); pq.pop();
        if (d != dist[u]) continue;
        heapPops++;
        for (int k = start[u]; k < start[u + 1]; k++) {
            int v = arcs[k].to; ll nd = d + st[arcs[k].street].c;
            if (nd < dist[v]) { dist[v] = nd; viaStreet[v] = arcs[k].street; viaNode[v] = u; pq.push({nd, v}); }
        }
    }
}

// te dhenat globale te zgjidhjes
vector<ll> distToDepot, distFromDepot;
vector<int> homeStreet, homeNext;       // hapi i radhes drejt depos (nga Dijkstra i kundert)
vector<int> cleanedBy;                  // automjeti qe e pastroi rrugen, -1 = e papastruar
vector<int> assignedClass;              // klasa (0,1,2) qe duhet ta pastroje rrugen, -1 = asnje
vector<vector<int>> routeNodes, routeClean;
vector<ll> routeTime;

// numri i harqeve dalese nga v qe jane te papastruara dhe i takojne klases k
vector<int> pendingOut;
int pendingTotal = 0;                   // rruge te papastruara te klases aktuale

bool isPending(int street, int k) { return cleanedBy[street] < 0 && assignedClass[street] == k; }

void markCleaned(int street, int veh, int k) {
    cleanedBy[street] = veh;
    pendingTotal--;
    const Street &s = st[street];
    // ul numruesit per nyjet nga te cilat rruga mund te fillohet
    pendingOut[s.a]--;
    if (s.d == 2) pendingOut[s.b]--;
    (void)k;
}

void recountPending(int k) {
    pendingOut.assign(N, 0);
    pendingTotal = 0;
    for (int j = 0; j < M; j++) if (isPending(j, k)) {
        pendingTotal++;
        pendingOut[st[j].a]++;
        if (st[j].d == 2) pendingOut[st[j].b]++;
    }
}

// shtyp nje hark ne rrugen e automjetit; pastron rrugen nese i takon klases dhe s'eshte pastruar
void step(int veh, int k, int street, int to) {
    routeNodes[veh].push_back(to);
    routeTime[veh] += st[street].c;
    if (isPending(street, k)) { markCleaned(street, veh, k); routeClean[veh].push_back(street); }
}

// strukturat per Dijkstra me ndalim te hershem (rinisen vetem nyjet e prekura)
vector<ll> ld; vector<int> lps, lpn; vector<int> touched;

// Nderton rrugen e nje automjeti te klases k. Kthen numrin e rrugeve te pastruara.
int buildRoute(int veh, int k) {
    int cur = S;
    routeNodes[veh].assign(1, S);
    routeTime[veh] = 0;
    int cleanedHere = 0;
    while (pendingTotal > 0) {   // pa pune te mbetur nuk kerkojme fare
        // Dijkstra nga cur; ndalojme te nyja e pare qe ka hark te papastruar te zbatueshem
        for (int v : touched) { ld[v] = INF; lps[v] = -1; lpn[v] = -1; }
        touched.clear();
        priority_queue<pair<ll, int>, vector<pair<ll, int>>, greater<pair<ll, int>>> pq;
        ld[cur] = 0; touched.push_back(cur); pq.push({0, cur}); dijkstraRuns++;
        int bestNode = -1, bestStreet = -1, bestTo = -1;
        ll t0 = routeTime[veh];
        while (!pq.empty()) {
            auto [d, u] = pq.top(); pq.pop();
            if (d != ld[u]) continue;
            heapPops++;
            if (t0 + d > T) break;                 // me larg nuk ka kuptim
            if (pendingOut[u] > 0) {
                // zgjedhim harkun: ai qe con ne nyje me me shume pune te mbetur, pastaj indeksi me i vogel
                int bestScore = -1;
                for (int q = outStart[u]; q < outStart[u + 1]; q++) {
                    int j = outArc[q].street, v = outArc[q].to;
                    if (!isPending(j, k)) continue;
                    if (t0 + d + st[j].c + distToDepot[v] > T) continue;
                    int sc = pendingOut[v];
                    if (sc > bestScore || (sc == bestScore && j < bestStreet)) { bestScore = sc; bestStreet = j; bestTo = v; }
                }
                if (bestStreet >= 0) { bestNode = u; break; }
            }
            for (int q = outStart[u]; q < outStart[u + 1]; q++) {
                int v = outArc[q].to; ll nd = d + st[outArc[q].street].c;
                if (nd < ld[v]) {
                    if (ld[v] == INF) touched.push_back(v);
                    ld[v] = nd; lps[v] = outArc[q].street; lpn[v] = u; pq.push({nd, v});
                }
            }
        }
        if (bestNode < 0) break;
        // rindertojme shtegun cur -> bestNode dhe e ndjekim
        vector<pair<int, int>> path;   // (street, to)
        for (int v = bestNode; v != cur; v = lpn[v]) path.push_back({lps[v], v});
        reverse(path.begin(), path.end());
        int before = (int)routeClean[veh].size();
        for (auto &p : path) step(veh, k, p.first, p.second);
        step(veh, k, bestStreet, bestTo);
        cleanedHere += (int)routeClean[veh].size() - before;
        cur = bestTo;
    }
    // kthimi ne depo me shtegun me te shkurter
    while (cur != S) {
        int j = homeStreet[cur], nx = homeNext[cur];
        int before = (int)routeClean[veh].size();
        step(veh, k, j, nx);
        cleanedHere += (int)routeClean[veh].size() - before;
        cur = nx;
    }
    if (routeNodes[veh].size() == 1) routeTime[veh] = 0;
    return cleanedHere;
}

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "Perdorimi: %s input.txt output.txt\n", argv[0]); return 1; }
    FILE *f = fopen(argv[1], "r");
    if (!f) { perror(argv[1]); return 1; }
    if (fscanf(f, "%d %d %lld %d %d %lf", &N, &M, &T, &C, &S, &alpha) != 6) { fprintf(stderr, "kreu i gabuar\n"); return 1; }
    st.resize(M);
    for (int j = 0; j < M; j++) {
        char cat[4];
        if (fscanf(f, "%d %d %d %d %d %3s %d", &st[j].a, &st[j].b, &st[j].d, &st[j].c, &st[j].len, cat, &st[j].req) != 7) { fprintf(stderr, "rruga %d e gabuar\n", j); return 1; }
        st[j].cat = cat[0];
    }
    for (int i = 0; i < C; i++) { char t[4]; if (fscanf(f, "%3s", t) != 1) { fprintf(stderr, "flota e gabuar\n"); return 1; } fleet.push_back(t[0]); }
    fclose(f);

    buildGraph();
    vector<int> tmpS, tmpN;
    dijkstraFull(S, false, distFromDepot, tmpS, tmpN);
    dijkstraFull(S, true, distToDepot, homeStreet, homeNext);   // homeNext[v] = nyja pas v drejt depos

    // vlerat per normalizim
    double Lmax = 0, Wmax = 0;
    for (auto &s : st) if (s.cat != 'C') { Lmax += s.len; Wmax += (30.0 - s.req) * s.len / 1000.0; }

    // a mund te pastrohet rruga fare (shko - pastro - kthehu brenda T)?
    auto reachable = [&](int j) {
        const Street &s = st[j];
        auto ok = [&](int u, int v) { return distFromDepot[u] < INF && distToDepot[v] < INF && distFromDepot[u] + s.c + distToDepot[v] <= T; };
        return ok(s.a, s.b) || (s.d == 2 && ok(s.b, s.a));
    };
    int unreachM = 0, unreachO = 0;
    cleanedBy.assign(M, -1); assignedClass.assign(M, -1);
    for (int j = 0; j < M; j++) {
        if (st[j].cat == 'C') continue;
        if (!reachable(j)) { (st[j].cat == 'M' ? unreachM : unreachO)++; continue; }
        assignedClass[j] = classOfCap(st[j].req);
    }

    routeNodes.assign(C, vector<int>(1, S)); routeClean.assign(C, vector<int>()); routeTime.assign(C, 0);
    ld.assign(N, INF); lps.assign(N, -1); lpn.assign(N, -1);

    // klasat ne rend S, M, L; mbetjet i kalojne klases tjeter
    for (int k = 0; k < 3; k++) {
        recountPending(k);
        for (int veh = 0; veh < C; veh++) {
            if (classOfCap(capOf(fleet[veh])) != k) continue;
            if (pendingTotal == 0) break;    // automjetet e tjera te klases mbeten ne depo
            int done = buildRoute(veh, k);
            if (done == 0) { routeNodes[veh].assign(1, S); routeClean[veh].clear(); routeTime[veh] = 0; }
        }
        if (k == 2) break;
        // rruget e mbetura te klases k: kalojne te k+1 nese ia vlen
        int moved = 0, dropped = 0;
        for (int j = 0; j < M; j++) {
            if (!isPending(j, k)) continue;
            double km = st[j].len / 1000.0;
            // humbja e vertete me automjetin e klases k+1: (kapaciteti - kerkesa) L/km
            double wasteRate = (10.0 * (k + 2)) - st[j].req;
            double gain = alpha * st[j].len / Lmax - (1 - alpha) * wasteRate * km / Wmax;
            if (st[j].cat == 'M' || gain > 0) { assignedClass[j] = k + 1; moved++; }
            else { assignedClass[j] = -1; dropped++; }
        }
        fprintf(stderr, "klasa %c: %d rruge te mbetura kaluan te %c, %d u lane\n", TYPE_NAME[k], moved, TYPE_NAME[k + 1], dropped);
    }

    // raporti
    double cleanedLen = 0, waste = 0; int missingM = 0, missingO = 0;
    for (int j = 0; j < M; j++) {
        if (st[j].cat == 'C') continue;
        if (cleanedBy[j] >= 0) { cleanedLen += st[j].len; waste += (capOf(fleet[cleanedBy[j]]) - st[j].req) * st[j].len / 1000.0; }
        else (st[j].cat == 'M' ? missingM : missingO)++;
    }
    ll maxTime = 0; int used = 0;
    for (int v = 0; v < C; v++) { maxTime = max(maxTime, routeTime[v]); if (routeNodes[v].size() > 1) used++; }
    double cov = cleanedLen / Lmax, eff = 1 - waste / Wmax;
    fprintf(stderr, "rruge te paarritshme: M=%d O=%d\n", unreachM, unreachO);
    fprintf(stderr, "te papastruara: M=%d O=%d\n", missingM, missingO);
    fprintf(stderr, "automjete te perdorura: %d/%d, koha max %lld / %lld\n", used, C, maxTime, T);
    // Kufiri teorik: 2 Dijkstra fillestare + per cdo klase (3) me se shumti
    // M kerkime te suksesshme (secila pastron >= 1 rruge) + 1 e pasuksesshme per automjet.
    long long bound = 2 + 3LL * M + C;
    fprintf(stderr, "Dijkstra: %lld ekzekutime (kufiri 2+3M+C = %lld), %lld nyje te nxjerra (kufiri %lld x N = %lld)\n",
            dijkstraRuns, bound, heapPops, bound, bound * N);
    fprintf(stderr, "Coverage=%.6f Efficiency=%.6f Score=%.6f\n", cov, eff, alpha * cov + (1 - alpha) * eff);

    // shkrimi i zgjidhjes
    FILE *o = fopen(argv[2], "w");
    if (!o) { perror(argv[2]); return 1; }
    fprintf(o, "%d\n", C);
    for (int v = 0; v < C; v++) {
        fprintf(o, "%d\n", (int)routeNodes[v].size() - 1);
        for (size_t i = 0; i < routeNodes[v].size(); i++) fprintf(o, i ? " %d" : "%d", routeNodes[v][i]);
        fprintf(o, "\n");
        for (size_t i = 0; i < routeClean[v].size(); i++) fprintf(o, i ? " %d" : "%d", routeClean[v][i]);
        fprintf(o, "\n");
    }
    fclose(o);
    return missingM ? 2 : 0;
}
