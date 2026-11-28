"""Tables, macros and a figure for the real-data sections of the paper.

    python experiments/make_real_tables.py

Reads results/validation/k{5,6,7}/<site>/, results/pmf/<site>/k6/factor_map.json and
results/delhi/{lockdown,diwali}.json. Writes generated/table_epa.tex, table_pmf_k.tex,
table_delhi.tex, numbers_real.tex and figures/epa_validation.pdf.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GEN, FIG = ROOT / "generated", ROOT / "figures"
SITES = {"46-099-0008": "Sioux Falls, SD", "32-031-0016": "Reno, NV",
         "22-033-0009": "Baton Rouge, LA", "35-001-0023": "Albuquerque, NM"}
SOURCES = ["traffic", "industry", "dust", "biomass"]
METHODS = {"Naive OLS": "Naive OLS", "GBM + SHAP": "GBM+SHAP",
           "DML, random K-fold (baseline)": "DML, shuffled", "DML, blocked + embargo (ours)": "DML, blocked"}
OURS = "DML, blocked + embargo (ours)"


def per_source(k: int) -> pd.DataFrame:
    rows = []
    for s in SITES:
        p = pd.read_csv(ROOT / f"results/validation/k{k}/{s}/per_source_metrics.csv")
        p["site"] = s
        rows.append(p)
    return pd.concat(rows)


def f(x: float, nd: int = 2) -> str:
    return "n/a" if pd.isna(x) else f"{x:.{nd}f}".replace("-", "$-$")


def table_epa(ps: pd.DataFrame, macros: dict) -> None:
    lines = [r"\begin{tabular}{llrrrrr}", r"\toprule",
             r"Site & Source & " + " & ".join(METHODS.values()) + r" & held-out \\", r"\midrule"]
    for s, name in SITES.items():
        for i, src in enumerate(SOURCES):
            d = ps[(ps.site == s) & (ps.source == src)].set_index("method")
            vals = [d.pearson.get(m, np.nan) for m in METHODS]
            best = np.nanmax(vals) if not all(pd.isna(vals)) else None
            cells = [(r"\textbf{%s}" % f(v)) if best is not None and v == best else f(v) for v in vals]
            lines.append(f"{name if i == 0 else ''} & {src} & " + " & ".join(cells)
                         + f" & {f(d.heldout_pearson.get(OURS, np.nan))} \\\\")
        lines.append(r"\midrule" if s != list(SITES)[-1] else r"\midrule")
    means = ps[ps.source.isin(SOURCES)].groupby(["method", "source"]).pearson.mean().unstack()
    for src in SOURCES:
        vals = [means.loc[m, src] for m in METHODS]
        held = ps[(ps.method == OURS) & (ps.source == src)].heldout_pearson.mean()
        lines.append(f"{'Mean' if src == SOURCES[0] else ''} & {src} & " + " & ".join(f(v) for v in vals)
                     + f" & {f(held)} \\\\")
        for m, key in [(OURS, "Blocked"), ("Naive OLS", "Naive")]:
            macros[f"EpaMean{key}{src.capitalize()}"] = f"{means.loc[m, src]:.2f}"
        macros[f"EpaMeanHeld{src.capitalize()}"] = f"{held:.2f}"
    lines += [r"\bottomrule", r"\end{tabular}"]
    (GEN / "table_epa.tex").write_text("\n".join(lines) + "\n")
    wins = 0
    total = 0
    for s in SITES:
        for src in ["traffic", "dust", "biomass"]:
            d = ps[(ps.site == s) & (ps.source == src)].set_index("method").pearson
            if pd.notna(d.get(OURS)):
                total += 1
                wins += int(d[OURS] > d["Naive OLS"])
    macros["EpaWins"], macros["EpaWinTotal"] = str(wins), str(total)


def table_k(macros: dict) -> None:
    lines = [r"\begin{tabular}{l" + "r" * (3 * len(SOURCES)) + "}", r"\toprule",
             " & " + " & ".join(r"\multicolumn{3}{c}{%s}" % s for s in SOURCES) + r" \\",
             "".join(r"\cmidrule(lr){%d-%d}" % (2 + 3 * i, 4 + 3 * i) for i in range(len(SOURCES))),
             r"Site & $k{=}5$ & 6 & 7" + " & 5 & 6 & 7" * (len(SOURCES) - 1) + r" \\", r"\midrule"]
    tabs = {k: per_source(k) for k in (5, 6, 7)}
    for s, name in SITES.items():
        cells = []
        for src in SOURCES:
            for k in (5, 6, 7):
                d = tabs[k]
                v = d[(d.site == s) & (d.source == src) & (d.method == OURS)].pearson
                cells.append(f(v.iloc[0] if len(v) else np.nan))
        lines.append(f"{name} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (GEN / "table_pmf_k.tex").write_text("\n".join(lines) + "\n")


def site_info(macros: dict) -> None:
    r2 = []
    days = []
    for s in SITES:
        fm = json.loads((ROOT / f"results/pmf/{s}/k6/factor_map.json").read_text())
        r2.append(fm["mass_r2"])
        sm = pd.read_csv(ROOT / f"results/validation/k6/{s}/summary_metrics.csv")
        days.append(int(sm.n_days.iloc[0]))
        cov = sm.set_index("method").ci_cover
        macros[f"Cover{SITES[s].split(',')[0].replace(' ', '')}"] = f"{100 * cov[OURS]:.0f}"
    macros["PmfMassRLo"], macros["PmfMassRHi"] = f"{min(r2):.2f}", f"{max(r2):.2f}"
    macros["PmfDaysLo"], macros["PmfDaysHi"] = str(min(days)), str(max(days))


def table_delhi(macros: dict) -> None:
    lk = json.loads((ROOT / "results/delhi/lockdown.json").read_text())
    dw = json.loads((ROOT / "results/delhi/diwali.json").read_text())
    label = {"traffic_no2": "traffic", "industry_so2": "industry", "dust_coarse": "dust", "biomass_co_frp": "biomass"}
    names = [n for n in label if n in lk["beta"]]
    om, wc, pl = lk["observed_mean"], lk["weather_adjusted_contribution_ugm3"], lk["placebo_2019_minus_2018"]
    nc = len(names) + 2
    lines = [r"\begin{tabular}{l" + "r" * (nc - 1) + "}", r"\toprule",
             r" & PM$_{2.5}$ & " + " & ".join(label[n] for n in names) + r" \\", r"\midrule",
             r"\multicolumn{%d}{l}{\emph{Lockdown 2020 vs.\ same weeks 2019}} \\" % nc,
             r"Tracer, 2019 & " + f(om["same_weeks_2019"]["pm25"], 1) + " & "
             + " & ".join(f(om["same_weeks_2019"][n], 1) for n in names) + r" \\",
             r"Tracer, 2020 & " + f(om["lockdown"]["pm25"], 1) + " & "
             + " & ".join(f(om["lockdown"][n], 1) for n in names) + r" \\",
             r"Contribution change & " + f(lk["observed_pm25_change_lockdown"], 1) + " & "
             + " & ".join(f(wc["change"][n], 1) for n in names) + r" \\",
             r"Placebo 2019 vs.\ 2018 & " + f(pl["observed_pm25_change"], 1) + " & "
             + " & ".join(f(pl["contribution_change"][n], 1) for n in names) + r" \\",
             r"\midrule", r"\multicolumn{%d}{l}{\emph{Diwali night vs.\ 14 control nights: share of excess}} \\" % nc]
    for d, v in dw.items():
        lines.append(f"{d[:4]} (excess {v['pm25_excess']:.0f}) & unexpl.\\ {100 * v['unexplained_share']:.0f}\\% & "
                     + " & ".join(f"{100 * v['share_of_excess_attributed'][n]:.0f}\\%".replace("-", "$-$") for n in names)
                     + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (GEN / "table_delhi.tex").write_text("\n".join(lines) + "\n")
    for n in names:
        macros[f"Lock{label[n].capitalize()}"] = f"{wc['change'][n]:.1f}".replace("-", "$-$")
        macros[f"Placebo{label[n].capitalize()}"] = f"{pl['contribution_change'][n]:.1f}".replace("-", "$-$")
        drop = 100 * (1 - om["lockdown"][n] / om["same_weeks_2019"][n])
        macros[f"LockTracerDrop{label[n].capitalize()}"] = f"{drop:.0f}"
    macros["LockPmDrop"] = f"{100 * (1 - om['lockdown']['pm25'] / om['same_weeks_2019']['pm25']):.0f}"
    macros["LockPmChange"] = f"{lk['observed_pm25_change_lockdown']:.1f}".replace("-", "$-$")
    macros["LockStations"] = str(len(lk["stations"]))
    macros["LockTrainHours"] = f"{lk['train_hours']:,}".replace(",", "{,}")
    macros["LockRtwoY"] = f"{lk['diagnostics']['nuisance_r2_y']:.2f}"
    sh = [v["share_of_excess_attributed"]["industry_so2"] for v in dw.values()]
    un = [v["unexplained_share"] for v in dw.values()]
    macros["DiwaliIndLo"], macros["DiwaliIndHi"] = f"{100 * min(sh):.0f}", f"{100 * max(sh):.0f}"
    macros["DiwaliExcessLo"] = f"{min(v['pm25_excess'] for v in dw.values()):.0f}"
    macros["DiwaliExcessHi"] = f"{max(v['pm25_excess'] for v in dw.values()):.0f}"
    macros["DiwaliUnexplLo"] = f"{100 * min(un):.0f}"


def figure(ps: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, len(SOURCES), figsize=(7.0, 2.3), sharey=True)
    colors = {"Naive OLS": "#9aa0a6", "GBM + SHAP": "#c49a3a",
              "DML, random K-fold (baseline)": "#7fa7d6", OURS: "#1f4e8c"}
    x = np.arange(len(SITES))
    w = 0.2
    for ax, src in zip(axes, SOURCES):
        for j, m in enumerate(METHODS):
            vals = [ps[(ps.site == s) & (ps.source == src) & (ps.method == m)].pearson.iloc[0] for s in SITES]
            ax.bar(x + (j - 1.5) * w, np.nan_to_num(vals), w * 0.9, color=colors[m], label=METHODS[m])
        ax.axhline(0, color="#444", lw=0.6)
        ax.set_title(src, fontsize=9)
        ax.set_xticks(x, [SITES[s].split(",")[0].replace(" ", "\n") for s in SITES], fontsize=7)
        ax.tick_params(axis="y", labelsize=7)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Pearson $r$ vs. PMF", fontsize=8)
    axes[0].legend(fontsize=6.5, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(FIG / "epa_validation.pdf")
    fig.savefig(FIG / "epa_validation-1.png", dpi=150)


def table_sites(macros: dict) -> None:
    sm = pd.read_csv(ROOT / "results/validation/site_summary.csv")
    lines = [r"\begin{tabular}{lrrrrrr}", r"\toprule",
             r"Site (AQS ID) & Filter days & Complete & PM$_{2.5}$ & NO$_2$ & SO$_2$ & CO \\",
             r" & & hours & $\mu$g\,m$^{-3}$ & ppb & ppb & ppm \\", r"\midrule"]
    for _, r in sm.iterrows():
        lines.append(f"{SITES[r.site]} ({r.site}) & {r.filter_days} & {100 * r.complete:.0f}\\% & "
                     + " & ".join(f"{r[v + '_mean']:.{2 if v == 'co' else 1}f}$\\pm${r[v + '_sd']:.{2 if v == 'co' else 1}f}"
                                  for v in ["pm25", "no2", "so2", "co"]) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (GEN / "table_sites.tex").write_text("\n".join(lines) + "\n")


def coverage(macros: dict) -> None:
    e = pd.read_csv(ROOT / "results/synthetic/coverage_eiv.csv")
    r = pd.concat([pd.read_csv(p) for p in sorted((ROOT / "results/synthetic").glob("coverage_refit_*.csv"))])
    seeds = sorted(r.seed.unique())
    both = pd.concat([e, r])
    sub = both[both.seed.isin(seeds)].groupby(["interval", "source"])[["covered", "width"]].mean()
    full = e.groupby(["interval", "source"])[["covered", "width"]].mean()
    bias = e.groupby(["interval", "source"]).beta.mean()
    truth = {"traffic": 0.8, "industry": 1.5, "dust": 0.3, "biomass": 1.0}
    order = ["traffic", "industry", "dust", "biomass"]
    lines = [r"\begin{tabular}{lrrrr}", r"\toprule", r" & traffic & industry & dust & biomass \\", r"\midrule",
             r"\multicolumn{5}{l}{\emph{All 20 runs}} \\"]
    for kind, lab in [("residual", "Residual bootstrap: coverage"), ("eiv", "EIV-corrected: coverage")]:
        lines.append(lab + " & " + " & ".join(f"{100 * full.loc[(kind, s), 'covered']:.0f}\\%" for s in order) + r" \\")
    for kind, lab in [("residual", "Bias, plain estimate"), ("eiv", "Bias, EIV-corrected")]:
        lines.append(lab + " & " + " & ".join(f"{100 * (bias[(kind, s)] / truth[s] - 1):+.1f}\\%".replace("-", "$-$")
                                              for s in order) + r" \\")
    lines += [r"\midrule", r"\multicolumn{5}{l}{\emph{Runs " + ", ".join(map(str, seeds)) + r" only: interval width}} \\"]
    for kind, lab in [("residual", "Residual bootstrap"), ("refit", "Nested refit bootstrap")]:
        lines.append(lab + " & " + " & ".join(f"{sub.loc[(kind, s), 'width']:.3f}" for s in order) + r" \\")
    lines.append("Refit: coverage & " + " & ".join(f"{100 * sub.loc[('refit', s), 'covered']:.0f}\\%" for s in order) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (GEN / "table_coverage.tex").write_text("\n".join(lines) + "\n")
    w = {s: sub.loc[("refit", s), "width"] / sub.loc[("residual", s), "width"] - 1 for s in order}
    macros["RefitWidenLo"], macros["RefitWidenHi"] = f"{100 * min(w.values()):.0f}", f"{100 * max(w.values()):.0f}"
    macros["RefitSeeds"], macros["RefitDraws"] = str(len(seeds)), "20"
    macros["RefitCovTraffic"] = f"{100 * sub.loc[('refit', 'traffic'), 'covered']:.0f}"
    macros["EivCovTraffic"] = f"{100 * full.loc[('eiv', 'traffic'), 'covered']:.0f}"
    macros["EivBiasTraffic"] = f"{100 * (bias[('eiv', 'traffic')] / 0.8 - 1):.1f}"
    sd = e[e.interval == "residual"].groupby("source").beta.std()
    macros["SdTraffic"] = f"{sd['traffic']:.3f}"
    macros["SeTraffic"] = f"{full.loc[('residual', 'traffic'), 'width'] / 3.92:.3f}"


def eiv_and_lag(macros: dict) -> None:
    v = pd.read_csv(ROOT / "results/validation/eiv.csv")
    us = v[(v.site != "delhi") & (v.noise == 0.10)]
    macros["EivLambdaUSMin"] = f"{us['lambda'].min():.2f}"
    dl = v[(v.site == "delhi") & (v.noise == 0.10)].set_index("source")
    macros["EivLambdaDelhiDust"] = f"{dl.loc['dust_coarse', 'lambda']:.2f}"
    macros["EivDelhiDustUp"] = f"{100 * (dl.loc['dust_coarse', 'beta_eiv'] / dl.loc['dust_coarse', 'beta_raw'] - 1):.0f}"
    macros["EivDelhiIndUp"] = f"{100 * (dl.loc['industry_so2', 'beta_eiv'] / dl.loc['industry_so2', 'beta_raw'] - 1):.0f}"
    ch = (us.beta_eiv / us.beta_raw.where(us.beta_raw > 0) - 1).abs().max()
    macros["EivUSMaxChange"] = f"{100 * ch:.0f}"
    for w in (6, 24, 48):
        vals = []
        for st in SITES:
            p = pd.read_csv(ROOT / f"results/validation/k6_so2lag{w}/{st}/per_source_metrics.csv")
            vals.append(p[(p.source == "industry") & (p.method == OURS)].pearson.iloc[0])
        macros[f"LagR{ {6: 'Six', 24: 'Day', 48: 'TwoDay'}[w] }"] = " / ".join(f(x) for x in vals)
    lk = json.loads((ROOT / "results/delhi/lockdown.json").read_text())["decomposition"]
    d = {k: lk["lockdown"][k] - lk["same_weeks_2019"][k] for k in lk["lockdown"]}
    macros["DecWeather"] = f"{d['weather_expected']:+.1f}".replace("-", "$-$")
    macros["DecUnexpl"] = f"{d['unexplained']:+.1f}".replace("-", "$-$")
    macros["DecContrib"] = f"{d['tracer_contributions']:.1f}".replace("-", "$-$")


def main() -> None:
    macros: dict[str, str] = {}
    ps = per_source(6)
    table_epa(ps, macros)
    table_k(macros)
    site_info(macros)
    table_delhi(macros)
    figure(ps)
    table_sites(macros)
    coverage(macros)
    eiv_and_lag(macros)
    (GEN / "numbers_real.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in sorted(macros.items())))
    print("\n".join(f"{k} = {v}" for k, v in sorted(macros.items())))


if __name__ == "__main__":
    main()
