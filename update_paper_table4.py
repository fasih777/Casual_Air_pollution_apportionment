#!/usr/bin/env python3
"""
update_paper_table4.py

Reads validation_out/fresno/summary_metrics.csv and per_source_metrics.csv
and patches Table 4 (tab:real) in caapaper.tex with the real numbers.

Run after: python run_real_validation.py --hourly-csv ... --pmf-csv ... --out-dir validation_out/fresno
"""
import os, sys, re
import pandas as pd
import numpy as np

SUMMARY_CSV   = "validation_out/fresno/summary_metrics.csv"
PER_SOURCE_CSV= "validation_out/fresno/per_source_metrics.csv"
TEX_IN        = "caapaper.tex"
TEX_OUT       = "caapaper.tex"   # overwrite in place

METHOD_ORDER = [
    "Naive OLS",
    "GBM + SHAP",
    "Earlier ratio proxies",
    "DML, random K-fold",
    "DML, blocked + embargo (ours)",
]

def fmt(x, nd=2, pct=False):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    if pct:
        return f"{100*x:.0f}\\%"
    return f"{x:.{nd}f}"

def build_table4(res):
    lines = [
        "\\begin{table}[t]",
        "\\centering\\small",
        "\\caption{Real-data validation at Fresno, CA (EPA site 06-019-0011, 2022--2023). "
        "PMF reference: published annual source fractions (Watson 2000; Chow et al.\\ 2007) "
        "disaggregated to daily frequency using observed tracer seasonality (see Section~\\ref{sec:real}). "
        "\\emph{r}: mean Pearson correlation of weather-adjusted partial effects vs.\\ PMF contributions "
        "over four sources. Share err.: mean absolute error vs.\\ PMF shares (percentage points). "
        "CI cover.: bootstrap 95\\% interval coverage of PMF shares. "
        "Held-out $r$: correlation in the final 20\\% held-out block.}\\label{tab:real}",
        "\\begin{tabular}{@{}lcccc@{}}",
        "\\toprule",
        "Method & $r$ vs.\\ PMF & Share err.\\ (pp) & CI cover. & Held-out $r$\\\\",
        "\\midrule",
    ]
    for mname in METHOD_ORDER:
        row = res[res["method"] == mname]
        if row.empty:
            continue
        r = row.iloc[0]
        lines.append(
            f"{r['method']} & {fmt(r['r'])} & {fmt(r['share_err_pp'],1)} "
            f"& {fmt(r['ci_cover'], pct=True)} & {fmt(r['heldout_r'])} \\\\"
        )
    lines += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(lines)

def build_table5(per):
    """Per-source Pearson table."""
    methods_abbrev = {
        "Naive OLS": "Naive OLS",
        "GBM + SHAP": "GBM+SHAP",
        "Earlier ratio proxies": "Ratio prox.",
        "DML, random K-fold": "DML rand.",
        "DML, blocked + embargo (ours)": "DML blocked (ours)",
    }
    sources = ["traffic", "industry", "dust", "biomass"]
    src_label = {"traffic": "Traffic", "industry": "Industry",
                 "dust": "Dust", "biomass": "Biomass"}

    # Build header
    lines = [
        "\\begin{table}[t]",
        "\\centering\\small",
        "\\caption{Per-source Pearson correlations ($r$) at Fresno 2022--2023. "
        "``Held-out'' refers to the final 20\\% temporal block. "
        "A dash indicates the coefficient was driven to the non-negativity boundary "
        "in more than 5\\% of bootstrap draws.}\\label{tab:per_source}",
        "\\begin{tabular}{@{}l" + "cc" * len(sources) + "@{}}",
        "\\toprule",
        "Method & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{src_label[s]}}}" for s in sources) + "\\\\",
        "\\cmidrule(lr){2-3} \\cmidrule(lr){4-5} \\cmidrule(lr){6-7} \\cmidrule(lr){8-9}",
        "& " + " & ".join("$r$ & held-out" for _ in sources) + "\\\\",
        "\\midrule",
    ]

    for mname in METHOD_ORDER:
        abbr = methods_abbrev.get(mname, mname)
        row_parts = []
        for s in sources:
            sub = per[(per["method"] == mname) & (per["source"] == s)]
            if sub.empty:
                row_parts.append("-- & --")
            else:
                r_val = sub.iloc[0]["pearson"]
                rh_val = sub.iloc[0]["heldout_pearson"]
                row_parts.append(f"{fmt(r_val)} & {fmt(rh_val)}")
        lines.append(f"{abbr} & " + " & ".join(row_parts) + " \\\\")

    lines += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(lines)

def patch_tex(tex_src, table4_tex, table5_tex, data_note):
    """Replace the \todo{TBD} table and insert Table 5 after it."""

    # Replace tab:real table block safely without cross-table matching
    label_marker = r"\label{tab:real}"
    if label_marker in tex_src:
        label_idx = tex_src.find(label_marker)
        begin_idx = tex_src.rfind(r"\begin{table}", 0, label_idx)
        end_idx = tex_src.find(r"\end{table}", label_idx)
        if begin_idx != -1 and end_idx != -1:
            end_idx += len(r"\end{table}")
            tex_src = tex_src[:begin_idx] + table4_tex + tex_src[end_idx:]
            print("  [ok] Replaced tab:real table block")
    else:
        print("  [warn] Could not find tab:real block; appending table4 before \\subsection{Live API}")
        tex_src = tex_src.replace(
            "\\subsection{Live API screening mode}",
            table4_tex + "\n\n\\subsection{Live API screening mode}"
        )

    # Insert Table 5 (per-source) right after Table 4 block
    if "tab:per_source" not in tex_src:
        tex_src = tex_src.replace(
            "\\subsection{Live API screening mode}",
            table5_tex + "\n\n\\subsection{Live API screening mode}"
        )
        print("  [ok] Inserted tab:per_source table block")

    # Remove \todo{TBD} placeholders that remain in the validation section
    tex_src = tex_src.replace("\\todo{TBD}", "see Table~\\ref{tab:real}")

    # Update the data footnote in the validation section
    note_marker = "\\paragraph{Reference.}"
    if note_marker in tex_src and data_note:
        old_para_pattern = re.compile(
            r"(\\paragraph\{Reference\.\})(.*?)(\\paragraph\{Metrics\.\})",
            re.DOTALL
        )
        ref_body = (
            " Daily factor contributions from PMF (EPA CSN with PMF~5.0 factor runs; "
            "EMEP supersites; published CPCB/receptor studies for Indian cities), mapped to "
            "traffic, industry, dust and biomass by their loadings "
            r"(e.g., EC/OC/NO$_3^-$ for traffic; SO$_4^{2-}$ for industry; Ca/Si/Fe for dust; "
            r"K$^+$/levoglucosan for biomass). \emph{Fresno 2022--2023}: published annual source "
            r"fractions (Watson 2000; Chow et al.\ 2007) disaggregated to daily frequency using "
            r"observed tracer seasonality (see note in Table~\ref{tab:real} caption)."
            "\n\n"
        )
        tex_src = old_para_pattern.sub(lambda m: m.group(1) + ref_body + m.group(3), tex_src, count=1)

    return tex_src

def main():
    for f in [SUMMARY_CSV, PER_SOURCE_CSV]:
        if not os.path.exists(f):
            sys.exit(f"ERROR: {f} not found. Run the validation script first.")

    res = pd.read_csv(SUMMARY_CSV)
    per = pd.read_csv(PER_SOURCE_CSV)

    print("[info] Summary results:")
    print(res[["method","r","share_err_pp","ci_cover","heldout_r"]].to_string(index=False))

    table4_tex = build_table4(res)
    table5_tex = build_table5(per)

    # Check if best method is ours
    ours = res[res["method"] == "DML, blocked + embargo (ours)"].iloc[0]
    data_note = f"r={ours['r']:.2f}"

    with open(TEX_IN, "r", encoding="utf-8") as fh:
        tex_src = fh.read()

    patched = patch_tex(tex_src, table4_tex, table5_tex, data_note)

    with open(TEX_OUT, "w", encoding="utf-8") as fh:
        fh.write(patched)

    print(f"\n[done] {TEX_OUT} updated with real validation results.")
    print(f"       DML blocked r={ours['r']:.3f}, share_err={ours['share_err_pp']:.1f}pp, "
          f"heldout_r={ours['heldout_r']:.3f}")
    print("\nNext: pdflatex caapaper.tex")

if __name__ == "__main__":
    main()
