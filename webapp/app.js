"use strict";
/* Calcolatore di percorsi sulla nuova rete BRT/TPL di Bari.
   Dati: RETE (rete.js) e il grafo pedonale (pedoni.js, via piedi.js), generati da
   script/genera_rete.py. Nessun orario: i tempi sono stime. */

// ---------- parametri ----------
const VEL = { BRT: 23000 / 60, TPL: 16000 / 60 };   // m/min (BRT: con le soste dà ~18,5 km/h commerciali, dato di progetto)
// Frequenze annunciate dal Comune: BRT ogni 6' in punta e 10' fuori punta (comunicato 08/10/2025),
// altre linee ogni 15' in punta e 30' fuori punta (comunicato 15/12/2026, fonti in come-e-fatta.html).
// Le fasce di punta (9 ore su 18) non sono pubblicate: ipotesi 7-10, 12-15, 17-20.
const FASCE_PUNTA = [[7, 10], [12, 15], [17, 20]];
const FREQ = { BRT: { punta: 6, morbida: 10 }, TPL: { punta: 15, morbida: 30 } };   // min fra due corse
const SERVIZIO = { BRT: [6, 23], TPL: [6, 24] };    // ore di inizio e fine servizio
const oraDelGiorno = min => ((min % 1440) + 1440) % 1440 / 60;
const inPunta = min => FASCE_PUNTA.some(([a, b]) => oraDelGiorno(min) >= a && oraDelGiorno(min) < b);
const inServizio = (tipo, min) => oraDelGiorno(min) >= SERVIZIO[tipo][0] && oraDelGiorno(min) < SERVIZIO[tipo][1];
// La Verde di rinforzo corre solo nelle ore di punta (comunicato del Comune, 08/10/2025).
const SOLO_PUNTA = new Set(["VERDE RINFORZO"]);
const disponibile = (v, min) => inServizio(v.tipo, min) && (!SOLO_PUNTA.has(v.nome) || inPunta(min));
const attesa = (tipo, min) => FREQ[tipo][inPunta(min) ? "punta" : "morbida"] / 2;   // attesa media: mezza frequenza
const SOSTA = 0.3;                                   // min persi a ogni fermata intermedia
const TORTUOSITA = 1.3;                              // percorso / linea d'aria, dove manca la rete stradale
const MAX_CAMBIO_PIEDI = 500;                        // m a piedi fra due fermate per un cambio
const VIEWBOX = "16.70,41.20,17.05,40.98";           // area di ricerca indirizzi

const opz = () => ({
  piedi: +document.getElementById("opt-piedi").value,
  passo: +document.getElementById("opt-passo").value,
  cambio: +document.getElementById("opt-cambi").value,
  ora: minutiDi(document.getElementById("opt-ora").value),   // minuti dalla mezzanotte
});
const minutiDi = hhmm => { const [h, m] = hhmm.split(":").map(Number); return h * 60 + m; };
const hhmm = min => { const x = Math.round(((min % 1440) + 1440) % 1440); return `${Math.floor(x / 60)}:${String(x % 60).padStart(2, "0")}`; };

// ---------- geometria ----------
const KX = 111320 * Math.cos(41.1 * Math.PI / 180), KY = 110950;
const dist = (a, b) => Math.hypot((a[0] - b[0]) * KY, (a[1] - b[1]) * KX);   // [lat,lon] -> m

// ---------- rete: varianti di linea ----------
// Le TPL hanno un senso solo (andata e ritorno sono linee distinte); le BRT sono giri
// A > B > A; solo la BLU, disegnata una volta sola, si percorre nei due sensi.
// versi[i] = direzione indicata a chi sale alla i-esima fermata.
const FERMATE = RETE.fermate;
const S = FERMATE.length;
const VAR = [];
for (const L of RETE.linee) {
  const base = { L, tipo: L.tipo, colore: L.colore, nome: L.linea };
  const capi = L.descr.split(">").map(x => x.trim());
  if (L.bidir) {
    VAR.push({ ...base, fermate: L.fermate, tratte: L.tratte, versi: L.versi });
    VAR.push({ ...base, fermate: [...L.fermate].reverse(), versi: L.versi_ritorno,
      tratte: L.tratte.map(t => ({ m: t.m, g: [...t.g].reverse() })).reverse() });
  } else {
    const tratte = [...L.tratte];
    if (L.circolare && tratte.length < L.fermate.length) {   // il giro prosegue: dall'ultima fermata alla prima
      const a = FERMATE[L.fermate[L.fermate.length - 1]].pos, b = FERMATE[L.fermate[0]].pos;
      tratte.push({ m: Math.round(dist(a, b) * TORTUOSITA), g: [a, b] });
    }
    const verso = L.dir === "circolare" ? "circolare" : capi[capi.length - 1];
    VAR.push({ ...base, fermate: L.fermate, tratte, versi: L.versi || L.fermate.map(() => verso) });
  }
}

// nodi: 0..S-1 fermate fisiche, poi una per ogni (variante, posizione), infine O e D
const BASE = [];
let N = S;
for (const v of VAR) { BASE.push(N); N += v.fermate.length; }
const O = N, D = N + 1;
const ADJ = Array.from({ length: N + 2 }, () => []);
VAR.forEach((v, vi) => {
  const n = v.fermate.length;
  v.fermate.forEach((f, i) => {
    ADJ[f].push({ to: BASE[vi] + i, k: "sali", v: vi });
    ADJ[BASE[vi] + i].push({ to: f, k: "scendi" });
  });
  v.tratte.forEach((t, i) => ADJ[BASE[vi] + i].push({ to: BASE[vi] + (i + 1) % n, k: "viaggio", v: vi, t: i }));
});
// cambi a piedi fra fermate, lungo le strade
const FN = FERMATE.map(f => Piedi.aggancia(f.pos));   // nodo stradale più vicino a ogni fermata
const FERMATE_DEL_NODO = new Map();
FN.forEach((a, i) => { if (a) FERMATE_DEL_NODO.set(a.n, [...(FERMATE_DEL_NODO.get(a.n) || []), i]); });
for (let i = 0; i < S; i++) {
  if (FN[i]) {
    Piedi.esplora(FN[i].n, FN[i].d, MAX_CAMBIO_PIEDI, (x, dx) => {
      for (const j of FERMATE_DEL_NODO.get(x) || []) {
        const d = dx + FN[j].d;
        if (j !== i && d <= MAX_CAMBIO_PIEDI) ADJ[i].push({ to: j, k: "piedi", d });
      }
    });
  } else {   // fermata lontana dalle strade note: linea d'aria
    for (let j = 0; j < S; j++) {
      const d = dist(FERMATE[i].pos, FERMATE[j].pos) * TORTUOSITA;
      if (j !== i && d <= MAX_CAMBIO_PIEDI) { ADJ[i].push({ to: j, k: "piedi", d }); ADJ[j].push({ to: i, k: "piedi", d }); }
    }
  }
}

// ---------- ricerca ----------
// t = minuti trascorsi dalla partenza quando si percorre l'arco (conta solo per l'attesa)
function tempoArco(e, o, t = 0) {
  switch (e.k) {
    case "piedi": return e.d / o.passo;
    case "sali": return attesa(VAR[e.v].tipo, o.ora + t);
    case "viaggio": return VAR[e.v].tratte[e.t].m / VEL[VAR[e.v].tipo] + SOSTA;
    default: return 0;
  }
}

// distanza a piedi da un punto (sorgente dell'albero T) a una fermata agganciata in f
const aPiedi = (T, f, p, q) => T ? (f && T.d.has(f.n) ? T.d.get(f.n) + f.d : Infinity) : dist(p, q) * TORTUOSITA;

// tutto ciò che dipende da partenza e arrivo: cammini a piedi verso e dalle fermate vicine
function contesto(a, b, o) {
  const sa = Piedi.aggancia(a), sb = Piedi.aggancia(b);
  const diretta = dist(a, b);
  const TA = sa && Piedi.albero(sa.n, sa.d, Math.max(o.piedi, Math.min(diretta * 2, 8000)));
  const TB = sb && Piedi.albero(sb.n, sb.d, o.piedi);
  const accesso = [], daD = [];
  for (let i = 0; i < S; i++) {
    const da = aPiedi(TA, FN[i], a, FERMATE[i].pos), db = aPiedi(TB, FN[i], b, FERMATE[i].pos);
    if (da <= o.piedi) accesso.push({ to: i, k: "piedi", d: da });
    if (db <= o.piedi) daD[i] = { to: D, k: "piedi", d: db };
  }
  const diretto = TA && sb && TA.d.has(sb.n) ? TA.d.get(sb.n) + sb.d : diretta * TORTUOSITA;
  return { a, b, sb, TA, TB, accesso, daD, diretto };
}

// Dijkstra su stati (nodo, già salito su un bus?): la destinazione si raggiunge solo dopo
// almeno una tratta in bus, altrimenti camminare di fermata in fermata vincerebbe e
// nasconderebbe le alternative col bus (il solo-a-piedi è calcolato a parte).
function dijkstra(ctx, o, vietate) {
  const { accesso, daD } = ctx;
  const M = N + 2;                                  // stato = nodo + M se si è già saliti
  const costo = new Float64Array(2 * M).fill(Infinity);
  const prec = new Array(2 * M);
  const heap = [[0, O]];
  costo[O] = 0;
  const archi = u => u === O ? accesso : (u < S && daD[u] ? [...ADJ[u], daD[u]] : ADJ[u]);
  while (heap.length) {
    const [c, x] = heapPop(heap);
    if (c > costo[x]) continue;
    if (x === D + M) break;
    const u = x % M, salito = x >= M;
    for (const e of archi(u)) {
      if (e.k === "sali" && (vietate.has(e.v) || !disponibile(VAR[e.v], o.ora + c))) continue;
      if (e.to === D && !salito) continue;
      const y = e.to + (salito || e.k === "sali" ? M : 0);
      // cambiare linea costa più del solo tempo: la penalità orienta verso meno cambi
      const nc = c + tempoArco(e, o, c) + (e.k === "sali" ? o.cambio : 0);
      if (nc < costo[y]) { costo[y] = nc; prec[y] = { da: u, x, e }; heapPush(heap, [nc, y]); }
    }
  }
  if (!prec[D + M]) return null;
  const archiPercorso = [];
  for (let x = D + M; x !== O; x = prec[x].x) archiPercorso.push(prec[x]);
  return componi(archiPercorso.reverse(), ctx, o, costo[D + M]);
}

function heapPush(h, x) {
  h.push(x);
  for (let i = h.length - 1; i > 0;) {
    const p = (i - 1) >> 1;
    if (h[p][0] <= h[i][0]) break;
    [h[p], h[i]] = [h[i], h[p]]; i = p;
  }
}
function heapPop(h) {
  const top = h[0], last = h.pop();
  if (h.length) {
    h[0] = last;
    for (let i = 0; ;) {
      const l = 2 * i + 1, r = l + 1;
      let m = i;
      if (l < h.length && h[l][0] < h[m][0]) m = l;
      if (r < h.length && h[r][0] < h[m][0]) m = r;
      if (m === i) break;
      [h[m], h[i]] = [h[i], h[m]]; i = m;
    }
  }
  return top;
}

const posNodo = (u, a, b) => u === O ? a : u === D ? b : FERMATE[u].pos;

// geometria di un tratto a piedi lungo le strade (linea retta dove la rete stradale manca)
function geoPiedi(c, da, to) {
  const p = u => posNodo(u, c.a, c.b);
  const daA = x => [c.a, ...Piedi.versoSorgente(c.TA, x).reverse()];
  if (da === O && to === D) return c.TA && c.sb && c.TA.d.has(c.sb.n) ? [...daA(c.sb.n), c.b] : [c.a, c.b];
  if (da === O) return c.TA && FN[to] && c.TA.d.has(FN[to].n) ? [...daA(FN[to].n), p(to)] : [c.a, p(to)];
  if (to === D) return c.TB && FN[da] && c.TB.d.has(FN[da].n) ? [p(da), ...Piedi.versoSorgente(c.TB, FN[da].n), c.b] : [p(da), c.b];
  if (FN[da] && FN[to]) {
    const T = Piedi.albero(FN[da].n, 0, MAX_CAMBIO_PIEDI);
    if (T.d.has(FN[to].n)) return [p(da), ...Piedi.versoSorgente(T, FN[to].n).reverse(), p(to)];
  }
  return [p(da), p(to)];
}

// trasforma la sequenza di archi in tratti: a piedi / in bus
function componi(passi, ctx, o, costo) {
  const tratti = [];
  let cur = null, t = 0;   // minuti trascorsi dalla partenza
  for (const { da, e } of passi) {
    const dt = tempoArco(e, o, t);
    t += dt;
    if (e.k === "piedi") {
      if (!cur || cur.tipo !== "piedi") { cur = { tipo: "piedi", m: 0, punti: [], da }; tratti.push(cur); }
      cur.m += e.d;
      cur.punti.push(...geoPiedi(ctx, da, e.to));
      cur.a = e.to;
    } else if (e.k === "sali") {
      const v = VAR[e.v];
      cur = { tipo: "bus", v: e.v, da: e.to - BASE[e.v], verso: v.versi[e.to - BASE[e.v]], fermate: [v.fermate[e.to - BASE[e.v]]], punti: [], viaggio: 0, attesa: dt, punta: inPunta(o.ora + t - dt) };
      tratti.push(cur);
    } else if (e.k === "viaggio") {
      const v = VAR[e.v], t = v.tratte[e.t];
      cur.punti.push(...t.g);
      cur.viaggio += dt;
      cur.fermate.push(v.fermate[(e.t + 1) % v.fermate.length]);
    } else if (e.k === "scendi") {
      cur = null;
    }
  }
  for (const t of tratti) t.min = t.tipo === "piedi" ? t.m / o.passo : t.attesa + t.viaggio;
  const bus = tratti.filter(t => t.tipo === "bus");
  return {
    tratti, costo, partenza: o.ora,
    min: tratti.reduce((s, t) => s + t.min, 0),
    piedi: tratti.filter(t => t.tipo === "piedi").reduce((s, t) => s + t.m, 0),
    cambi: Math.max(0, bus.length - 1),
    firma: bus.map(t => t.v).join(","),
  };
}

function soloPiedi(ctx, o) {
  const m = ctx.diretto;
  return { tratti: [{ tipo: "piedi", m, punti: geoPiedi(ctx, O, D), da: O, a: D, min: m / o.passo }],
    min: m / o.passo, costo: m / o.passo, piedi: m, cambi: 0, firma: "piedi", partenza: o.ora };
}

// la soluzione migliore più alternative ottenute vietando, una alla volta, le linee già usate
function cerca(a, b) {
  const o = opz();
  const ctx = contesto(a, b, o);
  const trovate = new Map();
  const aggiungi = r => { if (r && r.firma && !trovate.has(r.firma)) trovate.set(r.firma, r); };
  const migliore = dijkstra(ctx, o, new Set());
  aggiungi(migliore);
  if (migliore) {
    const usate = migliore.tratti.filter(t => t.tipo === "bus").map(t => t.v);
    for (const v of usate) aggiungi(dijkstra(ctx, o, new Set([v])));
    if (usate.length > 1) aggiungi(dijkstra(ctx, o, new Set(usate)));
  }
  const piedi = soloPiedi(ctx, o);
  const bus = [...trovate.values()].sort((x, y) => x.costo - y.costo).slice(0, 3)
    .filter(r => r.costo <= (migliore ? migliore.costo : 0) * 1.6 + 10);
  const tutti = [...bus];
  if (!bus.length || piedi.min <= bus[0].min * 1.5 || piedi.m < 1500) tutti.push(piedi);
  return tutti.sort((x, y) => x.costo - y.costo);
}

// ---------- mappa ----------
const mappa = L.map("mappa", { zoomControl: true });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {   // desaturate in stile.css (.sfondo-tenue)
  maxZoom: 19, attribution: "&copy; OpenStreetMap contributors", className: "sfondo-tenue",
}).addTo(mappa);
const sfondo = L.layerGroup().addTo(mappa);
for (const l of RETE.linee) L.polyline(l.geo, { color: l.colore, weight: 3, opacity: 0.35, interactive: false }).addTo(sfondo);
mappa.fitBounds(L.featureGroup(sfondo.getLayers()).getBounds(), { padding: [10, 10] });
const strato = L.layerGroup().addTo(mappa);

const icona = (lettera, colore) => L.divIcon({
  className: "", iconSize: [26, 26], iconAnchor: [13, 28],
  html: `<div class="segnaposto" style="background:${colore}"><span>${lettera}</span></div>`,
});
const punti = { a: null, b: null };
const marcatori = { a: null, b: null };

function imposta(chi, pos, testo) {
  punti[chi] = pos;
  if (!marcatori[chi]) {
    marcatori[chi] = L.marker(pos, { draggable: true, icon: icona(chi.toUpperCase(), chi === "a" ? "#2e7d32" : "#c62828") }).addTo(mappa);
    marcatori[chi].on("dragend", ev => {
      const p = ev.target.getLatLng();
      imposta(chi, [p.lat, p.lng]);
    });
  } else marcatori[chi].setLatLng(pos);
  const input = document.getElementById("in-" + chi);
  if (testo) input.value = testo;
  else { input.value = "…"; indirizzoDi(pos).then(t => {
    if (punti[chi] !== pos) return;
    input.value = t;
    if (soluzioni.length) mostra();   // il nome compare anche nella sequenza delle tappe
  }); }
  aggiornaUrl();
  calcola();
}

mappa.on("click", ev => {
  const pos = [ev.latlng.lat, ev.latlng.lng];
  const div = L.DomUtil.create("div", "pop");
  for (const [chi, testo] of [["a", "Parti da qui"], ["b", "Arriva qui"]]) {
    const btn = L.DomUtil.create("button", "", div);
    btn.textContent = testo;
    btn.onclick = () => { mappa.closePopup(); imposta(chi, pos); };
  }
  L.popup({ closeButton: false }).setLatLng(ev.latlng).setContent(div).openOn(mappa);
});

// ---------- risultati ----------
const fmt = min => {
  const m = Math.max(1, Math.round(min));
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
};
const fmtM = m => m < 1000 ? `${Math.round(m / 10) * 10} m` : `${(m / 1000).toFixed(1).replace(".", ",")} km`;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let soluzioni = [], scelta = 0;

function calcola() {
  const box = document.getElementById("risultati");
  strato.clearLayers();
  if (!punti.a || !punti.b) {
    box.innerHTML = `<div class="stato">Indica ${!punti.a ? "la partenza" : "l'arrivo"}.</div>`;
    return;
  }
  soluzioni = cerca(punti.a, punti.b);
  scelta = 0;
  mostra();
  const f = L.featureGroup(strato.getLayers());
  if (f.getLayers().length) mappa.fitBounds(f.getBounds(), { padding: [40, 40], maxZoom: 16 });
}

function mostra() {
  const box = document.getElementById("risultati");
  box.innerHTML = "";
  if (!soluzioni.some(s => s.firma !== "piedi")) {
    const o = opz();
    const tardi = !inServizio("TPL", o.ora) || !inServizio("BRT", o.ora + 60);   // bus fermi, o lo saranno a breve
    box.insertAdjacentHTML("beforeend", `<div class="stato">${tardi ? `Partendo alle ${hhmm(o.ora)} i bus non sono in servizio o terminano prima che il viaggio finisca (BRT 6–23, altre linee 6–24).`
      : `Nessuna linea utile entro ${fmtM(o.piedi)} a piedi da partenza e arrivo.`}</div>`);
  }
  soluzioni.forEach((s, i) => {
    const el = document.createElement("div");
    el.className = "opz" + (i === scelta ? " sel" : "");
    const catena = s.tratti.map(pillola).join('<span class="sep">›</span>');
    const meta = s.firma === "piedi" ? "solo a piedi" :
      `${s.cambi === 0 ? "nessun cambio" : s.cambi === 1 ? "1 cambio" : s.cambi + " cambi"} · ${fmtM(s.piedi)} a piedi`;
    el.innerHTML = `<div class="riga"><span class="durata">${fmt(s.min)}</span><span class="meta">${meta}</span></div>
      <div class="orari">${hhmm(s.partenza)} → ${hhmm(s.partenza + s.min)}</div>
      <div class="catena">${catena}</div>`;
    if (i === scelta) el.appendChild(dettaglio(s));
    el.onclick = ev => { if (ev.target.closest(".tappe")) return; scelta = i; mostra(); };
    box.appendChild(el);
  });
  disegna(soluzioni[scelta]);
}

// icone Material Design (Apache 2.0)
const svg = d => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const ICONA = {
  piedi: svg("M13.5 5.5c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zM9.8 8.9 7 23h2.1l1.8-8 2.1 2v6h2v-7.5l-2.1-2 .6-3C14.8 12 16.8 13 19 13v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 0-.5.1-.8.1L6 8.3V13h2V9.6l1.8-.7"),
  bus: svg("M4 16c0 .88.39 1.67 1 2.22V20c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1h8v1c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1.78c.61-.55 1-1.34 1-2.22V6c0-3.5-3.58-4-8-4s-8 .5-8 4v10zm3.5 1c-.83 0-1.5-.67-1.5-1.5S6.67 14 7.5 14s1.5.67 1.5 1.5S8.33 17 7.5 17zm9 0c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5zm1.5-6H6V6h12v5z"),
};
const minuti = min => `${Math.max(1, Math.round(min))}′`;

// riepilogo compatto di una tratta: icona del mezzo e tempo
function pillola(t) {
  if (t.tipo === "piedi") return `<span class="pill piedi" title="A piedi, ${fmtM(t.m)}">${ICONA.piedi}<b>${minuti(t.min)}</b></span>`;
  const v = VAR[t.v];
  return `<span class="pill bus" style="--c:${v.colore}" title="Linea ${esc(v.nome)} → ${esc(t.verso)}">${ICONA.bus}` +
    `<span class="nome">${esc(v.nome)}</span><b>${minuti(t.min)}</b></span>`;
}

// sequenza verticale: luoghi (in secondo piano) alternati a tratte (icona e tempo in evidenza)
function dettaglio(s) {
  const ol = document.createElement("ol");
  ol.className = "tappe";
  const luogo = (nome, cls = "") => `<li class="luogo ${cls}"><span class="nodo"></span><span>${nome}</span></li>`;
  const nomeIn = chi => esc(document.getElementById("in-" + chi).value || (chi === "a" ? "Partenza" : "Arrivo"));
  let html = luogo(nomeIn("a"), "capo");
  for (const t of s.tratti) {
    if (t.tipo === "piedi") {
      html += `<li class="tratta piedi"><span class="ico">${ICONA.piedi}</span><div class="corpo">
        <div class="prima"><b class="tempo">${fmt(t.min)}</b><span class="modo">a piedi</span></div>
        <div class="seconda">${fmtM(t.m)}</div></div></li>`;
      if (t.a !== D) html += luogo(esc(FERMATE[t.a].nome));
    } else {
      const v = VAR[t.v], n = t.fermate.length - 1;
      const intermedie = t.fermate.slice(1, -1).map(f => `<li>${esc(FERMATE[f].nome)}</li>`).join("");
      html += `<li class="tratta bus" style="--c:${v.colore}"><span class="ico">${ICONA.bus}</span><div class="corpo">
        <div class="prima"><b class="tempo">${fmt(t.min)}</b><span class="badge">${esc(v.nome)}</span><span class="verso">→ ${esc(t.verso)}</span></div>
        <div class="seconda">${n} ${n === 1 ? "fermata" : "fermate"} · attesa ~${Math.round(t.attesa)} min inclusa (${t.punta ? "ora di punta" : "fuori punta"})</div>
        ${intermedie ? `<details class="elenco"><summary>fermate intermedie</summary><ol>${intermedie}</ol></details>` : ""}
        </div></li>`;
      html += luogo(esc(FERMATE[t.fermate[n]].nome));
    }
  }
  html += luogo(nomeIn("b"), "capo fine");
  ol.innerHTML = html;
  return ol;
}

function disegna(s) {
  strato.clearLayers();
  if (!s) return;
  for (const t of s.tratti) {
    if (t.tipo === "piedi") {
      L.polyline(t.punti, { color: "#555", weight: 4, dashArray: "2 8", lineCap: "round" }).addTo(strato);
    } else {
      const v = VAR[t.v];
      L.polyline(t.punti, { color: "#fff", weight: 9, opacity: 0.9 }).addTo(strato);
      L.polyline(t.punti, { color: v.colore, weight: 6 }).bindTooltip(`Linea ${v.nome} → ${t.verso}`, { sticky: true }).addTo(strato);
      t.fermate.forEach((f, i) => {
        const estremo = i === 0 || i === t.fermate.length - 1;
        L.circleMarker(FERMATE[f].pos, { radius: estremo ? 6 : 3, color: v.colore, weight: 2, fillColor: "#fff", fillOpacity: 1 })
          .bindTooltip(FERMATE[f].nome, { permanent: estremo, direction: "top", offset: [0, -6] }).addTo(strato);
      });
    }
  }
}

// ---------- ricerca indirizzi (Nominatim) ----------
const NOMINATIM = "https://nominatim.openstreetmap.org";
function etichetta(r) {
  const a = r.address || {};
  const via = [a.road || a.pedestrian || a.square, a.house_number].filter(Boolean).join(" ");
  const nome = r.name && r.name !== a.road ? r.name : "";
  const zona = a.suburb || a.quarter || a.city_district || a.village || a.town || "";
  return [nome, via, zona].filter(Boolean).join(", ") || r.display_name.split(",").slice(0, 3).join(",");
}
async function indirizzoDi([lat, lon]) {
  try {
    const r = await (await fetch(`${NOMINATIM}/reverse?format=jsonv2&addressdetails=1&zoom=18&accept-language=it&lat=${lat}&lon=${lon}`)).json();
    return r && !r.error ? etichetta(r) : `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  } catch { return `${lat.toFixed(5)}, ${lon.toFixed(5)}`; }
}

for (const chi of ["a", "b"]) {
  const input = document.getElementById("in-" + chi), lista = document.getElementById("sugg-" + chi);
  let timer = null, risultati = [], attivo = -1, ultima = "";
  const scegli = r => {
    lista.innerHTML = "";
    imposta(chi, [+r.lat, +r.lon], etichetta(r));
    input.blur();
  };
  const avviso = html => {   // riga informativa in fondo alla tendina, con link alla spiegazione
    const li = document.createElement("li");
    li.className = "vuoto";
    li.innerHTML = html + " <a href=\"#perche\">Perché?</a>";
    li.onmousedown = ev => {
      ev.preventDefault();
      if (ev.target.tagName !== "A") return;
      lista.innerHTML = ""; input.blur();
      const d = document.getElementById("perche");
      d.open = true; d.scrollIntoView({ block: "nearest", behavior: "smooth" });
    };
    lista.appendChild(li);
  };
  const disegnaLista = () => {
    lista.innerHTML = "";
    if (!risultati.length && ultima) {   // nessun risultato: un suggerimento al posto della lista vuota
      avviso("Nessun risultato. Prova solo il nome della via o clicca sulla mappa.");
      return;
    }
    risultati.forEach((r, i) => {
      const li = document.createElement("li");
      li.textContent = etichetta(r);
      if (i === attivo) li.className = "attivo";
      li.onmousedown = ev => { ev.preventDefault(); scegli(r); };
      lista.appendChild(li);
    });
    // civico scritto ma assente in OSM: si trova la via, non il numero
    if (risultati.length && /\b\d+\s*[a-z]?\b/i.test(ultima) && !risultati.some(r => r.address && r.address.house_number))
      avviso("Numero civico non trovato: scegli la via e trascina il segnaposto nel punto giusto.");
  };
  const interroga = async q => {
    ultima = q;
    const url = `${NOMINATIM}/search?format=jsonv2&addressdetails=1&limit=6&accept-language=it&bounded=1&viewbox=${VIEWBOX}&q=${encodeURIComponent(q)}`;
    try {
      const r = await (await fetch(url)).json();
      if (q !== ultima) return;
      risultati = r; attivo = -1; disegnaLista();
    } catch { /* rete assente: nessun suggerimento */ }
  };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 3) { lista.innerHTML = ""; risultati = []; ultima = ""; return; }
    timer = setTimeout(() => interroga(q), 450);   // Nominatim: massimo una richiesta al secondo
  });
  input.addEventListener("keydown", ev => {
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      if (!risultati.length) return;
      ev.preventDefault();
      attivo = (attivo + (ev.key === "ArrowDown" ? 1 : -1) + risultati.length) % risultati.length;
      disegnaLista();
    } else if (ev.key === "Enter") {
      if (risultati.length) scegli(risultati[Math.max(attivo, 0)]);
      else { clearTimeout(timer); interroga(input.value.trim()).then(() => risultati[0] && scegli(risultati[0])); }
    } else if (ev.key === "Escape") lista.innerHTML = "";
  });
  input.addEventListener("focus", () => input.select());
  input.addEventListener("blur", () => setTimeout(() => (lista.innerHTML = ""), 150));
}

document.getElementById("gps").onclick = () => {
  if (!navigator.geolocation) return alert("Geolocalizzazione non disponibile in questo browser.");
  navigator.geolocation.getCurrentPosition(
    p => imposta("a", [p.coords.latitude, p.coords.longitude], "La mia posizione"),
    () => alert("Non è stato possibile ottenere la posizione."),
    { enableHighAccuracy: true, timeout: 10000 });
};
document.getElementById("scambia").onclick = () => {
  if (!punti.a && !punti.b) return;
  const ta = document.getElementById("in-a").value, tb = document.getElementById("in-b").value;
  const [pa, pb] = [punti.a, punti.b];
  for (const [chi, p, t] of [["a", pb, tb], ["b", pa, ta]]) {
    punti[chi] = p;
    document.getElementById("in-" + chi).value = p ? t : "";
    if (p) { if (marcatori[chi]) marcatori[chi].setLatLng(p); else { punti[chi] = null; imposta(chi, p, t); } }
    else if (marcatori[chi]) { mappa.removeLayer(marcatori[chi]); marcatori[chi] = null; }
  }
  aggiornaUrl();
  calcola();
};
document.getElementById("opzioni").addEventListener("change", calcola);
{   // ora di partenza: adesso, arrotondata ai 5 minuti
  const campo = document.getElementById("opt-ora");
  const adesso = new Date(), m = Math.round((adesso.getHours() * 60 + adesso.getMinutes()) / 5) * 5;
  campo.value = hhmm(m).padStart(5, "0");
  const fascia = () => {
    const x = minutiDi(campo.value);
    document.getElementById("fascia").textContent =
      !inServizio("TPL", x) ? "bus fermi" : inPunta(x) ? "ora di punta" : "fuori punta";
  };
  fascia();
  campo.addEventListener("change", () => { fascia(); calcola(); });
}

// ---------- stato nell'indirizzo della pagina (link condivisibili) ----------
function aggiornaUrl() {
  const parti = ["a", "b"].filter(chi => punti[chi]).map(chi => chi + "=" + punti[chi].map(x => x.toFixed(5)).join(","));
  history.replaceState(null, "", "#" + parti.join("&"));
  document.getElementById("come").href = "come-e-fatta.html" + location.hash;   // al ritorno si ritrova il percorso
}
{
  const p = new URLSearchParams(location.hash.slice(1));
  for (const chi of ["a", "b"]) {
    const v = (p.get(chi) || "").split(",").map(Number);
    if (v.length === 2 && v.every(Number.isFinite)) imposta(chi, v);
  }
  if (!punti.a || !punti.b) calcola();
}
