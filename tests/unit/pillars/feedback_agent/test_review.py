from agentos.pillars.feedback_agent.review import (
    MAX_REVIEW_DIFF_BYTES,
    REVIEW_OUTPUT_SCHEMA,
    build_review_prompt,
    parse_review,
)

CRITERIA = ("adds a greeting", "keeps tests green")


def answer(*items: tuple[str, str]) -> dict[str, object]:
    return {"criteria": [{"criterion": c, "status": s, "detail": "why"} for c, s in items]}


def test_prompt_cuts_diff_at_200_kib_and_lists_all_paths() -> None:
    assert MAX_REVIEW_DIFF_BYTES == 200 * 1024
    paths = [f"src/file_{i}.py" for i in range(50)]
    diff = b"+" + b"x" * (MAX_REVIEW_DIFF_BYTES + 10) + b"TAIL_MARKER"

    prompt = build_review_prompt(CRITERIA, paths, diff)

    assert prompt.truncated
    assert all(path in prompt.text for path in paths)
    assert all(criterion in prompt.text for criterion in CRITERIA)
    assert "TAIL_MARKER" not in prompt.text
    assert "cut" in prompt.text
    assert prompt.text.count("x") <= MAX_REVIEW_DIFF_BYTES + 200

    small = build_review_prompt(CRITERIA, ["a.py"], b"+hello\n")
    assert not small.truncated
    assert "+hello" in small.text


def test_prompt_is_deterministic() -> None:
    first = build_review_prompt(CRITERIA, ["a.py", "b.py"], b"+x\n")
    assert first == build_review_prompt(CRITERIA, ["a.py", "b.py"], b"+x\n")


def test_parse_accepts_one_verdict_per_criterion() -> None:
    findings = parse_review(
        answer(("keeps tests green", "met"), ("adds a greeting", "not_met")), CRITERIA
    )

    assert findings is not None
    assert [(f.kind, f.criterion, f.status) for f in findings] == [
        ("criterion", "adds a greeting", "not_met"),
        ("criterion", "keeps tests green", "met"),
    ]


def test_parse_rejects_missing_extra_or_duplicate_criteria() -> None:
    assert parse_review(answer(("adds a greeting", "met")), CRITERIA) is None
    assert (
        parse_review(answer(*((c, "met") for c in CRITERIA), ("something else", "met")), CRITERIA)
        is None
    )
    assert (
        parse_review(answer(*((c, "met") for c in CRITERIA), ("adds a greeting", "met")), CRITERIA)
        is None
    )


def test_parse_rejects_non_schema_output() -> None:
    assert REVIEW_OUTPUT_SCHEMA["type"] == "object"
    assert parse_review(None, CRITERIA) is None
    assert parse_review({"criteria": "all good"}, CRITERIA) is None
    assert parse_review({**answer(*((c, "met") for c in CRITERIA)), "extra": 1}, CRITERIA) is None
    assert parse_review(answer(*((c, "maybe") for c in CRITERIA)), CRITERIA) is None
