"""Funzioni geometriche condivise."""
import numpy as np

def app(M, P):
    """Applica una trasformazione 2x3 a punti Nx2."""
    return np.asarray(P) @ M[:, :2].T + M[:, 2]

def dens(pts, step):
    """Densifica una polilinea con un punto ogni `step` unità."""
    pts = np.asarray(pts, float); out = [pts[:1]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(np.hypot(*(b - a)) / step))
        out.append(a + np.linspace(0, 1, n + 1)[1:, None] * (b - a))
    return np.vstack(out)
