"""Figures and LaTeX tables for the paper, generated from results/ (no number is typed by hand).

    python experiments/make_figures.py

Reads  results/synthetic/{main,grid,sizes}.csv and validation_out/fresno/*.csv
Writes figures/*.pdf and generated/*.tex (tables and \\newcommand number macros).
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "results" / "synthetic"
FRESNO = ROOT / "validation_out" / "fresno"
FIG = ROOT / "figures"
GEN = ROOT / "generated"
SOURCES = ["traffic", "industry", "dust", "biomass"]
LABEL = {"traffic": "Traffic", "industry": "Industry", "dust": "Dust", "biomass": "Biomass"}

# Categorical slots 1-4 of the validated reference palette (fixed order, never cycled).
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
BLUES = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

plt.rcParams.update({
    "font.family": "serif", "font.size": 8, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
    "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "pdf.fonttype": 42,
})

METHODS = [("Naive OLS", "Naive OLS"), ("Linear weather adjustment", "Linear weather adj."),
           ("DML, random K-fold", "DML, random K-fold"), ("DML, blocked + embargo", "DML, blocked (ours)")]


def load():
    main = pd.read_csv(SYN / "main.csv")
    est = main[main.method != "_diagnostics"]
    diag = main[main.method == "_diagnostics"]
    return est, diag, pd.read_csv(SYN / "grid.csv"), pd.read_csv(SYN / "sizes.csv")


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------
def fig_recovery(est: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(3.45, 2.3))
    width = 0.19
    x = np.arange(len(SOURCES))
    for i, (m, lab) in enumerate(METHODS):
        sub = est[est.method == m]
        mean = [sub[sub.source == s].ratio.mean() for s in SOURCES]
        sd = [sub[sub.source == s].ratio.std() for s in SOURCES]
        pos = x + (i - 1.5) * width
        ax.errorbar(pos, mean, yerr=sd, fmt="o", ms=4, color=SERIES[i], ecolor=SERIES[i], elinewidth=1.2, capsize=0,
                    label=lab, markeredgecolor="white", markeredgewidth=0.6)
    ax.axhline(1.0, color=INK, lw=0.8, ls="--")
    ax.text(-0.45, 1.0, "truth", va="bottom", ha="left", color=INK2, fontsize=7)
    ax.set_xticks(x, [LABEL[s] for s in SOURCES])
    ax.set_ylabel(r"$\hat\beta_k/\beta_k$ (mean $\pm$ s.d., 20 runs)")
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.32), ncol=2, fontsize=7, handletextpad=0.3, columnspacing=1.0)
    fig.tight_layout()
    fig.savefig(FIG / "recovery.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_failure_map(grid: pd.DataFrame) -> None:
    from matplotlib.colors import BoundaryNorm, ListedColormap

    bounds = [0, 5, 10, 20, 40, 60, 80, 120]
    cmap, norm = ListedColormap(BLUES), BoundaryNorm(bounds, len(BLUES))
    fig, axes = plt.subplots(1, 2, figsize=(3.45, 1.9), sharey=True)
    for ax, (m, lab) in zip(axes, [("Naive OLS", "Naive OLS"), ("DML, blocked + embargo", "DML, blocked (ours)")]):
        p = grid[grid.method == m].pivot_table(index="conf", columns="noise", values="mape")
        im = ax.imshow(p.values, cmap=cmap, norm=norm, origin="lower", aspect="auto")
        for i in range(p.shape[0]):
            for j in range(p.shape[1]):
                v = p.values[i, j]
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=6.5, color="white" if v >= 20 else INK)
        ax.set_xticks(range(p.shape[1]), [f"{c:g}" for c in p.columns])
        ax.set_yticks(range(p.shape[0]), [f"{c:g}" for c in p.index])
        ax.set_title(lab, fontsize=8, color=INK)
        for sp in ax.spines.values():
            sp.set_visible(False)
    axes[0].set_ylabel("confounding strength")
    fig.supxlabel("tracer measurement noise (fraction of tracer s.d.)", fontsize=8, y=-0.1)
    cb = fig.colorbar(im, ax=axes, shrink=0.9, pad=0.03)
    cb.set_label(r"mean $|\hat\beta/\beta-1|$ (%)", fontsize=7)
    cb.ax.tick_params(labelsize=6)
    fig.savefig(FIG / "failure_map.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_sizes(sizes: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(3.45, 2.0))
    days = sorted(sizes.days.unique())
    for i, s in enumerate(SOURCES):
        g = sizes[sizes.source == s].groupby("days").ratio
        mean, sd = g.mean().reindex(days), g.std().reindex(days)
        ax.plot(days, mean, color=SERIES[i], lw=2, marker="o", ms=4, markeredgecolor="white", markeredgewidth=0.6,
                label=LABEL[s])
        ax.fill_between(days, mean - sd, mean + sd, color=SERIES[i], alpha=0.12, lw=0)
    ax.axhline(1.0, color=INK, lw=0.8, ls="--")
    ax.set_xscale("log")
    ax.set_xticks(days, [str(d) for d in days])
    ax.minorticks_off()
    ax.set_xlabel("record length (days of hourly data)")
    ax.set_ylabel(r"$\hat\beta_k/\beta_k$")
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_xlim(days[0] * 0.85, days[-1] * 1.15)
    ax.legend(loc="upper right", ncol=2, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "sample_size.pdf", bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Tables and numbers
# ---------------------------------------------------------------------------
def pm(m, s, d=2):
    return f"${m:.{d}f}\\pm{s:.{d}f}$"


def table_synthetic(est: pd.DataFrame) -> str:
    lines = ["\\begin{tabular}{@{}lcccc@{}}", "\\toprule", " & " + " & ".join(LABEL[s] for s in SOURCES) + "\\\\", "\\midrule",
             "\\multicolumn{5}{@{}l}{\\emph{Coefficient ratio} $\\hat\\beta_k/\\beta_k$ (target 1)}\\\\"]
    for m, lab in METHODS:
        sub = est[est.method == m]
        cells = [pm(sub[sub.source == s].ratio.mean(), sub[sub.source == s].ratio.std()) for s in SOURCES]
        lines.append(f"{lab} & " + " & ".join(cells) + "\\\\")
    lines += ["\\midrule", "\\multicolumn{5}{@{}l}{\\emph{Share error} (percentage points, mean over runs)}\\\\"]
    for m, lab in METHODS + [("Ratio proxies (v1), blocked DML", "Ratio proxies (v1), blocked DML")]:
        sub = est[est.method == m]
        lines.append(f"{lab} & " + " & ".join(f"{sub[sub.source == s].share_err_pp.mean():.1f}" for s in SOURCES) + "\\\\")
    v1 = est[est.method == "Ratio proxies (v1), blocked DML"]
    lines.append("\\quad v1 coefficient at zero (share of runs) & " +
                 " & ".join(f"{100 * v1[v1.source == s].at_zero.mean():.0f}\\%" for s in SOURCES) + "\\\\")
    lines += ["\\midrule", "\\multicolumn{5}{@{}l}{\\emph{Coverage of 95\\% block-bootstrap intervals} (share of runs)}\\\\"]
    for m, lab in METHODS[2:]:
        sub = est[est.method == m]
        lines.append(f"{lab} & " + " & ".join(f"{100 * sub[sub.source == s].covered.mean():.0f}\\%" for s in SOURCES) + "\\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lines) + "\n"


def table_diagnostics(diag: pd.DataFrame) -> str:
    r2 = [diag[f"r2_t_{s}"].mean() for s in SOURCES]
    rv = [diag[f"resvar_{s}"].mean() for s in SOURCES]
    return "\n".join([
        "\\begin{tabular}{@{}lcccc@{}}", "\\toprule", " & " + " & ".join(LABEL[s] for s in SOURCES) + "\\\\", "\\midrule",
        "Nuisance $R^2$ of $\\hat m_{T_k}(\\bm W)$ & " + " & ".join(f"{v:.2f}" for v in r2) + "\\\\",
        "Residual variance share $\\mathrm{Var}(\\tilde T_k)/\\mathrm{Var}(T_k)$ & " + " & ".join(f"{v:.2f}" for v in rv) + "\\\\",
        "\\bottomrule", "\\end{tabular}"]) + "\n"


def table_fresno() -> str:
    s = pd.read_csv(FRESNO / "summary_metrics.csv")
    rename = {"Earlier ratio proxies": "Ratio proxies (v1)", "DML, random K-fold": "DML, random K-fold",
              "DML, blocked + embargo (ours)": "DML, blocked (ours)"}

    def f(x, d=2, pct=False):
        if pd.isna(x):
            return "n/a"
        return f"{100 * x:.0f}\\%" if pct else f"{x:.{d}f}"

    lines = ["\\begin{tabular}{@{}lccccc@{}}", "\\toprule",
             "Method & $r$ & $\\rho$ & Share err.\\ (pp) & CI cover. & Held-out $r$\\\\", "\\midrule"]
    for _, r in s.iterrows():
        lines.append(f"{rename.get(r.method, r.method)} & {f(r.r)} & {f(r.rho)} & {f(r.share_err_pp, 1)} & "
                     f"{f(r.ci_cover, pct=True)} & {f(r.heldout_r)}\\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lines) + "\n"


def numbers(est, diag, grid, sizes) -> str:
    """\\newcommand macros for every number quoted in the text."""
    def ratio_range(m):
        r = est[est.method == m].groupby("source").ratio.mean()
        return r.min(), r.max()

    out = {}
    out["DMLRatioLo"], out["DMLRatioHi"] = ratio_range("DML, blocked + embargo")
    out["NaiveRatioLo"], out["NaiveRatioHi"] = ratio_range("Naive OLS")
    out["LinRatioLo"], out["LinRatioHi"] = ratio_range("Linear weather adjustment")
    out["RandRatioLo"], out["RandRatioHi"] = ratio_range("DML, random K-fold")
    se = est.groupby("method").share_err_pp.mean()
    out["DMLShareErr"] = se["DML, blocked + embargo"]
    out["NaiveShareErr"] = se["Naive OLS"]
    out["VoneShareErr"] = se["Ratio proxies (v1), blocked DML"]
    v1 = est[est.method == "Ratio proxies (v1), blocked DML"]
    out["VoneDustZero"] = 100 * v1[v1.source == "dust"].at_zero.mean()
    cov = est[est.method == "DML, blocked + embargo"].groupby("source").covered.mean() * 100
    covr = est[est.method == "DML, random K-fold"].groupby("source").covered.mean() * 100
    for s in SOURCES:
        out[f"CovBlocked{s.capitalize()}"] = cov[s]
        out[f"CovRandom{s.capitalize()}"] = covr[s]
    out["NuisRtwoY"] = diag.nuisance_r2_y.mean()
    for s in SOURCES:
        out[f"ResVar{s.capitalize()}"] = diag[f"resvar_{s}"].mean()
    g = grid.pivot_table(index=["method", "conf"], columns="noise", values="mape")
    d, n = "DML, blocked + embargo", "Naive OLS"
    out["MapDMLCleanMax"] = g.loc[d][[0.0, 0.1]].values.max()
    out["MapDMLNoiseHalfConfOne"] = g.loc[(d, 1.0), 0.5]
    out["MapDMLNoiseHalfConfZero"] = g.loc[(d, 0.0), 0.5]
    out["MapDMLNoiseHalfConfTwo"] = g.loc[(d, 2.0), 0.5]
    out["MapNaiveConfOneClean"] = g.loc[(n, 1.0), 0.0]
    out["MapNaiveConfZeroClean"] = g.loc[(n, 0.0), 0.0]
    out["MapNaiveMax"] = g.loc[n].values.max()
    sz = sizes.assign(err=lambda x: (x.ratio - 1).abs() * 100).groupby("days").err.mean()
    for dd in sorted(sizes.days.unique()):
        out[f"SizeErr{['Ninety', 'OneEighty', 'ThreeSixtyFive', 'SevenThirty'][sorted(sizes.days.unique()).index(dd)]}"] = sz[dd]
    fr = pd.read_csv(FRESNO / "summary_metrics.csv").set_index("method")
    out["FresnoRBlocked"] = fr.loc["DML, blocked + embargo (ours)", "r"]
    out["FresnoRMax"] = fr.r.max()
    out["FresnoDays"] = fr.n_days.max()
    out["FresnoShareErrBlocked"] = fr.loc["DML, blocked + embargo (ours)", "share_err_pp"]

    def fmt(k, v):
        if k.startswith(("Cov", "VoneDust")):
            return f"{v:.0f}"
        if k.startswith(("Map", "Size")) or k.endswith("ShareErr") or k.startswith("FresnoShare"):
            return f"{v:.1f}"
        if k == "FresnoDays":
            return f"{v:.0f}"
        return f"{v:.2f}"

    lines = ["% Generated by experiments/make_figures.py. Do not edit by hand."]
    lines += [f"\\newcommand{{\\{k}}}{{{fmt(k, v)}}}" for k, v in out.items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    FIG.mkdir(exist_ok=True)
    GEN.mkdir(exist_ok=True)
    est, diag, grid, sizes = load()
    fig_recovery(est)
    fig_failure_map(grid)
    fig_sizes(sizes)
    (GEN / "table_synthetic.tex").write_text(table_synthetic(est))
    (GEN / "table_diagnostics.tex").write_text(table_diagnostics(diag))
    (GEN / "table_fresno.tex").write_text(table_fresno())
    (GEN / "numbers.tex").write_text(numbers(est, diag, grid, sizes))
    print("figures:", sorted(p.name for p in FIG.glob("*.pdf")))
    print("generated:", sorted(p.name for p in GEN.glob("*.tex")))


if __name__ == "__main__":
    sys.exit(main())
