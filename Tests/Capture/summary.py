"""Summarize benchmark.py CSVs. CPU percentages use one logical core as 100%."""
import sys

import numpy as np

for filename in sys.argv[1:]:
    print(filename)
    data = np.genfromtxt(filename, names=True, dtype=None, delimiter=",", encoding="utf-8", ndmin=1)
    for mode in np.unique(data["mode"]):
        rows = data[data["mode"] == mode]
        blocks = rows[rows["frame"] == 0]
        seconds = blocks["seconds"].sum()
        pct = np.percentile(rows["ms"], [50, 95, 99, 100])
        print(mode, len(rows), "received", rows["received"].sum(), "nonblank", (rows["std"] > 10).sum(),
              "changed", rows["changed"].sum(), "/", len(rows) - len(blocks),
              "p50/95/99/max", np.round(pct, 2),
              "req/s", round(len(rows) / seconds, 2),
              "CPU game", np.round(blocks["game_cpu"], 1), "peer", np.round(blocks["peer_cpu"], 1))
