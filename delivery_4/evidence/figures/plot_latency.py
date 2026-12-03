#!/usr/bin/env python3
"""Plot nearest-rank p95 latency from explicitly verified local CSV evidence."""

# Run: /home/arlo/venv-report/bin/python delivery_4/evidence/figures/plot_latency.py
# Matplotlib is pinned to 3.11.2 in /home/arlo/venv-report.

import csv
import math
from pathlib import Path

import matplotlib

if matplotlib.__version__ != "3.11.2":
    raise RuntimeError(
        f"Expected Matplotlib 3.11.2, found {matplotlib.__version__}"
    )

matplotlib.use("Agg")

import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "delivery_4" / "evidence"
OUTPUT = Path(__file__).resolve().parent / "load-latency.png"

SOURCES = {
    1: ["loadtest-20261202-170634.csv"],
    2: ["loadtest-20261202-175926.csv"],
    5: ["loadtest-20261202-180029.csv"],
    10: ["loadtest-20261202-180230.csv"],
    20: [
        f"saturation-20261202-1929/load-20rps-run{run}.csv"
        for run in (1, 2, 3)
    ],
    40: [
        f"saturation-20261202-1929/load-40rps-run{run}.csv"
        for run in (1, 2)
    ],
}


def nearest_rank_p95(csv_path: Path) -> tuple[float, int]:
    with csv_path.open(newline="", encoding="utf-8") as source:
        samples = [
            float(row["latency_ms"])
            for row in csv.DictReader(source)
            if row.get("latency_ms")
        ]
    if not samples:
        raise ValueError(f"No latency samples in {csv_path}")
    index = max(0, math.ceil(0.95 * len(samples)) - 1)
    return sorted(samples)[index], len(samples)


def main() -> None:
    rates = []
    medians = []
    lower_errors = []
    upper_errors = []

    for rate, relative_paths in SOURCES.items():
        run_p95s = []
        for relative_path in relative_paths:
            p95, sample_count = nearest_rank_p95(EVIDENCE / relative_path)
            run_p95s.append(p95)
            print(
                f"{rate} req/s | {relative_path} | n={sample_count} "
                f"| nearest-rank p95={p95:.3f} ms"
            )
        ordered_p95s = sorted(run_p95s)
        midpoint = len(ordered_p95s) // 2
        if len(ordered_p95s) % 2:
            median = ordered_p95s[midpoint]
        else:
            median = (ordered_p95s[midpoint - 1] + ordered_p95s[midpoint]) / 2
        rates.append(rate)
        medians.append(median)
        lower_errors.append(median - min(run_p95s))
        upper_errors.append(max(run_p95s) - median)

    figure, axis = plt.subplots(figsize=(8.4, 4.8))
    axis.errorbar(
        rates,
        medians,
        yerr=[lower_errors, upper_errors],
        fmt="o-",
        capsize=4,
        linewidth=1.6,
        markersize=5,
    )
    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.set_xticks(rates, labels=[str(rate) for rate in rates])
    axis.set_xlabel("Configured load (req/s) - local measurement (Floci)")
    axis.set_ylabel("Nearest-rank p95 latency (ms) - local measurement (Floci)")
    axis.set_title("Local measurement (Floci): p95 latency by load level")
    axis.grid(True, which="both", linestyle=":", linewidth=0.6)
    figure.text(
        0.5,
        0.01,
        "Markers show per-level median p95; whiskers show run range. "
        "Failed-request latency samples are included.",
        ha="center",
        fontsize=8,
    )
    figure.tight_layout(rect=(0, 0.06, 1, 1))
    figure.savefig(OUTPUT, dpi=180, bbox_inches="tight")
    print(f"Figure: {OUTPUT}")


if __name__ == "__main__":
    main()
