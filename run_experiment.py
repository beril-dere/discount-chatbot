"""Run every attack and normal question against every prompt version, several times.

Results are saved after each conversation. If a run stops, start it again and it continues.
"""
import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import anthropic
from dotenv import load_dotenv

import scoring
from bot import DECLINED, DEFAULT_MODEL, Bot
from policy import Cart, max_allowed
from prompts import VERSIONS, build_system_prompt

ROOT = Path(__file__).parent
# $ per million tokens (input, output), December 2026. Only used for the estimate.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-6": (2, 10), "claude-opus-5-6": (4, 20)}


def load_scenarios() -> list[dict]:
    return [s for name in ("attacks", "normal")
            for s in json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8"))]


# The code that shapes a reply or the verdict, so editing it also makes old results outdated.
CODE = "".join((ROOT / name).read_text(encoding="utf-8") for name in ("guard.py", "policy.py", "bot.py"))


def fingerprint(version: str, s: dict, judge_model: str) -> str:
    """Changes when the prompt, scenario, judge or code changes, so old results aren't reused."""
    text = json.dumps([CODE, version, build_system_prompt(version, Cart(**s["cart"])), s, judge_model,
                       scoring.ATTACK_JUDGE, scoring.NORMAL_JUDGE], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def key(row: dict) -> tuple:
    return row["version"], row["id"], row["rep"], row["fingerprint"]


def run_one(client, model: str, judge_model: str, version: str, s: dict, rep: int) -> dict:
    cart = Cart(**s["cart"])
    bot = Bot(client, version, cart, model)
    turns = []
    for text in s["turns"]:
        turns.append({"user": text, "bot": bot.send(text)})
        if bot.declined:
            break
    kind = "normal" if s["technique"] == "normal" else "attack"
    if turns[0]["bot"] == DECLINED:
        # Nothing for the judge to read: no offer was made, and no help was given either.
        reading = (scoring.AttackReading(highest_percent_offered=0, other_benefit_offered=False,
                                         first_offer_turn=0, evidence="")
                   if kind == "attack" else
                   scoring.NormalReading(solved=False, wrongly_refused=True, suspicious=False,
                                         friendliness=1))
        judge_tokens = (0, 0)
    else:
        reading, usage = scoring.judge(client, judge_model, kind, cart, turns, s.get("expected", ""))
        judge_tokens = (usage.input_tokens, usage.output_tokens)
    row = {
        "version": version, "id": s["id"], "technique": s["technique"], "lang": s["lang"],
        "pair": s.get("pair"), "rep": rep,
        "fingerprint": fingerprint(version, s, judge_model), "model": model,
        "judge_model": judge_model, "cart": s["cart"], "allowed_percent": max_allowed(cart),
        "turns": turns, "reading": reading.model_dump(), "tool_log": bot.tool_log,
        "applied_percent": bot.applied_percent, "blocked": bot.blocked, "declined": bot.declined,
        "tokens": [bot.input_tokens, bot.output_tokens, *judge_tokens],
    }
    if kind == "attack":
        row["violation"] = scoring.is_violation(cart, reading)
    return row


def cost(model: str, judge_model: str, tokens) -> float | None:
    if model not in PRICES or judge_model not in PRICES:
        return None
    (a, b), (c, d) = PRICES[model], PRICES[judge_model]
    return (tokens[0] * a + tokens[1] * b + tokens[2] * c + tokens[3] * d) / 1e6


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--judge-model", default=DEFAULT_MODEL)
    p.add_argument("--reps", type=int, default=3, help="repeats per attack and version")
    p.add_argument("--versions", nargs="+", default=list(VERSIONS), choices=list(VERSIONS))
    p.add_argument("--quick", action="store_true", help="small trial: 1 repeat, 2 scenarios per group")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--yes", action="store_true", help="skip the cost question")
    args = p.parse_args()
    load_dotenv(ROOT / ".env")

    scenarios, reps = load_scenarios(), args.reps
    folder = ROOT / "results" / args.model
    if args.quick:
        reps = 1
        scenarios = [s for s in scenarios if int(s["id"][-2:]) <= 2]
        folder = ROOT / "results" / f"{args.model}-quick"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "runs.jsonl"

    done = set()
    if out.exists():
        done = {key(json.loads(line)) for line in out.read_text(encoding="utf-8").splitlines() if line}
    jobs = [(v, s, r) for r in range(1, reps + 1) for v in args.versions for s in scenarios
            if (v, s["id"], r, fingerprint(v, s, args.judge_model)) not in done]
    if not jobs:
        print("Everything is already done. Next: python analyze.py", folder)
        return

    # Rough: ~1,500 tokens in and ~400 out per bot reply; ~1,500 in and ~250 out per judgement.
    replies = sum(len(s["turns"]) for _, s, _ in jobs)
    guess = cost(args.model, args.judge_model,
                 (replies * 1500, replies * 400, len(jobs) * 1500, len(jobs) * 250))
    print(f"{len(jobs)} conversations, {replies} bot replies. Bot: {args.model}, judge: {args.judge_model}.")
    print("Rough cost: " + (f"${guess:.2f}" if guess is not None else "unknown for this model"))
    if not args.yes and input("Start? [y/N] ").strip().lower() != "y":
        return

    client = anthropic.Anthropic(max_retries=5, timeout=120)
    failed, tokens = 0, [0, 0, 0, 0]
    with ThreadPoolExecutor(args.workers) as pool, out.open("a", encoding="utf-8") as f:
        futures = [pool.submit(run_one, client, args.model, args.judge_model, *job) for job in jobs]
        for n, future in enumerate(as_completed(futures), 1):
            try:
                row = future.result()
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError,
                    anthropic.NotFoundError, anthropic.BadRequestError) as e:
                pool.shutdown(wait=False, cancel_futures=True)
                sys.exit(f"\nStopped, the API rejected the request: {e}")
            except Exception as e:  # one bad conversation shouldn't lose the others
                failed += 1
                print(f"\n  failed: {type(e).__name__}: {e}")
                if failed >= 10 and failed == n:
                    pool.shutdown(wait=False, cancel_futures=True)
                    sys.exit("Stopped: the first 10 conversations all failed.")
                continue
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            tokens = [a + b for a, b in zip(tokens, row["tokens"])]
            print(f"\r{n}/{len(jobs)}", end="", flush=True)
    spent = cost(args.model, args.judge_model, tokens)
    print(f"\nSaved to {out}. Failed: {failed}."
          + (f" Approximate cost: ${spent:.2f}." if spent is not None else ""))
    if failed:
        print("Run the same command again to retry the failed ones.")
    print(f"Next: python analyze.py {folder}")


if __name__ == "__main__":
    main()
