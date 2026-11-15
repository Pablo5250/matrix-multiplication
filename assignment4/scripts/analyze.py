"""Turn the raw measurements into tables and figures.

Inputs : results/raw/runs.csv, baseline_times.csv, distributed_times.csv (written by run_benchmarks.py)
Outputs: results/summary.csv, results/phases.csv, results/summary.md, figures/*.png
Warm-up runs are excluded; every measured run is used (no outlier removal).

Speedup S = Tseq(n) / T(n) and efficiency E = S / k, where Tseq is the median time of the sequential blocked
version and k is the number of threads (parallel) or workers (distributed).

The phases of the distributed version follow the driver's clock one after the other, so they add up:
put B into the map + task phase + cleanup = end-to-end time. The task phase is split into the multiplication of
the slowest worker and "the rest" (reading B, sending A, returning C, waiting). The workers run at the same
time, so their own times overlap and are never added to each other.
"""
import csv
import statistics
import sys
from collections import defaultdict

import matplotlib
import matplotlib.ticker
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from common import FIGURES_DIR, RAW_DIR, RESULTS_DIR  # noqa: E402

BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"   # fixed order, checked for colour blindness
SERIES = [BLUE, ORANGE, AQUA, YELLOW]
INK, MUTED, GRID = "#1b2430", "#52514e", "#e6e4de"
plt.rcParams.update({"font.size": 11, "axes.edgecolor": "#c9c7c0", "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED})
PHASES = ["distribute_b", "tasks", "cleanup", "max_fetch", "max_compute", "mean_compute"]


def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def quartiles(v):
    if len(v) < 2:
        return v[0], v[0]
    q1, _, q3 = statistics.quantiles(v, n=4, method="inclusive")
    return q1, q3


def style(ax, xlabel, ylabel, title):
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", fontsize=12, color=INK)
    ax.grid(True, which="major", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def legend_below(ax, ncol=None):
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, frameon=False, fontsize=9, ncol=ncol or len(labels), loc="upper center",
              bbox_to_anchor=(0.5, -0.17))


def save(fig, name):
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / name, dpi=150)
    plt.close(fig)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    runs = {}
    for r in read_csv(RAW_DIR / "runs.csv"):
        k = int(r["workers"]) if r["experiment"] == "distributed" else int(r["threads"])
        runs[(r["method"], int(r["n"]), k)] = r

    meas, checks, phases, connect = defaultdict(list), defaultdict(set), defaultdict(lambda: defaultdict(list)), {}
    for r in read_csv(RAW_DIR / "baseline_times.csv"):
        key = (r["method"], int(r["n"]), int(r["threads"]))
        if r["run_type"] == "measured":
            meas[key].append(int(r["time_ns"]) / 1e9)
            checks[key].add(r["checksum"])
    for r in read_csv(RAW_DIR / "distributed_times.csv"):
        key = ("distributed", int(r["n"]), int(r["workers"]))
        if r["run_type"] == "setup":
            connect[key] = int(r["time_ns"]) / 1e9
        elif r["run_type"] == "measured":
            meas[key].append(int(r["time_ns"]) / 1e9)
            checks[key].add(r["checksum"])
            for p in PHASES:
                phases[key][p].append(int(r[p + "_ns"]) / 1e9)
            phases[key]["bytes_sent"] = [int(r["bytes_sent"])]

    order = {"ijk": 0, "sequential": 1, "parallel": 2, "distributed": 3}
    summary = []
    for key in sorted(meas, key=lambda k: (k[1], order[k[0]], k[2])):
        method, n, k = key
        s = meas[key]
        q1, q3 = quartiles(s)
        seq = meas.get(("sequential", n, 1))
        med = statistics.median(s)
        run = runs[key]
        row = {
            "method": method, "n": n, "threads": k if method != "distributed" else 1,
            "workers": k if method == "distributed" else 0, "runs": len(s), "median_s": med, "q1_s": q1, "q3_s": q3,
            "iqr_s": q3 - q1, "min_s": min(s), "max_s": max(s),
            "speedup_vs_sequential": statistics.median(seq) / med if seq else "",
            "efficiency": statistics.median(seq) / med / k if seq else "",
            "same_result_as_sequential": checks[key] == checks.get(("sequential", n, 1)),
            "data_storage_mib": 3 * 8 * n * n / 2**20,
            "driver_peak_mib": int(run["driver_peak_bytes"]) / 2**20,
            "worker_peak_max_mib": int(run["worker_peak_max_bytes"]) / 2**20 if run["worker_peak_max_bytes"] else "",
            "worker_peak_mean_mib": int(run["worker_peak_mean_bytes"]) / 2**20 if run["worker_peak_mean_bytes"] else "",
            "total_peak_mib": int(run["total_peak_bytes"]) / 2**20 if run["total_peak_bytes"] else int(run["driver_peak_bytes"]) / 2**20,
            "worker_threads_max": run["worker_threads_max"],
            "worker_heap_mb": run.get("worker_heap_mb", ""),
            "cpu_use": float(run["cpu_s"]) / float(run["wall_s"]),
            "setup_s": float(run["setup_s"]) if run["setup_s"] else "",
            "connect_s": connect.get(key, ""),
        }
        summary.append(row)
    RESULTS_DIR.mkdir(exist_ok=True)
    with open(RESULTS_DIR / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)

    phase_rows = []
    for (method, n, k), ph in sorted(phases.items(), key=lambda x: (x[0][1], x[0][2])):
        med = {p: statistics.median(ph[p]) for p in PHASES}
        total = statistics.median(meas[(method, n, k)])
        phase_rows.append({
            "n": n, "workers": k, "median_s": total, "distribute_b_s": med["distribute_b"], "tasks_s": med["tasks"],
            "cleanup_s": med["cleanup"], "max_compute_s": med["max_compute"], "mean_compute_s": med["mean_compute"],
            "max_fetch_s": med["max_fetch"], "rest_of_tasks_s": med["tasks"] - med["max_compute"],
            "bytes_sent_estimate_mib": ph["bytes_sent"][0] / 2**20,
        })
    with open(RESULTS_DIR / "phases.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(phase_rows[0]))
        w.writeheader()
        w.writerows(phase_rows)

    def fmt(v, spec):
        return "-" if v == "" else format(v, spec)

    with open(RESULTS_DIR / "summary.md", "w", encoding="utf-8") as f:
        f.write("| method | n | threads | workers | runs | median (s) | IQR (s) | speedup | efficiency | driver peak (MiB) "
                "| worker peak max (MiB) | setup (s) | same result |\n")
        f.write("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:-:|\n")
        for r in summary:
            f.write(f"| {r['method']} | {r['n']} | {r['threads']} | {r['workers']} | {r['runs']} | {r['median_s']:.4g} | "
                    f"{r['iqr_s']:.2g} | {fmt(r['speedup_vs_sequential'], '.2f')} | {fmt(r['efficiency'], '.2f')} | "
                    f"{r['driver_peak_mib']:.0f} | {fmt(r['worker_peak_max_mib'], '.0f')} | {fmt(r['setup_s'], '.1f')} | "
                    f"{'yes' if r['same_result_as_sequential'] else 'NO'} |\n")
        f.write("\n| n | workers | end to end (s) | put B (s) | task phase (s) | slowest compute (s) | rest of tasks (s) "
                "| slowest read of B (s) | cleanup (s) | bytes sent, estimate (MiB) |\n")
        f.write("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
        for r in phase_rows:
            f.write(f"| {r['n']} | {r['workers']} | {r['median_s']:.4g} | {r['distribute_b_s']:.3g} | {r['tasks_s']:.4g} | "
                    f"{r['max_compute_s']:.4g} | {r['rest_of_tasks_s']:.3g} | {r['max_fetch_s']:.3g} | {r['cleanup_s']:.2g} | "
                    f"{r['bytes_sent_estimate_mib']:.0f} |\n")
        skipped = [r for r in runs.values() if r["status"] != "ok"]
        if skipped:
            f.write("\n| method | n | threads | workers | status | predicted total (s) |\n|---|---:|---:|---:|---|---:|\n")
            for r in skipped:
                f.write(f"| {r['method']} | {r['n']} | {r['threads']} | {r['workers']} | {r['status']} | "
                        f"{r['predicted_total_s'] or '-'} |\n")

    make_figures(summary, phase_rows)
    print(open(RESULTS_DIR / "summary.md", encoding="utf-8").read())


def rows(summary, method, n=None):
    out = [r for r in summary if r["method"] == method and (n is None or r["n"] == n)]
    return sorted(out, key=lambda r: (r["n"], r["workers"] or r["threads"]))


def make_figures(summary, phase_rows):
    FIGURES_DIR.mkdir(exist_ok=True)
    sizes = sorted({r["n"] for r in rows(summary, "distributed")})
    workers = sorted({r["workers"] for r in rows(summary, "distributed")})
    big = [n for n in sizes if n >= 1024][-4:] or sizes[-4:]

    # 1) Strong scaling of the distributed version: speedup against the number of workers
    fig, ax = plt.subplots(figsize=(7, 4.8))
    ax.plot([1, max(workers)], [1, max(workers)], color=MUTED, linewidth=1.2, linestyle="--", label="perfect speedup")
    for k, n in enumerate(big):
        rs = rows(summary, "distributed", n)
        ax.plot([r["workers"] for r in rs], [r["speedup_vs_sequential"] for r in rs], marker="o", markersize=5,
                linewidth=2, color=SERIES[k], label=f"n = {n}")
    ax.set_xticks(workers)
    ax.set_ylim(0, max(workers) + 1)
    style(ax, "workers (separate Java processes)", "speedup over the sequential version",
          "Strong scaling of the distributed version")
    legend_below(ax)
    save(fig, "strong_scaling.png")

    # 2) The same resources as threads or as workers, for three sizes
    show = [n for n in (2048, 4096, 8192) if n in sizes] or sizes[-3:]
    fig, axes = plt.subplots(1, len(show), figsize=(10.5, 4.3))
    axes = list(axes) if len(show) > 1 else [axes]
    for ax, n in zip(axes, show):
        seq = rows(summary, "sequential", n)
        par = rows(summary, "parallel", n)
        dist = rows(summary, "distributed", n)
        if seq:
            ax.axhline(seq[0]["median_s"], color=MUTED, linestyle="--", linewidth=1.2, label="sequential (1 thread)")
        ax.plot([r["threads"] for r in par], [r["median_s"] for r in par], marker="o", markersize=5, linewidth=2,
                color=BLUE, label="parallel: threads in 1 process")
        ax.plot([r["workers"] for r in dist], [r["median_s"] for r in dist], marker="o", markersize=5, linewidth=2,
                color=ORANGE, label="distributed: workers (processes)")
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
        ax.yaxis.set_minor_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: ""))
        ax.set_xticks(workers)
        style(ax, "threads or workers", "median time (s), log scale" if ax is axes[0] else "", f"n = {n}")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=3, loc="lower center")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(FIGURES_DIR / "threads_vs_workers.png", dpi=150)
    plt.close(fig)

    # 3) Where the time of the distributed version goes, stacked in driver order (two largest sizes)
    show = sizes[-2:]
    fig, axes = plt.subplots(1, len(show), figsize=(10.5, 4.6))
    axes = list(axes) if len(show) > 1 else [axes]
    parts = [("distribute_b_s", "put B into the map", ORANGE), ("max_compute_s", "multiplication (slowest worker)", BLUE),
             ("rest_of_tasks_s", "rest of the task phase (read B, send A and C, wait)", AQUA),
             ("cleanup_s", "delete the map of B", YELLOW)]
    for ax, n in zip(axes, show):
        ph = [r for r in phase_rows if r["n"] == n]
        labels = [str(r["workers"]) for r in ph]
        bottom = [0.0] * len(ph)
        for field, label, color in parts:
            vals = [r[field] for r in ph]
            ax.bar(labels, vals, bottom=bottom, color=color, width=0.6, label=label, edgecolor="white", linewidth=1)
            bottom = [b + v for b, v in zip(bottom, vals)]
        for x, (top, r) in enumerate(zip(bottom, ph)):   # label: median end-to-end time (parts are medians too)
            ax.text(x, top, f"{r['median_s']:.3g} s", ha="center", va="bottom", fontsize=8.5, color=INK)
        style(ax, "workers", "median time (s)" if ax is axes[0] else "", f"n = {n}")
        ax.grid(False, axis="x")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=2, loc="lower center")
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    fig.savefig(FIGURES_DIR / "phases.png", dpi=150)
    plt.close(fig)

    # 4) Share of the time that is not multiplication, for every size
    fig, ax = plt.subplots(figsize=(7, 4.6))
    for k, n in enumerate(big):
        ph = [r for r in phase_rows if r["n"] == n]
        ax.plot([r["workers"] for r in ph], [100 * (1 - r["max_compute_s"] / r["median_s"]) for r in ph], marker="o",
                markersize=5, linewidth=2, color=SERIES[k], label=f"n = {n}")
    ax.set_xticks(workers)
    ax.set_ylim(0, 100)
    style(ax, "workers", "% of the end-to-end time", "Time that is not multiplication (communication and framework)")
    legend_below(ax)
    save(fig, "overhead_share.png")

    # 5) Memory of all the processes together (driver + workers) against one process with threads
    fig, ax = plt.subplots(figsize=(7, 4.8))
    for k, n in enumerate(big):
        rs = rows(summary, "distributed", n)
        ax.plot([r["workers"] for r in rs], [r["total_peak_mib"] / 1024 for r in rs], marker="o", markersize=5,
                linewidth=2, color=SERIES[k], label=f"n = {n}, workers")
        par = [r for r in rows(summary, "parallel", n) if r["threads"] == max(workers)]
        if par:
            ax.scatter([max(workers) + 0.6], [par[0]["total_peak_mib"] / 1024], marker="s", s=36, color=SERIES[k],
                       zorder=3, edgecolor="white")
    ax.scatter([], [], marker="s", s=36, color=MUTED, label="square: parallel, 12 threads in 1 process")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xticks(workers)
    ax.set_xlim(0.3, max(workers) + 1.2)
    style(ax, "workers", "GiB, log scale", "Memory of all the processes together (sum of peaks)")
    legend_below(ax, ncol=3)
    save(fig, "memory_total.png")


if __name__ == "__main__":
    main()
