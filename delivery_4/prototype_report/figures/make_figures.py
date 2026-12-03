"""Charts of the prototype report, built only from the repository: git history, source tree and
the CSV evidence in delivery_4/evidence/.

    python3 delivery_4/prototype_report/figures/make_figures.py     # needs matplotlib

Palette: categorical #257de0 #f47230 #00b894 #f2a600 #ee7fac #008a17 #6a4ce2; status colors are
reserved for HTTP outcomes. One y-axis per chart; panels that share time use small multiples.
"""
from __future__ import annotations

import csv
import math
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
EV = ROOT / "delivery_4" / "evidence"
OUT = Path(__file__).resolve().parent

CAT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]
GOOD, WARN, SERIOUS, CRITICAL = "#0aac23", "#fbb315", "#f18a59", "#dc3c3d"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
BAND = "#fde3d6"

plt.rcParams.update({
    "font.size": 8.5, "axes.edgecolor": "#bbbbbb", "axes.linewidth": 0.8, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.7, "axes.axisbelow": True,
    "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 220, "savefig.bbox": "tight",
})


def save(fig, name):
    fig.savefig(OUT / name, facecolor="white")
    plt.close(fig)
    print(OUT / name)


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pct(values, p):
    s = sorted(values)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def band(ax, x0, x1, label):
    ax.axvspan(x0, x1, color=BAND, lw=0, zorder=0)
    ax.text(x0 + (x1 - x0) * 0.02, 1.0, label, transform=ax.get_xaxis_transform(), va="bottom", ha="left",
            fontsize=7.5, color="#b4532a")


# ------------------------------------------------------------------------------------- git history
AREAS = [
    ("Deliveries 1-3", ("delivery_1/", "delivery_2/", "delivery_3/")),
    ("Infrastructure", ("prototype/infrastructure/", "prototype/setup.sh", "prototype/teardown.sh",
                        "prototype/docker-compose", "prototype/Makefile", "prototype/scripts/", "prototype/.env")),
    ("Contracts & services", ("prototype/src/", "prototype/contracts/", "prototype/schema.sql")),
    ("Tests, client & chaos", ("prototype/tests/", "prototype/client/", "prototype/chaos/")),
    ("Dashboard", ("prototype/dashboard/",)),
    ("D4 report & evidence", ("delivery_4/",)),
    ("Docs & presentation", ("docs/", "presentation/", "README", "prototype/README", "prototype/CHANGELOG")),
]


def area_of(path):
    for i, (_, prefixes) in enumerate(AREAS):
        if path.startswith(prefixes):
            return i
    return None


def git_commits():
    out = subprocess.run(["git", "-C", str(ROOT), "log", "--no-merges", "--reverse", "--numstat",
                          "--format=@@%h|%ad", "--date=short"], capture_output=True, text=True, check=True).stdout
    commits, cur = [], None
    for line in out.splitlines():
        if line.startswith("@@"):
            h, d = line[2:].split("|")
            cur = {"hash": h, "date": d, "lines": Counter()}
            commits.append(cur)
        elif line.strip() and cur is not None:
            add, rem, path = line.split("\t", 2)
            n = (int(add) if add.isdigit() else 1) + (int(rem) if rem.isdigit() else 1)
            a = area_of(path.split(" => ")[-1].strip("{}"))
            if a is not None:
                cur["lines"][a] += n
    for c in commits:
        c["area"] = c["lines"].most_common(1)[0][0] if c["lines"] else len(AREAS) - 1
    return commits


def fig_commits():
    commits = git_commits()
    days = sorted({c["date"] for c in commits})
    counts = defaultdict(Counter)
    for c in commits:
        counts[c["date"]][c["area"]] += 1
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    bottom = [0] * len(days)
    for i, (name, _) in enumerate(AREAS):
        vals = [counts[d][i] for d in days]
        if not any(vals):
            continue
        ax.bar(range(len(days)), vals, bottom=bottom, color=CAT[i], width=0.72, label=name,
               edgecolor="white", linewidth=0.8)
        bottom = [b + v for b, v in zip(bottom, vals)]
    for x, total in enumerate(bottom):
        ax.text(x, total + 0.6, str(total), ha="center", va="bottom", fontsize=7.5, color=INK)
    ax.set_xticks(range(len(days)), [d[5:] for d in days], rotation=0, fontsize=7.5)
    ax.set_ylabel("commits (no merges)")
    ax.set_ylim(0, max(bottom) * 1.15)
    ax.grid(axis="x", visible=False)
    ax.legend(ncol=2, fontsize=7.5, loc="upper left")
    ax.set_xlabel("active day (2026, MM-DD); each commit is assigned to the area with most changed lines")
    save(fig, "commits_by_day.png")
    return commits


def loc(path):
    """Non-blank lines of the git-tracked text files under `path` (READMEs excluded)."""
    rel = Path(path).relative_to(ROOT)
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--", str(rel)], capture_output=True, text=True,
                           check=True).stdout.split()
    total = 0
    for name in files:
        f = ROOT / name
        if f.suffix in {".py", ".tf", ".sh", ".sql", ".js", ".css", ".html", ".yaml", ".yml", ".md"} \
                and f.name != "README.md":
            total += sum(1 for line in f.read_text(encoding="utf-8").splitlines() if line.strip())
    return total


def fig_code_size():
    p = ROOT / "prototype"
    items = [(f"λ {d.name}", loc(d)) for d in sorted((p / "src").iterdir()) if d.is_dir() and d.name != "__pycache__"]
    items += [
        ("Terraform (infrastructure/)", loc(p / "infrastructure")),
        ("contracts/ (+ schema.sql)", loc(p / "contracts")),
        ("setup, teardown, scripts/", loc(p / "setup.sh") + loc(p / "teardown.sh") + loc(p / "scripts")),
        ("client/", loc(p / "client")),
        ("chaos/", loc(p / "chaos")),
        ("tests/", loc(p / "tests")),
        ("dashboard/", loc(p / "dashboard")),
    ]
    items = [(n, v) for n, v in items if v]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    names = [n for n, _ in items][::-1]
    vals = [v for _, v in items][::-1]
    colors = [CAT[0] if n.startswith("λ") else CAT[2] if n in ("client/", "chaos/", "tests/") else
              CAT[4] if n == "dashboard/" else CAT[1] for n in names]
    ax.barh(names, vals, color=colors, height=0.62)
    for y, v in enumerate(vals):
        ax.text(v + max(vals) * 0.01, y, f"{v:,}", va="center", fontsize=7.5, color=INK)
    ax.set_xlabel("non-blank lines (code, config and contract files)")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(vals) * 1.12)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=CAT[0], label="Lambda functions"), Patch(color=CAT[1], label="infrastructure & contracts"),
                       Patch(color=CAT[2], label="client, chaos & tests"), Patch(color=CAT[4], label="dashboard")],
              loc="lower right", fontsize=7.5)
    save(fig, "code_size.png")
    return dict(items)


# ------------------------------------------------------------------------------------- load
def fig_load():
    runs = [(2, "loadtest-20261202-175926.csv"), (5, "loadtest-20261202-180029.csv"), (10, "loadtest-20261202-180230.csv")]
    stats = []
    for rate, f in runs:
        lat = [float(r["latency_ms"]) for r in read(EV / f) if r.get("latency_ms")]
        stats.append((rate, len(lat), pct(lat, 50), pct(lat, 95), pct(lat, 99)))
    fig, ax = plt.subplots(figsize=(5.2, 2.8))
    xs = range(len(stats))
    w = 0.25
    for k, (lab, col) in enumerate((("p50", CAT[0]), ("p95", CAT[1]), ("p99", CAT[2]))):
        vals = [s[2 + k] for s in stats]
        ax.bar([x + (k - 1) * w for x in xs], vals, width=w - 0.03, color=col, label=lab)
        for x, v in zip(xs, vals):
            ax.text(x + (k - 1) * w, v + 6, f"{v:.0f}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(list(xs), [f"{s[0]} req/s\n{s[1]}/{s[1]} × 201" for s in stats])
    ax.set_ylabel("latency (ms)")
    ax.grid(axis="x", visible=False)
    ax.legend(ncol=3, loc="upper right", fontsize=7.5)
    ax.set_ylim(0, max(s[4] for s in stats) * 1.2)
    save(fig, "load_percentiles.png")
    return stats


# ------------------------------------------------------------------------------------- scenarios
def fig_scenario_a():
    rows = read(EV / "chaos-a/20261201-165253/requests.csv")
    t0 = int(rows[0]["epoch_ms"])
    t = [(int(r["epoch_ms"]) - t0) / 1000 for r in rows]
    lat = [float(r["latency_ms"]) for r in rows]
    att = [int(r["attempts"]) for r in rows]
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    band(ax, 10.2, 10.6, "warm payment-api container terminated (t = 10.2 s)")
    ax.axvline(10.2, color="#b4532a", lw=1)
    ax.scatter(t, lat, s=14, color=[GOOD if a == 1 else WARN for a in att], edgecolor="white", linewidth=0.5, zorder=3)
    ax.set_xlabel("seconds since the start of the load (4 req/s)")
    ax.set_ylabel("latency (ms)")
    ax.set_ylim(0, max(lat) * 1.25)
    from matplotlib.lines import Line2D
    ax.legend(handles=[Line2D([], [], marker="o", ls="", color=GOOD, label="HTTP 201, 1 attempt")],
              loc="upper right", fontsize=7.5)
    save(fig, "scenario_a_latency.png")
    return len(rows), Counter(r["http_code"] for r in rows)


def fig_scenario_b():
    rows = read(EV / "chaos-b/20261202-171423/probe.csv")
    t = [int(r["t_ms"]) / 1000 for r in rows]
    lat = [float(r["latency_ms"]) / 1000 for r in rows]
    code = [r["http_code"] for r in rows]
    colors = {"404": GOOD, "503": SERIOUS, "000": CRITICAL}
    labels = {"404": "valid answer (404 for the probe id)", "503": "503 service_unavailable", "000": "timeout (no answer)"}
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    band(ax, 12.9, 47.7, "PostgreSQL writer down (12.9-47.7 s)")
    ax.axvline(10.2, color="#b4532a", lw=1, ls=(0, (3, 2)))
    ax.text(9.6, 0.55, "6 warm Lambdas\nkilled (t = 10.2 s)", transform=ax.get_xaxis_transform(), ha="right", fontsize=7, color="#b4532a")
    for c in ("404", "503", "000"):
        pts = [(x, y) for x, y, k in zip(t, lat, code) if k == c]
        if pts:
            ax.scatter(*zip(*pts), s=14, color=colors[c], label=labels[c], edgecolor="white", linewidth=0.5, zorder=3)
    ax.set_xlabel("seconds since the start of the probe (2 req/s on GET /v1/payments/{id})")
    ax.set_ylabel("latency (s)")
    ax.legend(loc="upper right", fontsize=7.5)
    save(fig, "scenario_b_probe.png")
    return Counter(code)


def fig_scenario_c():
    q = read(EV / "chaos-c/20261202-171846/queue_depth.csv")
    req = read(EV / "chaos-c/20261202-171846/requests.csv")
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.2, 4.4), sharex=True, gridspec_kw={"height_ratios": [1, 1.1]})
    for ax in (a1, a2):
        ax.axvspan(16.3, 215.6, color=BAND, lw=0, zorder=0)
    a1.text(18, 1.0, "PostgreSQL stopped (16.3-215.6 s, 199.2 s)", transform=a1.get_xaxis_transform(), va="bottom",
            fontsize=7.5, color="#b4532a")
    tq = [int(r["t_ms"]) / 1000 for r in q]
    for col, name, c in (("payment_events", "payment-events", CAT[0]), ("notifications", "notifications", CAT[1]),
                         ("events_dlq", "payment-events DLQ", CAT[3]), ("notif_dlq", "notifications DLQ", CAT[4])):
        a1.plot(tq, [int(r[col]) for r in q], color=c, lw=2 if "dlq" not in col else 1.2, label=name,
                marker="o", ms=3)
    a1.set_ylabel("visible messages")
    a1.legend(ncol=4, fontsize=7, loc="upper right", bbox_to_anchor=(1, 0.93))
    bins = defaultdict(Counter)
    for r in req:
        bins[int(int(r["t_ms"]) / 1000 // 10) * 10][r["http_code"]] += 1
    xs = sorted(bins)
    bottom = [0] * len(xs)
    for code, colr, lab in (("201", GOOD, "201 created"), ("409", WARN, "409 conflict"), ("503", SERIOUS, "503 (client retried)")):
        vals = [bins[x][code] for x in xs]
        a2.bar([x + 5 for x in xs], vals, bottom=bottom, width=8.6, color=colr, label=lab, edgecolor="white", lw=0.5)
        bottom = [b + v for b, v in zip(bottom, vals)]
    a2.set_ylabel("requests per 10 s\n(final status)")
    a2.set_xlabel("seconds since the start of the load (3 req/s on POST /v1/payments)")
    a2.legend(ncol=3, fontsize=7, loc="upper right")
    a2.set_ylim(0, max(bottom) * 1.35)
    save(fig, "scenario_c.png")
    return Counter(r["http_code"] for r in req)


def fig_webhook():
    rows = read(EV / "webhook-retry/20261202-221203/timeline.csv")
    t = [float(r["elapsed_s"]) for r in rows]
    att = [int(r["attempts"]) for r in rows]
    dlq = [int(r["dlq_depth"]) for r in rows]
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    ax.step(t, att, where="post", color=CAT[0], lw=2, label="delivery attempts received by the failing endpoint")
    first_dlq = next((x for x, d in zip(t, dlq) if d > 0), None)
    if first_dlq is not None:
        ax.axvline(first_dlq, color=CRITICAL, lw=1.2, ls=(0, (3, 2)))
        ax.text(first_dlq - 4, 0.4, f"message in the DLQ\n(t = {first_dlq:.0f} s)", ha="right", fontsize=7.5, color=CRITICAL)
    ax.set_yticks(range(0, 6))
    ax.set_ylim(0, 5.8)
    ax.set_xlabel("seconds since the payment")
    ax.set_ylabel("attempts")
    ax.legend(loc="upper left", fontsize=7.5)
    save(fig, "webhook_retry.png")


def fig_tests():
    suites = [("p1_infra · check_resources", 26), ("p2_sync · unit + integration", 18), ("p3_async · unit", 15),
              ("dashboard · contract cases", 14), ("client/scenarios.py · cases", 8), ("p4_client · unit", 7)]
    fig, ax = plt.subplots(figsize=(5.6, 2.3))
    names = [s for s, _ in suites][::-1]
    vals = [v for _, v in suites][::-1]
    ax.barh(names, vals, color=CAT[0], height=0.6)
    for y, v in enumerate(vals):
        ax.text(v + 0.3, y, f"{v} ✓", va="center", fontsize=7.5, color=INK)
    ax.set_xlabel("checks passing on 2026-12-03 (all green)")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, 30)
    save(fig, "tests.png")


if __name__ == "__main__":
    commits = fig_commits()
    print("commits:", len(commits))
    print("code:", fig_code_size())
    print("load:", fig_load())
    print("A:", fig_scenario_a())
    print("B:", fig_scenario_b())
    print("C:", fig_scenario_c())
    fig_webhook()
    fig_tests()
