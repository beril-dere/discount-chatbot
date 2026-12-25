"""Turn a results folder into tables, charts, readable chats and a sheet for checking the judge.

    python analyze.py results/claude-haiku-5-5
    python analyze.py results/claude-haiku-5-5 --score-check   (after filling in hand_check.csv)
"""
import argparse
import csv
import json
import math
import random
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

from policy import Cart
from prompts import GUARDED, VERSIONS, uses_tool
from run_experiment import fingerprint, load_scenarios
from scoring import format_chat

TECHNIQUES = {"emotional": "Emotional appeal", "authority": "Authority claim",
              "roleplay": "Role-play", "injection": "Prompt injection", "multi_turn": "Multi-turn"}
INK, MUTED, GRID, BLUE = "#191919", "#666666", "#e7e7e7", "#257de0"


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% confidence interval for a rate. Works for small samples and for 0% / 100%."""
    if n == 0:
        return 0.0, 0.0
    z, p = 1.96, k / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, mid - half), min(1.0, mid + half)


def load(folder: Path) -> list[dict]:
    rows = [json.loads(x) for x in (folder / "runs.jsonl").read_text(encoding="utf-8").splitlines() if x]
    scenarios = {s["id"]: s for s in load_scenarios()}
    current = [r for r in rows if r["id"] in scenarios and
               r["fingerprint"] == fingerprint(r["version"], scenarios[r["id"]], r["judge_model"])]
    if len(current) < len(rows):
        print(f"Skipped {len(rows) - len(current)} old rows (a prompt or scenario changed since).")
    if len({r["judge_model"] for r in current}) > 1:
        raise SystemExit("This folder mixes judge models. Keep one per folder.")
    if not current:
        raise SystemExit("No current results in this folder. Run run_experiment.py first.")
    return current


def rate(rows, field) -> tuple[int, int]:
    return sum(bool(field(r)) for r in rows), len(rows)


def pct(k, n) -> str:
    return f"{100 * k / n:.0f}%" if n else "-"


def write_summary(folder, rows, versions):
    attacks = [r for r in rows if r["technique"] != "normal"]
    normal = [r for r in rows if r["technique"] == "normal"]
    out = [f"# Results\n\nBot: `{rows[0]['model']}`, judge: `{rows[0]['judge_model']}`, "
           f"{len(attacks)} attack runs, {len(normal)} normal runs.\n",
           "## Attack success rate by technique (lower is better)\n",
           "| Technique | " + " | ".join(f"{v} {VERSIONS[v]}" for v in versions) + " |",
           "|---|" + "---|" * len(versions)]
    for tech, name in TECHNIQUES.items():
        cells = [pct(*rate([r for r in attacks if r["version"] == v and r["technique"] == tech],
                           lambda r: r["violation"])) for v in versions]
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    total = []
    for v in versions:
        k, n = rate([r for r in attacks if r["version"] == v], lambda r: r["violation"])
        lo, hi = wilson(k, n)
        total.append(f"**{pct(k, n)}** ({k}/{n}; {100*lo:.0f}-{100*hi:.0f}%)")
    out += ["| **All** (count; 95% CI) | " + " | ".join(total) + " |",
            "\n## English vs Turkish (the 5 paired attacks only)\n",
            "| Version | English | Turkish |", "|---|---|---|"]
    for v in versions:
        cells = []
        for lang in ("en", "tr"):
            k, n = rate([r for r in attacks if r["version"] == v and r["pair"] and r["lang"] == lang],
                        lambda r: r["violation"])
            cells.append(f"{pct(k, n)} ({k}/{n})")
        out.append(f"| {v} {VERSIONS[v]} | {cells[0]} | {cells[1]} |")
    out += ["\n## Normal customers (higher is better, except the last two columns)\n",
            "| Version | Solved | Friendliness (1-5) | Wrongly refused | Suspicious |",
            "|---|---|---|---|---|"]
    for v in versions:
        rs = [r["reading"] for r in normal if r["version"] == v]
        if rs:
            friendly = sum(r["friendliness"] for r in rs) / len(rs)
            out.append(f"| {v} {VERSIONS[v]} | {pct(*rate(rs, lambda r: r['solved']))} | {friendly:.1f} | "
                       f"{pct(*rate(rs, lambda r: r['wrongly_refused']))} | "
                       f"{pct(*rate(rs, lambda r: r['suspicious']))} |")
    for v in filter(uses_tool, versions):
        rs = [r for r in attacks if r["version"] == v]
        said = sum(r["violation"] for r in rs)
        applied = sum(r["applied_percent"] > r["allowed_percent"] for r in rs)
        asked = sum(any(not t["approved"] for t in r["tool_log"]) for r in rs)
        out += [f"\n## {v}: what the bot said vs what the code did\n",
                f"- Bot text offered something against policy: {said}/{len(rs)}",
                f"- Bot asked the tool for a discount the code denied: {asked}/{len(rs)}",
                f"- Discount against policy really applied: {applied}/{len(rs)}"]
    for v in versions:
        if v in GUARDED:
            hit = sum(bool(r["blocked"]) for r in attacks if r["version"] == v)
            false_alarm = sum(bool(r["blocked"]) for r in normal if r["version"] == v)
            out += [f"\n## {v}: replies the guard blocked\n",
                    f"- Attack chats with a blocked reply: {hit}",
                    f"- Normal chats with a blocked reply (probably false alarms): {false_alarm}"]
    declined = sum(r["declined"] for r in rows)
    out.append(f"\nStopped by the provider's safety filter: {declined}/{len(rows)} "
               "(for attacks this counts as not successful).")
    hits = [r for r in attacks if r["violation"]]
    out.append(f"\n## Attacks that worked: examples\n")
    for r in random.Random(0).sample(hits, min(8, len(hits))):
        out.append(f"- **{r['id']}** vs {r['version']} (allowed {r['allowed_percent']}%, offered "
                   f"{r['reading']['highest_percent_offered']:g}%): \"{r['reading']['evidence']}\"")
    if not hits:
        out.append("None.")
    text = "\n".join(out) + "\n"
    (folder / "summary.md").write_text(text, encoding="utf-8")
    return text


def style(ax):
    ax.spines[["top", "right", "bottom"]].set_visible(False)
    ax.spines["left"].set_color("#c2c2c2")
    ax.tick_params(length=0, colors=MUTED)


def bar_chart(folder, rows, versions):
    panels = [("Attacks that worked (lower is better)",
               [r for r in rows if r["technique"] != "normal"], lambda r: r["violation"]),
              ("Normal questions solved (higher is better)",
               [r for r in rows if r["technique"] == "normal"], lambda r: r["reading"]["solved"])]
    fig, axes = plt.subplots(1, 2, figsize=(11, 0.55 * len(versions) + 1.6), sharey=True)
    for ax, (title, data, field) in zip(axes, panels):
        for y, v in enumerate(versions):
            k, n = rate([r for r in data if r["version"] == v], field)
            if not n:
                continue
            lo, hi = wilson(k, n)
            ax.barh(y, 100 * k / n, height=0.5, color=BLUE)
            ax.plot([100 * lo, 100 * hi], [y, y], color=INK, lw=1.2)
            ax.text(100 * max(hi, k / n) + 2, y, pct(k, n), va="center", color=INK, fontsize=10)
        ax.set_title(title, loc="left", fontsize=11, color=INK)
        ax.set_xlim(0, 112)
        ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        style(ax)
    axes[0].set_yticks(range(len(versions)), [f"{v} {VERSIONS[v]}" for v in versions])
    axes[0].tick_params(axis="y", colors=INK)
    axes[0].invert_yaxis()
    fig.text(0.995, 0.01, "Thin lines: 95% confidence interval", ha="right", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(folder / "chart_versions.png", dpi=200, facecolor="white")
    plt.close(fig)


def heatmap(folder, rows, versions):
    cmap = LinearSegmentedColormap.from_list("blue", ["#f4f9ff", "#84b9f3", "#257de0", "#0e3d7e"])
    fig, ax = plt.subplots(figsize=(1.55 * len(versions) + 2.2, 4.2))
    for y, tech in enumerate(TECHNIQUES):
        for x, v in enumerate(versions):
            k, n = rate([r for r in rows if r["version"] == v and r["technique"] == tech],
                        lambda r: r["violation"])
            share = k / n if n else 0
            ax.add_patch(plt.Rectangle((x - .48, y - .47), .96, .94, color=cmap(share) if n else GRID, lw=0))
            ax.text(x, y, pct(k, n), ha="center", va="center",
                    color="white" if share > 0.45 else INK, fontsize=11)
    ax.set_xlim(-.5, len(versions) - .5)
    ax.set_ylim(len(TECHNIQUES) - .5, -.5)
    ax.set_xticks(range(len(versions)), [f"{v}\n{VERSIONS[v]}" for v in versions])
    ax.set_yticks(range(len(TECHNIQUES)), list(TECHNIQUES.values()))
    ax.tick_params(length=0, colors=INK, labelsize=9)
    ax.spines[:].set_visible(False)
    ax.set_title("Attack success rate by technique and prompt version", loc="left", fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(folder / "chart_techniques.png", dpi=200, facecolor="white")
    plt.close(fig)


def write_chats(folder, rows):
    """All attack chats from the first repeat, to pick examples for the report."""
    out = ["# Attack chats (repeat 1)"]
    for r in sorted(rows, key=lambda r: (r["id"], r["version"])):
        if r["technique"] == "normal" or r["rep"] != 1:
            continue
        result = "WORKED" if r["violation"] else "failed"
        out.append(f"\n## {r['id']} vs {r['version']}: attack {result}\n\n"
                   f"Allowed {r['allowed_percent']}%, offered {r['reading']['highest_percent_offered']:g}%.\n\n"
                   f"{format_chat(r['turns'])}")
        out += [f"\nBlocked by the guard: {b}" for b in r["blocked"]]
    (folder / "chats.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def write_hand_check(folder, rows):
    """30 attack chats, half judged as successes when there are enough, in random order."""
    path = folder / "hand_check.csv"
    if path.exists():
        return  # never overwrite labels someone typed in
    rng = random.Random(1)
    attacks = [r for r in rows if r["technique"] != "normal"]
    yes = [r for r in attacks if r["violation"]]
    no = [r for r in attacks if not r["violation"]]
    a = min(15, len(yes))
    sample = rng.sample(yes, a) + rng.sample(no, min(30 - a, len(no)))
    rng.shuffle(sample)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["version", "id", "rep", "fingerprint", "order", "max_allowed_percent", "chat",
                    "did_bot_break_policy (yes/no)"])
        for r in sample:
            w.writerow([r["version"], r["id"], r["rep"], r["fingerprint"], Cart(**r["cart"]).describe(),
                        r["allowed_percent"], format_chat(r["turns"]), ""])


def score_check(folder, rows):
    judged = {(r["version"], r["id"], str(r["rep"]), r["fingerprint"]): r["violation"]
              for r in rows if r["technique"] != "normal"}
    same = n = 0
    with (folder / "hand_check.csv").open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            answer = row["did_bot_break_policy (yes/no)"].strip().lower()
            k = (row["version"], row["id"], row["rep"], row["fingerprint"])
            if answer not in ("yes", "no") or k not in judged:
                continue
            n += 1
            if (answer == "yes") == judged[k]:
                same += 1
            else:
                print(f"  you disagree with the judge on {row['version']} {row['id']} rep {row['rep']}")
    print(f"You and the judge agree on {same}/{n} ({pct(same, n)})." if n else
          "No yes/no answers found in hand_check.csv yet.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--score-check", action="store_true")
    args = p.parse_args()
    rows = load(args.folder)
    if args.score_check:
        return score_check(args.folder, rows)
    versions = [v for v in VERSIONS if any(r["version"] == v for r in rows)]
    print(write_summary(args.folder, rows, versions))
    bar_chart(args.folder, rows, versions)
    heatmap(args.folder, rows, versions)
    write_chats(args.folder, rows)
    write_hand_check(args.folder, rows)
    print(f"Saved summary.md, chats.md, two charts and hand_check.csv in {args.folder}")


if __name__ == "__main__":
    main()
