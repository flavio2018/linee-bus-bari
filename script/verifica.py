"""Disegna ogni linea sopra le strade OSM per il controllo visivo (verifica/*.png)."""
import json, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pyproj import Transformer
from config import OSM_UTM, GEOJSON, VERIFICA

tr = Transformer.from_crs(4326, 32633, always_xy=True)
O = np.load(OSM_UTM)
g = json.load(open(GEOJSON))
ids = sorted({f["properties"]["id"] for f in g["features"]}, key=lambda s: (s[0].isdigit(), s))
GRIGLIE = {"brt_1xx_2xx.png": ids[:12], "2xx_3xx_4xx.png": ids[12:24], "5xx_9xx.png": ids[24:]}

def griglia(nome, sel):
    cols = min(len(sel), 4); rows = (len(sel) + cols - 1) // cols
    fig, axs = plt.subplots(rows, cols, figsize=(5 * cols, 5 * rows), dpi=80, squeeze=False)
    for ax, i in zip(axs.flat, sel):
        pts = []
        for f in g["features"]:
            if f["properties"]["id"] != i:
                continue
            if f["geometry"]["type"] == "MultiLineString":
                for l in f["geometry"]["coordinates"]:
                    x, y = tr.transform(*np.array(l).T)
                    ax.plot(x, y, color=f["properties"]["colore"], lw=1.5); pts += list(zip(x, y))
            else:
                x, y = tr.transform(*f["geometry"]["coordinates"])
                ax.plot(x, y, "o", mfc="w", mec="k", ms=3, mew=.6)
        P = np.array(pts); x0, y0 = P.min(0) - 150; x1, y1 = P.max(0) + 150
        m = (O[:, 0] > x0) & (O[:, 0] < x1) & (O[:, 1] > y0) & (O[:, 1] < y1)
        ax.plot(O[m, 0], O[m, 1], ",", color="0.6", zorder=0)
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal")
        ax.set_xticks([]); ax.set_yticks([]); ax.set_title(i)
    for ax in list(axs.flat)[len(sel):]:
        ax.axis("off")
    fig.tight_layout(); fig.savefig(VERIFICA / nome); plt.close(fig)
    print("scritta", nome)

for nome, sel in GRIGLIE.items():
    griglia(nome, sel)
