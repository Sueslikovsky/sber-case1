"""Offline reproducible benchmark for role ranking and catalogue retrieval."""

import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import time

from interview import Answer, Interview, interview
import trajectory as t

CASES = Path(__file__).with_name("data") / "retrieval_cases.jsonl"


def run(path=CASES):
    results, latency, failures, incorrect_cards, total = [], [], [], [], Counter()
    cases = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines() if row.strip()]
    assert len({q["id"] for q in cases}) == len(cases)
    for case in cases:
        query, kind, expected = case["query"], case["type"], set(case["expected"])
        if kind == "role":
            assert expected and expected <= t.ROLES.keys()
        elif kind == "item":
            assert expected and expected <= t.CATALOG.keys()
        else:
            assert kind == "gap" and not expected
        total[kind] += 1
        start = time.perf_counter()
        if kind == "role":
            req = Interview(answers=[Answer(id="interest", text=query)], finish=True)
            result = interview(req)
            ranked = [role.id for role in result.roles]
            plan = t.build_plan(req, result)
            cards = [step for track in plan["tracks"] for step in track["steps"]]
        else:
            cards = t.search_catalog(query, limit=3)
            ranked = [card["id"] for card in cards]
        latency.append((time.perf_counter() - start) * 1000)
        if kind == "role":
            ok = bool(expected.intersection(ranked)) and set(case.get("exclude", [])).isdisjoint(ranked)
            total["role_top2"] += ok
            total["role_top1"] += int(bool(ranked and ranked[0] in expected))
        elif kind == "item":
            ok = bool(expected.intersection(ranked))
            total["item_top3"] += ok
        else:
            ok = not ranked
            total["abstain"] += ok
        if not ok:
            failures.append(case["id"])
        for card in cards:
            source = t.catalog_item(card["id"])
            total["cards"] += 1
            if not source or any(card.get(k) != source.get(k) for k in ("id", "url", "kind", "title")):
                incorrect_cards.append((case["id"], card["id"]))
        results.append({**case, "actual": ranked, "ok": ok})
    assert cases, "Нужен хотя бы один тестовый пример."
    p95 = (statistics.quantiles(latency, n=20, method="inclusive")[18] if len(latency) > 1 else latency[0])
    return {"summary": {**dict(total), "cases": len(cases), "incorrect_cards": incorrect_cards,
                        "failed_cases": failures, "median_ms": round(statistics.median(latency), 2),
                        "p95_ms": round(p95, 2)},
            "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--json", type=Path, help="Сохранить полный результат в JSON")
    args = parser.parse_args()
    report = run(args.cases)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    for result in report["results"]:
        if not result["ok"] or result["type"] == "role" and result["actual"][:1] != result["expected"]:
            print(result["id"], result["query"], "→", result["actual"], "ожидалось", result["expected"])
