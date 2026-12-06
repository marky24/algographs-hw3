"""Графики по results/course.csv и results/own.csv: на каждое семейство — время / push / relabel от |V|.

    uv run --with matplotlib --with pandas python plots.py
    (или: pip install matplotlib pandas && python3 plots.py)

На графиках 10 конфигураций: 8 комбинаций GR / GAP / HL, сжатие цепочек отдельно (CT) и все
четыре эвристики вместе (CT+ALL). Остальные CT-комбинации есть в csv и в таблицах отчёта.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "plots"

# одиночные эвристики — основные цвета, пары — пунктир, ALL и CT — жирные линии
STYLE = {
    "base":   dict(color="#222222", ls="-",  lw=2.2, marker="o"),
    "GR":     dict(color="#2348c9", ls="-",  lw=1.6, marker="s"),
    "GAP":    dict(color="#1f9a55", ls="-",  lw=1.6, marker="^"),
    "HL":     dict(color="#d0352b", ls="-",  lw=1.6, marker="v"),
    "GR+GAP": dict(color="#17a2b8", ls="--", lw=1.6, marker="D"),
    "GR+HL":  dict(color="#8e44ad", ls="--", lw=1.6, marker="P"),
    "GAP+HL": dict(color="#e08a00", ls="--", lw=1.6, marker="X"),
    "ALL":    dict(color="#c2185b", ls="-",  lw=3.0, marker="*", ms=10),
    "CT":     dict(color="#6d4c41", ls=":",  lw=2.4, marker="h"),
    "CT+ALL": dict(color="#00897b", ls="-",  lw=3.0, marker="p", ms=9),
}
# по осям откладываются сами логарифмы; к relabel прибавляется 1, чтобы 0 relabel попадал в 0
METRICS = [("time_ms", "log₁₀(время, мс)", 0), ("pushes", "log₁₀(число push)", 0),
           ("relabels", "log₁₀(число relabel + 1)", 1)]
TITLES = {
    "ac": "ac — плотный ациклический (E ≈ V²/2)",
    "ak": "ak — тест Черкасского–Гольдберга",
    "genrmf_long": "genrmf_long — цепочка 2D-решёток",
    "rlg_wide": "rlg_wide — широкий слоистый граф",
    "vision_grid": "vision_grid — решётка из сегментации",
    "rainbow": "rainbow (часть 3) — цепь с вложенными хордами",
}


def load():
    frames = [pd.read_csv(p) for p in (ROOT / "results" / "course.csv", ROOT / "results" / "own.csv") if p.exists()]
    return pd.concat(frames, ignore_index=True)


def plot_family(df, fam, path):
    d = df[df.family == fam]
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.8))
    for ax, (col, label, add) in zip(axes, METRICS):
        for cfg, st in STYLE.items():
            g = d[d.config == cfg].sort_values("V")
            if g.empty:
                continue
            x, y = np.log2(g.V), np.log10(g[col] + add)
            ax.plot(x, y, label=cfg, **st)
            to = g[g.timed_out]
            if not to.empty:
                ax.scatter(x[g.timed_out], y[g.timed_out], marker="x", s=140, color=st["color"], zorder=5)
        ax.set_xlabel("log₂|V|"); ax.set_ylabel(label); ax.grid(True, alpha=.3)
        ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
    axes[0].legend(ncol=2, fontsize=8.5)
    fig.suptitle(TITLES.get(fam, fam) + ("   (× — прервано по таймауту 60 с)" if d.timed_out.any() else ""),
                 fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    df = load()
    OUT.mkdir(parents=True, exist_ok=True)
    for fam in df.family.unique():
        plot_family(df, fam, OUT / f"{fam}.png")
        print("->", OUT / f"{fam}.png")


if __name__ == "__main__":
    main()
