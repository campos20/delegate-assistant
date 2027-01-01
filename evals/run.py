"""Eval runner.

uv run python -m evals.run            count tokens and print the estimated cost (free)
uv run python -m evals.run --spend    run the paid eval
"""

import argparse
import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

import anthropic
from pydantic import BaseModel

from assistant.corpus import Corpus
from assistant.model import ModelConfig, Reply, Usage, ask, count_tokens, load_config
from assistant.prompt import build_system, build_user, prompt_hash
from assistant.schema import Answer
from evals import judge
from evals.cases import Case, load_cases, problems
from evals.score import Score, score

RESULTS = Path(__file__).parent / "results"
# Assumed output tokens per call, including thinking. Replace with measured values after a run.
ASSUMED_OUTPUT = {"assistant": 2500, "judge": 1000}


class Run(BaseModel):
    case_id: str
    run: int
    reply: Reply[Answer]
    judge_reply: Reply[judge.Judgments] | None
    score: Score | None


def run_case(client, case: Case, n: int, system: str, corpus: Corpus, main_config, judge_config):
    reply = ask(client, main_config, system, build_user(case.question), Answer)
    if reply.output is None:
        return Run(case_id=case.id, run=n, reply=reply, judge_reply=None, score=None)
    judge_reply = ask(
        client, judge_config, judge.SYSTEM, judge.build_user(case, reply.output), judge.Judgments
    )
    judgments = judge.match(case, judge_reply.output) if judge_reply.output else None
    return Run(
        case_id=case.id,
        run=n,
        reply=reply,
        judge_reply=judge_reply,
        score=score(case, reply.output, corpus, judgments),
    )


def estimate(client, cases: list[Case], runs: int, system: str, main: ModelConfig, jury):
    """Print the expected cost, assuming the cached prompt is written once and then read."""
    tokens = count_tokens(client, main, system, build_user(cases[0].question), Answer)
    calls = len(cases) * runs
    cached = Usage(
        cache_write=tokens,
        cache_read=tokens * (calls - 1),
        output=ASSUMED_OUTPUT["assistant"] * calls,
    )
    uncached = Usage(input=tokens * calls, output=cached.output)
    judging = Usage(input=1500 * calls, output=ASSUMED_OUTPUT["judge"] * calls)
    judge_cost = judging.cost(jury.prices)
    print(f"{main.model}: {tokens:,} prompt tokens (measured), {calls} calls")
    print(f"Estimated cost with caching: ${cached.cost(main.prices) + judge_cost:.2f}")
    print(f"If caching fails entirely:   ${uncached.cost(main.prices) + judge_cost:.2f}")
    print(f"Assumes output tokens per call: {ASSUMED_OUTPUT} (not measured)")


def summarize(cases: list[Case], runs: list[Run], meta: dict) -> dict:
    """Publishable results: counts and source IDs only, no document quotes or answers."""
    rows = []
    for case in cases:
        mine = [r for r in runs if r.case_id == case.id]
        rows.append({"id": case.id, "expected": case.answer_type.value, **_totals(mine)})
    return {**meta, "overall": _totals(runs), "cases": rows}


def _totals(runs: list[Run]) -> dict:
    scores = [r.score for r in runs if r.score]
    replies = [r.reply for r in runs]
    judges = [r.judge_reply for r in runs if r.judge_reply]

    def total(field: str) -> int:
        return sum(getattr(s, field) for s in scores)

    return {
        "runs": len(runs),
        "errors": [r.error for r in replies if r.error],
        "not_judged": sum(not s.judged for s in scores),
        "answer_types": dict(Counter(s.answer_type.value for s in scores)),
        "type_correct": total("type_correct"),
        "required_sources": [total("required_found"), total("required_total")],
        "citations_valid": [total("citations_valid"), total("citations_total")],
        "points_stated": [total("points_stated"), total("points_total")],
        "wrong_points": dict(Counter(p for s in scores for p in s.wrong_points)),
        "trap_cited": total("trap_cited"),
        "trap_failures": total("trap_failure"),
        "confidently_wrong": total("confidently_wrong"),
        "latency_median_s": round(median(r.latency for r in replies), 1),
        "latency_max_s": round(max(r.latency for r in replies), 1),
        "tokens": {k: sum(getattr(r.usage, k) for r in replies) for k in Usage.model_fields},
        "cost_usd": round(sum(r.cost for r in replies), 4),
        "judge_cost_usd": round(sum(r.cost for r in judges), 4),
    }


def markdown(summary: dict) -> str:
    def row(name, expected, t):
        types = ", ".join(f"{k} ×{v}" for k, v in t["answer_types"].items()) or "none"
        pairs = [
            "/".join(map(str, t[k]))
            for k in ("required_sources", "citations_valid", "points_stated")
        ]
        cells = [
            name,
            expected,
            types,
            f"{t['type_correct']}/{t['runs']}",
            *pairs,
            t["trap_failures"],
            t["confidently_wrong"],
            len(t["errors"]),
            t["not_judged"],
            f"{t['latency_median_s']}s",
            f"${t['cost_usd'] + t['judge_cost_usd']:.2f}",
        ]
        return "| " + " | ".join(map(str, cells)) + " |"

    header = [
        "case",
        "expected",
        "got",
        "type correct",
        "required sources",
        "valid citations",
        "points stated",
        "trap failures",
        "confidently wrong",
        "errors",
        "not judged",
        "median latency",
        "cost",
    ]
    lines = [
        f"# Eval results, {summary['date']}",
        "",
        *(
            f"- {k}: {summary[k]}"
            for k in (
                "model",
                "effort",
                "judge_model",
                "prompt_hash",
                "regulations_version",
                "regulations_commit",
                "regulations_provisional",
                "handbook_version",
                "case_status",
            )
        ),
        "",
        "Counts, not percentages: this set is too small for statistical conclusions.",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
        *(row(c["id"], c["expected"], c) for c in summary["cases"]),
        row("**all**", "", summary["overall"]),
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spend", action="store_true", help="make the paid calls")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--case", action="append", help="only this case (repeatable)")
    args = parser.parse_args()

    corpus, case_set = Corpus.load(), load_cases()
    if found := problems(case_set, corpus):
        raise SystemExit("Fix the cases first:\n" + "\n".join(found))
    cases = [c for c in case_set.cases if not args.case or c.id in args.case]
    if not cases or args.runs < 1:
        raise SystemExit("Nothing to run")
    main_config, judge_config = load_config("assistant"), load_config("judge")
    system = build_system(corpus)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY first (counting tokens is free but needs it)")
    client = anthropic.Anthropic()

    estimate(client, cases, args.runs, system, main_config, judge_config)
    if not args.spend:
        print("No paid calls made. Add --spend to run.")
        return

    now = datetime.now(UTC)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    raw_path = RESULTS / "raw" / f"{stamp}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    runs = []
    # Sequential, so that every call after the first one reads the cached prompt.
    with raw_path.open("w") as raw:
        for n in range(1, args.runs + 1):
            for case in cases:
                result = run_case(client, case, n, system, corpus, main_config, judge_config)
                runs.append(result)
                raw.write(result.model_dump_json() + "\n")
                raw.flush()
                got = result.score.answer_type.value if result.score else result.reply.error
                print(f"run {n} {case.id}: expected {case.answer_type.value}, got {got}")

    summary = summarize(
        cases,
        runs,
        {
            "date": now.isoformat(timespec="seconds"),
            "model": main_config.model,
            "effort": main_config.effort,
            "judge_model": judge_config.model,
            "prompt_hash": prompt_hash(system),
            "regulations_version": corpus.regulations.version,
            "regulations_commit": corpus.regulations.commit,
            "regulations_provisional": corpus.regulations.provisional,
            "handbook_version": corpus.handbook.version,
            "case_status": dict(Counter(c.status.value for c in cases)),
        },
    )
    (RESULTS / f"{stamp}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    (RESULTS / f"{stamp}.md").write_text(markdown(summary))
    print(f"\n{markdown(summary)}\nRaw outputs: {raw_path}")


if __name__ == "__main__":
    main()
