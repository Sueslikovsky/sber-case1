"""Every decision has exactly one correct option, including after reordering."""

import trajectory
from catalogue import BY_ID
from interview import Interview, Result, Suggestion


def test_all_questions_are_scored():
    for key, case in trajectory.PRACTICE.items():
        assert case["prompt"].strip().endswith("?"), key
        choices = case["choices"]
        assert len(choices) == len({c["text"].strip() for c in choices}) == 3, key
        assert all(type(c["correct"]) is bool for c in choices), key
        assert sum(c["correct"] for c in choices) == 1, key
        assert all(c["feedback"].strip() for c in choices), key


def test_feedback_and_correctness_follow_answer_in_all_roles():
    for role_id, role in BY_ID.items():
        selection = Suggestion(id=str(role_id), title=role.title, why="...", next=role.step)
        plan = trajectory.build_plan(Interview(finish=True), Result(roles=[selection]))
        for task in plan["tracks"][0]["scene"]:
            case = next(v for v in trajectory.PRACTICE.values() if task["prompt"].endswith(v["prompt"]))
            by_text = {v["text"]: v for v in case["choices"]}
            assert len(task["choices"]) == len(by_text)
            for choice in task["choices"]:
                assert choice["correct"] is by_text[choice["text"]]["correct"]
                assert choice["feedback"] == by_text[choice["text"]]["feedback"]
