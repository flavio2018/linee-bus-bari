"""Georeferenzia la pagina panoramica "La Rete" confrontando il suo stradario vettoriale con le strade OSM.

Tutte le pagine "La Rete" hanno la stessa inquadratura, quindi la trasformazione vale per tutte.
"""
import numpy as np, pymupdf as fitz
from scipy import ndimage, signal
from scipy.spatial import cKDTree
from config import PDF1, OSM_UTM, M_PANORAMICA
from comune import dens

PAGINA = 9           # prima pagina "La Rete" della parte 1
STRADE = (0.8, 0.8, 0.8)
RES = 10.0

def raster(pts, x0, y0, nx, ny):
    im = np.zeros((ny, nx), np.float32)
    i = ((pts[:, 0] - x0) / RES).astype(int); j = ((pts[:, 1] - y0) / RES).astype(int)
    ok = (i >= 0) & (i < nx) & (j >= 0) & (j < ny)
    np.add.at(im, (j[ok], i[ok]), 1)
    return np.minimum(im, 1)

def main():
    O = np.load(OSM_UTM)
    p = fitz.open(PDF1)[PAGINA - 1]
    P, barra = [], None
    for d in p.get_drawings():
        c = tuple(round(v, 2) for v in d["color"]) if d["color"] else None
        linee = [((it[1].x, it[1].y), (it[2].x, it[2].y)) for it in d["items"] if it[0] == "l"]
        if c == (0.0, 0.0, 0.0) and linee:
            xs = [x for a, b in linee for x in (a[0], b[0])]
            barra = max(xs) - min(xs)
        if c == STRADE:
            P += [dens([a, b], 0.1) for a, b in linee]
    s0 = 5000 / barra                      # scala grafica: 5.000 m
    P = np.vstack(P)
    P = P[(P[:, 0] > 15) & (P[:, 0] < 580) & (P[:, 1] > 15) & (P[:, 1] < 392)]
    print("scala grafica m/pt", round(s0, 3), "punti stradario", len(P))

    # 1) ricerca grossolana di scala e traslazione per correlazione
    x0, y0 = O.min(0); x1, y1 = O.max(0)
    nx = int((x1 - x0) / RES) + 1; ny = int((y1 - y0) / RES) + 1
    A = ndimage.gaussian_filter(raster(O, x0, y0, nx, ny), 1.5)
    best = None
    for s in s0 * np.linspace(0.85, 1.15, 31):
        Q = np.c_[P[:, 0] * s, -P[:, 1] * s]; q0 = Q.min(0); Qn = Q - q0; mx, my = Qn.max(0)
        B = ndimage.gaussian_filter(raster(Qn, 0, 0, int(mx / RES) + 1, int(my / RES) + 1), 1.5)
        C = signal.fftconvolve(A, B[::-1, ::-1], mode="full"); k = np.unravel_index(np.argmax(C), C.shape)
        sc = C[k] / np.sqrt((A ** 2).sum() * (B ** 2).sum())
        if best is None or sc > best[0]:
            dj = k[0] - (B.shape[0] - 1); di = k[1] - (B.shape[1] - 1)
            best = (sc, s, x0 + di * RES - q0[0], y0 + dj * RES - q0[1])
    sc, s, tx, ty = best
    print("correlazione", round(float(sc), 3), "scala", round(s, 3))

    # 2) affinamento: trasformazione affine con ICP sulle strade OSM
    M = np.array([[s, 0, tx], [0, -s, ty]])
    kd = cKDTree(O); sub = P[::3]
    for it in range(30):
        E = sub @ M[:, :2].T + M[:, 2]
        d, idx = kd.query(E)
        thr = max(8, np.percentile(d, 60)) if it < 10 else 8
        m = d < thr
        M = np.linalg.lstsq(np.c_[sub[m], np.ones(m.sum())], O[idx[m]], rcond=None)[0].T
    print("scarto mediano dalle strade OSM (m)", round(float(np.median(d)), 2))
    np.save(M_PANORAMICA, M)

if __name__ == "__main__":
    main()
