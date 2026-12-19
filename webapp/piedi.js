"use strict";
/* Grafo delle strade percorribili a piedi (PEDONI, da pedoni.js, generato da script/genera_rete.py):
   aggancio di un punto alla strada più vicina e cammini minimi limitati a una distanza massima. */
const Piedi = (() => {
  const KX = 111320 * Math.cos(41.1 * Math.PI / 180), KY = 110950;
  const AGGANCIO_MAX = 300;                       // m: oltre, il punto è considerato fuori dalla rete stradale

  // nodi: coordinate codificate come differenze successive di gradi * 1e5
  const n = PEDONI.lat.length;
  const LAT = new Float64Array(n), LON = new Float64Array(n);
  for (let i = 0, la = 0, lo = 0; i < n; i++) {
    la += PEDONI.lat[i]; lo += PEDONI.lon[i];
    LAT[i] = la / 1e5; LON[i] = lo / 1e5;
  }
  const metri = (i, j) => Math.hypot((LAT[i] - LAT[j]) * KY, (LON[i] - LON[j]) * KX);

  // archi non orientati in forma compressa (CSR): vicini di u in VIC[INIZIO[u] .. INIZIO[u+1])
  const m = PEDONI.du.length;
  const U = new Int32Array(m), V = new Int32Array(m);
  for (let k = 0, u = 0; k < m; k++) { u += PEDONI.du[k]; U[k] = u; V[k] = u + PEDONI.dv[k]; }
  const INIZIO = new Int32Array(n + 1);
  for (let k = 0; k < m; k++) { INIZIO[U[k] + 1]++; INIZIO[V[k] + 1]++; }
  for (let i = 0; i < n; i++) INIZIO[i + 1] += INIZIO[i];
  const VIC = new Int32Array(2 * m), LUN = new Float32Array(2 * m), riemp = INIZIO.slice(0, n);
  for (let k = 0; k < m; k++) {
    const d = metri(U[k], V[k]);
    VIC[riemp[U[k]]] = V[k]; LUN[riemp[U[k]]++] = d;
    VIC[riemp[V[k]]] = U[k]; LUN[riemp[V[k]]++] = d;
  }

  // griglia per trovare il nodo più vicino a un punto
  const CELLA = 0.002;                            // gradi: ~220 m in latitudine, ~170 m in longitudine
  const chiave = (ci, cj) => ci * 100000 + cj;
  const griglia = new Map();
  for (let i = 0; i < n; i++) {
    const k = chiave(Math.floor(LAT[i] / CELLA), Math.floor(LON[i] / CELLA));
    if (!griglia.has(k)) griglia.set(k, []);
    griglia.get(k).push(i);
  }
  function aggancia([lat, lon]) {
    const ci = Math.floor(lat / CELLA), cj = Math.floor(lon / CELLA);
    let migliore = null, dm = AGGANCIO_MAX;
    for (let di = -2; di <= 2; di++) for (let dj = -2; dj <= 2; dj++) {
      for (const i of griglia.get(chiave(ci + di, cj + dj)) || []) {
        const d = Math.hypot((LAT[i] - lat) * KY, (LON[i] - lon) * KX);
        if (d < dm) { dm = d; migliore = i; }
      }
    }
    return migliore === null ? null : { n: migliore, d: dm };
  }

  // Dijkstra da un nodo (con distanza iniziale d0) fino a `limite` metri; array riusati fra le chiamate
  const DIST = new Float64Array(n).fill(Infinity), PREC = new Int32Array(n).fill(-1);
  const hN = new Int32Array(2 * m + 1), hD = new Float64Array(2 * m + 1);
  function esplora(sorgente, d0, limite, visita) {
    const toccati = [sorgente];
    DIST[sorgente] = d0; PREC[sorgente] = -1;
    let h = 0;
    const push = (x, d) => {
      let i = h++;
      while (i > 0) { const p = (i - 1) >> 1; if (hD[p] <= d) break; hN[i] = hN[p]; hD[i] = hD[p]; i = p; }
      hN[i] = x; hD[i] = d;
    };
    const pop = () => {
      const x = hN[0], xn = hN[--h], xd = hD[h];
      let i = 0;
      for (;;) {
        let c = 2 * i + 1;
        if (c >= h) break;
        if (c + 1 < h && hD[c + 1] < hD[c]) c++;
        if (hD[c] >= xd) break;
        hN[i] = hN[c]; hD[i] = hD[c]; i = c;
      }
      hN[i] = xn; hD[i] = xd;
      return x;
    };
    push(sorgente, d0);
    while (h) {
      const dx = hD[0], x = pop();
      if (dx > DIST[x]) continue;
      visita(x, dx, PREC[x]);
      for (let k = INIZIO[x]; k < INIZIO[x + 1]; k++) {
        const y = VIC[k], dy = dx + LUN[k];
        if (dy < DIST[y] && dy <= limite) {
          if (DIST[y] === Infinity) toccati.push(y);
          DIST[y] = dy; PREC[y] = x; push(y, dy);
        }
      }
    }
    for (const x of toccati) { DIST[x] = Infinity; PREC[x] = -1; }
  }

  // albero dei cammini minimi da un nodo: distanze e predecessori dei nodi raggiunti
  function albero(sorgente, d0, limite) {
    const d = new Map(), p = new Map();
    esplora(sorgente, d0, limite, (x, dx, px) => { d.set(x, dx); p.set(x, px); });
    return { d, p };
  }

  // cammino nell'albero dal nodo x fino alla sorgente, come [lat, lon]
  function versoSorgente(T, x) {
    const out = [];
    for (; x !== -1 && x !== undefined; x = T.p.get(x)) out.push([LAT[x], LON[x]]);
    return out;
  }

  return { aggancia, esplora, albero, versoSorgente, pos: i => [LAT[i], LON[i]] };
})();
