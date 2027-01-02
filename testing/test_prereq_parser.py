import json

import pytest

from ingest.prereq_parser import (
    audit_catalog,
    evaluate_ast,
    grade_satisfies,
    load_overrides,
    parse_prereq_to_ast,
)


def course(code: str, min_grade: str = "D") -> dict:
    return {
        "node_type": "COURSE_CHECK",
        "course_code": code,
        "min_grade": min_grade,
    }


def manual(text: str) -> dict:
    return {
        "node_type": "MANUAL_APPROVAL",
        "raw_text": text,
    }


def logic(op: str, *children: dict) -> dict:
    return {
        "node_type": op,
        "children": list(children),
    }


def collect_manual_texts(node: dict) -> list[str]:
    if node.get("node_type") == "MANUAL_APPROVAL":
        return [node.get("raw_text", "")]
    texts = []
    for child in node.get("children", []):
        texts.extend(collect_manual_texts(child))
    return texts


@pytest.mark.parametrize("raw", ["", "   ", "N/A", "n/a", None])
def test_empty_and_na_return_none_node(raw):
    assert parse_prereq_to_ast(raw) == {"node_type": "NONE"}


def test_shorthand_chains_and_implicit_and():
    assert parse_prereq_to_ast("CMPT 101, 103, or 200") == logic(
        "OR",
        course("CMPT 101"),
        course("CMPT 103"),
        course("CMPT 200"),
    )
    assert parse_prereq_to_ast("STAT 151, 161, 252") == logic(
        "AND",
        course("STAT 151"),
        course("STAT 161"),
        course("STAT 252"),
    )


def test_slashes_and_grouping():
    assert parse_prereq_to_ast("MATH 114 / 115 or 120 / 125") == logic(
        "OR",
        course("MATH 114"),
        course("MATH 115"),
        course("MATH 120"),
        course("MATH 125"),
    )
    assert parse_prereq_to_ast("MATH 114 / 115 and STAT 151") == logic(
        "AND",
        logic("OR", course("MATH 114"), course("MATH 115")),
        course("STAT 151"),
    )


def test_parentheses_and_cmpt_355():
    assert parse_prereq_to_ast("(CMPT 101 or CMPT 103) and (MATH 114 or MATH 120)") == logic(
        "AND",
        logic("OR", course("CMPT 101"), course("CMPT 103")),
        logic("OR", course("MATH 114"), course("MATH 120")),
    )
    raw_355 = (
        "Minimum grades of C- in either (CMPT 200 and STAT 265) or "
        "(CMPT 201 and one of CMPT 272 or MATH 200)."
    )
    assert parse_prereq_to_ast(raw_355) == logic(
        "OR",
        logic("AND", course("CMPT 200", "C-"), course("STAT 265", "C-")),
        logic(
            "AND",
            course("CMPT 201", "C-"),
            logic("OR", course("CMPT 272", "C-"), course("MATH 200", "C-")),
        ),
    )


def test_leading_grade_scopes_and_cmpt_315():
    assert parse_prereq_to_ast("A minimum grade of C- in CMPT 101 or ENCP 100") == logic(
        "OR",
        course("CMPT 101", "C-"),
        course("ENCP 100", "C-"),
    )
    assert parse_prereq_to_ast("Minimum grade of C in CMPT 201, CMPT 204, and MATH 114") == logic(
        "AND",
        course("CMPT 201", "C"),
        course("CMPT 204", "C"),
        course("MATH 114", "C"),
    )
    assert parse_prereq_to_ast("Minimum grade of C- in CMPT 291 and CMPT 305.") == logic(
        "AND",
        course("CMPT 291", "C-"),
        course("CMPT 305", "C-"),
    )


def test_plural_grades_and_note_stripping_cmpt_204():
    raw_204 = (
        "Minimum grades of C- in CMPT 200 and MATH 114 and one of CMPT 272 or "
        "MATH 200 (Note: CMPT 272 is preferred to MATH 200)."
    )
    assert parse_prereq_to_ast(raw_204) == logic(
        "AND",
        course("CMPT 200", "C-"),
        course("MATH 114", "C-"),
        logic("OR", course("CMPT 272", "C-"), course("MATH 200", "C-")),
    )


def test_multiple_grade_scopes():
    assert parse_prereq_to_ast("Minimum grade of C- in CMPT 395 and C in CMPT 201.") == logic(
        "AND",
        course("CMPT 395", "C-"),
        course("CMPT 201", "C"),
    )
    raw_acct_324 = (
        "(MGTS 103 OR STAT 151 OR STAT 161) and a minimum grade of C- in "
        "(ACCT 222 or ACCT 322 or ACCT 218)."
    )
    assert parse_prereq_to_ast(raw_acct_324) == logic(
        "AND",
        logic("OR", course("MGTS 103"), course("STAT 151"), course("STAT 161")),
        logic(
            "OR",
            course("ACCT 222", "C-"),
            course("ACCT 322", "C-"),
            course("ACCT 218", "C-"),
        ),
    )


def test_trailing_grades():
    assert parse_prereq_to_ast(
        "CMPT 103 with a minimum grade of B and CMPT 200 with a minimum grade of C-"
    ) == logic(
        "AND",
        course("CMPT 103", "B"),
        course("CMPT 200", "C-"),
    )
    assert parse_prereq_to_ast("CMPT 103 with a minimum grade of B or better and CMPT 200") == logic(
        "AND",
        course("CMPT 103", "B"),
        course("CMPT 200", "D"),
    )


def test_one_of_and_either_grouping_preserved():
    assert parse_prereq_to_ast("One of CMPT 101, CMPT 103, or CMPT 114") == logic(
        "OR",
        course("CMPT 101"),
        course("CMPT 103"),
        course("CMPT 114"),
    )
    assert parse_prereq_to_ast("One of CMPT 101 or 103, and one of MATH 114 or 120") == logic(
        "AND",
        logic("OR", course("CMPT 101"), course("CMPT 103")),
        logic("OR", course("MATH 114"), course("MATH 120")),
    )
    assert parse_prereq_to_ast("Either CMPT 200 or CMPT 201, and STAT 151") == logic(
        "AND",
        logic("OR", course("CMPT 200"), course("CMPT 201")),
        course("STAT 151"),
    )
    assert parse_prereq_to_ast(
        "Minimum grades of C- in CMPT 201, MATH 114, and in either MATH 120 or 125."
    ) == logic(
        "AND",
        course("CMPT 201", "C-"),
        course("MATH 114", "C-"),
        logic("OR", course("MATH 120", "C-"), course("MATH 125", "C-")),
    )


def test_semicolons_and_precedence():
    assert parse_prereq_to_ast("CMPT 201, CMPT 204; MATH 114 or MATH 125; and STAT 151") == logic(
        "AND",
        course("CMPT 201"),
        course("CMPT 204"),
        logic("OR", course("MATH 114"), course("MATH 125")),
        course("STAT 151"),
    )
    assert parse_prereq_to_ast("ARTE 202 or ARTE 224; or consent of department.") == logic(
        "OR",
        course("ARTE 202"),
        course("ARTE 224"),
        manual("consent of department."),
    )
    ambig_warnings = []
    ambig_ast = parse_prereq_to_ast(
        "CMPT 101 and CMPT 103 or CMPT 114 and CMPT 115",
        warnings_out=ambig_warnings,
    )
    assert ambig_ast["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in ambig_warnings)
    assert evaluate_ast(ambig_ast, {"CMPT 101": "A", "CMPT 103": "A"})["satisfied"] is False

    assert parse_prereq_to_ast("(CMPT 101 and CMPT 103) or (CMPT 114 and CMPT 115)") == logic(
        "OR",
        logic("AND", course("CMPT 101"), course("CMPT 103")),
        logic("AND", course("CMPT 114"), course("CMPT 115")),
    )


def test_manual_approval_and_word_boundary_regressions():
    assert parse_prereq_to_ast("Consent of department.") == manual("Consent of department.")

    mixed_103 = (
        "A minimum grade of C- in CMPT 101 or ENCP 100 or "
        "three credits of intermediate CSE including CSE 2120."
    )
    ast_103 = parse_prereq_to_ast(mixed_103)
    assert ast_103 == logic(
        "OR",
        course("CMPT 101", "C-"),
        course("ENCP 100", "C-"),
        manual("three credits of intermediate CSE including CSE 2120."),
    )
    # Ensure 4-digit CSE 2120 was not misparsed as CSE 212
    assert "CSE 2120" in collect_manual_texts(ast_103)[0]

    # Ensure "Major" is not split at "or" and no __GRADE_ tag leaks
    ast_major = parse_prereq_to_ast("Admission to the Computing Science Major, and CMPT 200.")
    assert ast_major == logic(
        "AND",
        manual("Admission to the Computing Science Major"),
        course("CMPT 200"),
    )
    for text in collect_manual_texts(ast_major) + collect_manual_texts(ast_103):
        assert "__GRADE_" not in text



GRADE_ORDER = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F"]


@pytest.mark.parametrize("idx", range(len(GRADE_ORDER) - 1))
def test_evaluate_ast_adjacent_grade_order(idx):
    higher = GRADE_ORDER[idx]
    lower = GRADE_ORDER[idx + 1]
    node = course("CMPT 200", min_grade=higher)

    assert evaluate_ast(node, {"CMPT 200": higher})["satisfied"] is True
    res_lower = evaluate_ast(node, {"CMPT 200": lower})
    assert res_lower["satisfied"] is False
    assert res_lower["missing"] == ["CMPT 200"]

    node_lower = course("CMPT 200", min_grade=lower)
    assert evaluate_ast(node_lower, {"CMPT 200": higher})["satisfied"] is True


def test_evaluate_cmpt_315():
    ast = parse_prereq_to_ast("Minimum grade of C- in CMPT 291 and CMPT 305.")

    res_pass = evaluate_ast(ast, {"CMPT 291": "C-", "CMPT 305": "B"})
    assert res_pass["satisfied"] is True
    assert res_pass["missing"] == []
    assert isinstance(res_pass["reason"], str) and res_pass["reason"]

    res_missing_one = evaluate_ast(ast, {"CMPT 291": "A"})
    assert res_missing_one["satisfied"] is False
    assert res_missing_one["missing"] == ["CMPT 305"]

    res_low_grade = evaluate_ast(ast, {"CMPT 291": "D+", "CMPT 305": "C-"})
    assert res_low_grade["satisfied"] is False
    assert res_low_grade["missing"] == ["CMPT 291"]

    res_missing_both = evaluate_ast(ast, {})
    assert res_missing_both["satisfied"] is False
    assert res_missing_both["missing"] == ["CMPT 291", "CMPT 305"]


def test_evaluate_c_minus_scope():
    ast = parse_prereq_to_ast("A minimum grade of C- in CMPT 101 or ENCP 100")

    assert evaluate_ast(ast, {"ENCP 100": "C-"})["satisfied"] is True
    assert evaluate_ast(ast, {"CMPT 101": "B+"})["satisfied"] is True

    res_low = evaluate_ast(ast, {"CMPT 101": "D+"})
    assert res_low["satisfied"] is False
    assert res_low["missing"] == ["CMPT 101", "ENCP 100"]

    res_empty = evaluate_ast(ast, {})
    assert res_empty["satisfied"] is False
    assert res_empty["missing"] == ["CMPT 101", "ENCP 100"]


def test_evaluate_one_of_grouping():
    ast = parse_prereq_to_ast("One of CMPT 101 or 103, and one of MATH 114 or 120")

    res_partial = evaluate_ast(ast, {"CMPT 101": "A"})
    assert res_partial["satisfied"] is False
    assert res_partial["missing"] == ["MATH 114", "MATH 120"]

    res_pass = evaluate_ast(ast, {"CMPT 101": "D", "MATH 120": "C"})
    assert res_pass["satisfied"] is True
    assert res_pass["missing"] == []

    res_fail_second = evaluate_ast(ast, {"CMPT 103": "B", "MATH 114": "F"})
    assert res_fail_second["satisfied"] is False
    assert res_fail_second["missing"] == ["MATH 114", "MATH 120"]


def test_evaluate_consent_and_mixed_or():
    consent_ast = parse_prereq_to_ast("Consent of department.")
    res_consent = evaluate_ast(consent_ast, {"CMPT 101": "A+"})
    assert res_consent["satisfied"] is False
    assert res_consent["missing"] == ["Consent of department."]
    assert "Consent of department." in res_consent["reason"]

    mixed_ast = parse_prereq_to_ast(
        "A minimum grade of C- in CMPT 101 or ENCP 100 or "
        "three credits of intermediate CSE including CSE 2120."
    )
    assert evaluate_ast(mixed_ast, {"CMPT 101": "C-"})["satisfied"] is True
    res_mixed_fail = evaluate_ast(mixed_ast, {})
    assert res_mixed_fail["satisfied"] is False
    assert res_mixed_fail["missing"] == [
        "CMPT 101",
        "ENCP 100",
        "three credits of intermediate CSE including CSE 2120.",
    ]


def test_evaluate_empty_na_and_edge_cases():
    for raw in ["", "N/A", "n/a"]:
        res = evaluate_ast(parse_prereq_to_ast(raw), {})
        assert res["satisfied"] is True
        assert res["missing"] == []
        assert res["in_progress"] == []
        assert res["reason"]

    for empty_node in [{"node_type": "NONE"}, None, {}, {"node_type": "AND", "children": []}]:
        res = evaluate_ast(empty_node, {})
        assert res["satisfied"] is True
        assert res["missing"] == []
        assert res["in_progress"] == []

    # Normalized taken keys and grade strings
    ast = parse_prereq_to_ast("Minimum grade of C- in CMPT 291 and CMPT 305.")
    assert evaluate_ast(ast, {"cmpt  291": " c- ", "CMPT 305": "b"})["satisfied"] is True

    # Unrecognized grade letter like "W" (withdrawn) is not satisfied
    res_w = evaluate_ast(course("CMPT 200", "D"), {"CMPT 200": "W"})
    assert res_w["satisfied"] is False
    assert res_w["missing"] == ["CMPT 200"]



def test_parse_cr_and_unicode_dash_and_at_least_grades():
    assert parse_prereq_to_ast("Minimum grade of CR in NURS 145.") == course("NURS 145", "CR")
    assert parse_prereq_to_ast("Minimum of C- in BCSC 313 or CR in BCSC 397.") == logic(
        "OR",
        course("BCSC 313", "C-"),
        course("BCSC 397", "CR"),
    )
    assert parse_prereq_to_ast("A minimum grade of C\u2013 in CHEM 211") == course("CHEM 211", "C-")
    assert parse_prereq_to_ast("At least a C- in BCSC 102") == course("BCSC 102", "C-")
    assert parse_prereq_to_ast("credit in DESN 290") == course("DESN 290", "CR")


@pytest.mark.parametrize("taken_grade,expected", [
    ("CR", True),
    ("TR", True),
    ("D", True),
    ("C-", True),
    ("A+", True),
    ("F", False),
    ("NC", False),
    ("NCR", False),
    ("W", False),
    ("AU", False),
    ("AW", False),
    ("IN", False),
])
def test_evaluate_min_grade_cr(taken_grade, expected):
    node = course("NURS 145", "CR")
    res = evaluate_ast(node, {"NURS 145": taken_grade})
    assert res["satisfied"] is expected
    assert res["in_progress"] == []


@pytest.mark.parametrize("taken_grade", ["CR", "TR"])
def test_evaluate_cr_and_tr_against_letter_thresholds(taken_grade):
    for passing_req in ["D", "D+", "C-"]:
        res = evaluate_ast(course("CMPT 200", passing_req), {"CMPT 200": taken_grade})
        assert res["satisfied"] is True
        assert res["missing"] == []
    for higher_req in ["C", "B", "A"]:
        res = evaluate_ast(course("CMPT 200", higher_req), {"CMPT 200": taken_grade})
        assert res["satisfied"] is False
        assert res["missing"] == ["CMPT 200"]


def test_evaluate_in_progress_ip_handling():
    ast_and = parse_prereq_to_ast("Minimum grade of C- in CMPT 291 and CMPT 305.")

    strict_res = evaluate_ast(ast_and, {"CMPT 291": "C-", "CMPT 305": "IP"})
    assert strict_res["satisfied"] is False
    assert strict_res["missing"] == ["CMPT 305"]
    assert strict_res["in_progress"] == ["CMPT 305"]

    lenient_res = evaluate_ast(
        ast_and,
        {"CMPT 291": "C-", "CMPT 305": "IP"},
        allow_in_progress=True,
    )
    assert lenient_res["satisfied"] is True
    assert lenient_res["missing"] == []
    assert lenient_res["in_progress"] == ["CMPT 305"]

    # OR prefers a fully completed branch over an IP branch
    ast_or = parse_prereq_to_ast("CMPT 101 or ENCP 100")
    or_res = evaluate_ast(
        ast_or,
        {"CMPT 101": "IP", "ENCP 100": "B"},
        allow_in_progress=True,
    )
    assert or_res["satisfied"] is True
    assert or_res["in_progress"] == []



def level_check(
    departments: list[str],
    min_level: int,
    max_level: int,
    count: int = 1,
    min_grade: str = "D",
    exclude: list[str] | None = None,
) -> dict:
    return {
        "node_type": "LEVEL_CHECK",
        "departments": departments,
        "min_level": min_level,
        "max_level": max_level,
        "count": count,
        "min_grade": min_grade,
        "exclude": exclude or [],
    }


def credit_check(
    min_credits: float,
    departments: list[str] | None = None,
    min_level: int | None = None,
    max_level: int | None = None,
    min_grade: str = "D",
    exclude: list[str] | None = None,
) -> dict:
    return {
        "node_type": "CREDIT_CHECK",
        "min_credits": min_credits,
        "departments": departments or [],
        "min_level": min_level,
        "max_level": max_level,
        "min_grade": min_grade,
        "exclude": exclude or [],
    }


def at_least_n(count: int, *children: dict) -> dict:
    return {
        "node_type": "AT_LEAST_N",
        "count": count,
        "children": list(children),
    }


def test_parse_level_check_cases():
    # CMPT 311
    raw_311 = (
        "Minimum grade of C- in any 200-level course "
        "(Note: this is a third year course, It is recommended that students taking this course "
        "have at least 48 credits in their program of study)."
    )
    assert parse_prereq_to_ast(raw_311) == level_check([], 200, 299, 1, "C-")

    # CMPT 491
    assert parse_prereq_to_ast(
        "Minimum grades of C- in STAT 151, CMPT 291, and in a 300-level CMPT course."
    ) == logic(
        "AND",
        course("STAT 151", "C-"),
        course("CMPT 291", "C-"),
        level_check(["CMPT"], 300, 399, 1, "C-"),
    )

    # CMPT 455
    raw_455 = (
        "Minimum grades of C- in (CMPT 340 and STAT 151), or (MATH 335 and CMPT 200), "
        "or (one of MATH 120 or MATH 125 and STAT 266 and a 300-level CMPT not including CMPT 310)."
    )
    assert parse_prereq_to_ast(raw_455) == logic(
        "OR",
        logic("AND", course("CMPT 340", "C-"), course("STAT 151", "C-")),
        logic("AND", course("MATH 335", "C-"), course("CMPT 200", "C-")),
        logic(
            "AND",
            logic("OR", course("MATH 120", "C-"), course("MATH 125", "C-")),
            course("STAT 266", "C-"),
            level_check(["CMPT"], 300, 399, 1, "C-", ["CMPT 310"]),
        ),
    )

    # CMPT 230
    assert parse_prereq_to_ast(
        "Minimum grade of C- in any CMPT or ENGL course or in either PSYC 104 or PSYC 105."
    ) == logic(
        "OR",
        level_check(["CMPT", "ENGL"], 100, 999, 1, "C-"),
        course("PSYC 104", "C-"),
        course("PSYC 105", "C-"),
    )

    # Range and inverted phrasing
    assert parse_prereq_to_ast("any 100-200 level BCSC course") == level_check(
        ["BCSC"], 100, 299, 1, "D"
    )
    assert parse_prereq_to_ast("a 100-level course in ANTH") == level_check(
        ["ANTH"], 100, 199, 1, "D"
    )
    assert parse_prereq_to_ast(
        "Minimum grades of C- in a 200-level CHEM course and a 200-level EASC course."
    ) == logic(
        "AND",
        level_check(["CHEM"], 200, 299, 1, "C-"),
        level_check(["EASC"], 200, 299, 1, "C-"),
    )


def test_evaluate_level_check():
    node = level_check(["CMPT"], 300, 399, 1, "C-", ["CMPT 310"])
    # Excluded course does not satisfy
    res_excl = evaluate_ast(node, {"CMPT 310": "A+"})
    assert res_excl["satisfied"] is False
    assert res_excl["missing"]

    # Wrong level / wrong dept / low grade do not satisfy
    assert evaluate_ast(node, {"CMPT 200": "A", "MATH 335": "A", "CMPT 305": "D+"})["satisfied"] is False

    # Valid 300-level CMPT with C- satisfies
    assert evaluate_ast(node, {"CMPT 310": "A", "CMPT 305": "C-"})["satisfied"] is True

    # In-progress behavior
    assert evaluate_ast(node, {"CMPT 305": "IP"})["satisfied"] is False
    res_ip = evaluate_ast(node, {"CMPT 305": "IP"}, allow_in_progress=True)
    assert res_ip["satisfied"] is True
    assert res_ip["in_progress"] == ["CMPT 305"]


def test_parse_credit_check_cases():
    assert parse_prereq_to_ast("Completion of 30 credits.") == credit_check(30.0)
    assert parse_prereq_to_ast("A minimum of 45 credits or consent of the department.") == logic(
        "OR",
        credit_check(45.0),
        manual("consent of the department."),
    )
    assert parse_prereq_to_ast(
        "Minimum grades of C- in 9 credits of CRWR courses and consent of the department."
    ) == logic(
        "AND",
        credit_check(9.0, ["CRWR"], min_grade="C-"),
        manual("consent of the department."),
    )
    assert parse_prereq_to_ast(
        "Minimum grades of C- in 6 credits of 300-level ANTH and consent of the department."
    ) == logic(
        "AND",
        credit_check(6.0, ["ANTH"], 300, 399, "C-"),
        manual("consent of the department."),
    )
    assert parse_prereq_to_ast(
        "3 credits of ENGL (not including ENGL 108 or ENGL 111 or ENGL 211)"
    ) == credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"])
    assert parse_prereq_to_ast("Three credits of ENGL") == credit_check(3.0, ["ENGL"])

    # High school CSE 2120 phrase must still remain MANUAL_APPROVAL
    ast_103 = parse_prereq_to_ast(
        "A minimum grade of C- in CMPT 101 or ENCP 100 or "
        "three credits of intermediate CSE including CSE 2120."
    )
    assert ast_103 == logic(
        "OR",
        course("CMPT 101", "C-"),
        course("ENCP 100", "C-"),
        manual("three credits of intermediate CSE including CSE 2120."),
    )


def test_evaluate_credit_check():
    node = credit_check(6.0, ["ENGL"], exclude=["ENGL 108"], min_grade="C-")
    taken = {"ENGL 108": "A", "ENGL 102": "C-", "ENGL 103": "D+", "ENGL 219": "B"}
    res_pass = evaluate_ast(node, taken)
    assert res_pass["satisfied"] is True
    assert res_pass["missing"] == []

    # Custom 1.5-credit courses fall short of 6.0
    res_short = evaluate_ast(
        node,
        {"ENGL 102": "C-", "ENGL 219": "B"},
        course_credits={"ENGL 102": 1.5, "ENGL 219": 3.0},
    )
    assert res_short["satisfied"] is False
    assert res_short["missing"]

    # IP courses with allow_in_progress=True
    res_ip = evaluate_ast(
        node,
        {"ENGL 102": "C-", "ENGL 219": "IP"},
        allow_in_progress=True,
    )
    assert res_ip["satisfied"] is True
    assert res_ip["in_progress"] == ["ENGL 219"]


def test_parse_at_least_n_cases():
    assert parse_prereq_to_ast(
        "Minimum grade of C- in two of the following: BCSC 340, BCSC 440, BCSC 441, BCSC 411."
    ) == at_least_n(
        2,
        course("BCSC 340", "C-"),
        course("BCSC 440", "C-"),
        course("BCSC 441", "C-"),
        course("BCSC 411", "C-"),
    )

    assert parse_prereq_to_ast(
        "A minimum grade of C- in any two of BIOL 310, BIOL 312, BIOL 314, or BIOL 422, "
        "and consent of the department."
    ) == logic(
        "AND",
        at_least_n(
            2,
            course("BIOL 310", "C-"),
            course("BIOL 312", "C-"),
            course("BIOL 314", "C-"),
            course("BIOL 422", "C-"),
        ),
        manual("consent of the department."),
    )

    raw_mark = (
        "MARK 310; MARK 312; two of: MARK 403, MARK 412 or MARK 416; "
        "and two of: MARK 414, MARK 418, MARK 420."
    )
    assert parse_prereq_to_ast(raw_mark) == logic(
        "AND",
        course("MARK 310", "D"),
        course("MARK 312", "D"),
        at_least_n(2, course("MARK 403"), course("MARK 412"), course("MARK 416")),
        at_least_n(2, course("MARK 414"), course("MARK 418"), course("MARK 420")),
    )

    raw_426 = (
        "Minimum of C- in two of the following; BCSC 205, BCSC 312, BCSC 313 or CR in BCSC 397."
    )
    assert parse_prereq_to_ast(raw_426) == at_least_n(
        2,
        course("BCSC 205", "C-"),
        course("BCSC 312", "C-"),
        course("BCSC 313", "C-"),
        course("BCSC 397", "CR"),
    )


def test_evaluate_at_least_n():
    node = at_least_n(
        2,
        course("BCSC 340", "C-"),
        course("BCSC 440", "C-"),
        course("BCSC 441", "C-"),
    )
    assert evaluate_ast(node, {})["satisfied"] is False
    res_one = evaluate_ast(node, {"BCSC 340": "A"})
    assert res_one["satisfied"] is False
    assert res_one["missing"] == ["BCSC 440", "BCSC 441"]

    res_two = evaluate_ast(node, {"BCSC 340": "A", "BCSC 440": "C-"})
    assert res_two["satisfied"] is True
    assert res_two["missing"] == []

    # Prefers completed courses over IP when 2 completed already satisfy
    res_pref = evaluate_ast(
        node,
        {"BCSC 340": "A", "BCSC 440": "C-", "BCSC 441": "IP"},
        allow_in_progress=True,
    )
    assert res_pref["satisfied"] is True
    assert res_pref["in_progress"] == []

    # Uses IP only when needed to reach count
    res_uses_ip = evaluate_ast(
        node,
        {"BCSC 340": "A", "BCSC 441": "IP"},
        allow_in_progress=True,
    )
    assert res_uses_ip["satisfied"] is True
    assert res_uses_ip["in_progress"] == ["BCSC 441"]


def test_quick_normalization_wins():
    assert parse_prereq_to_ast("ECCS 102, plus a minimum grade of C in ECCS 120") == logic(
        "AND",
        course("ECCS 102", "D"),
        course("ECCS 120", "C"),
    )
    assert parse_prereq_to_ast(
        "ACCT 316; ACCT 350 or ACCT 442 are strongly recommended for this course."
    ) == course("ACCT 316", "D")
    assert parse_prereq_to_ast("at least (BIOL 310 or BIOL 312)") == logic(
        "OR",
        course("BIOL 310", "D"),
        course("BIOL 312", "D"),
    )



def test_layer1_curated_override_map_and_deepcopy():
    raw_cmpt_272 = (
        "A minimum grade of C- in CMPT 101 or CMPT 103 or CMPT 200 "
        "and a minimum grade of C- in MATH 114 and C- in MATH 120 or MATH 125."
    )
    warnings = []
    ast = parse_prereq_to_ast(raw_cmpt_272, course_code="CMPT 272", warnings_out=warnings)
    assert ast == logic(
        "AND",
        logic("OR", course("CMPT 101", "C-"), course("CMPT 103", "C-"), course("CMPT 200", "C-")),
        course("MATH 114", "C-"),
        logic("OR", course("MATH 120", "C-"), course("MATH 125", "C-")),
    )
    assert warnings == []

    # Mutating returned AST must not mutate cached override
    ast["children"].append(course("FAKE 999"))
    ast_again = parse_prereq_to_ast(raw_cmpt_272, course_code="CMPT 272")
    assert len(ast_again["children"]) == 3

    # Custom override map lookup by normalized raw and by course_code
    custom_overrides = {
        "by_raw": {"custom   raw  string": course("STAT 151", "C-")},
        "by_course": {"TEST 999": course("CMPT 101", "B")},
    }
    assert parse_prereq_to_ast("  CUSTOM RAW string ", overrides=custom_overrides) == course(
        "STAT 151", "C-"
    )
    assert parse_prereq_to_ast("Anything", course_code="test 999", overrides=custom_overrides) == course(
        "CMPT 101", "B"
    )
    loaded = load_overrides()
    assert "by_raw" in loaded
    loaded["by_raw"].clear()
    loaded["by_course"]["INJECTED 999"] = course("FAKE 999")
    loaded_again = load_overrides()
    assert len(loaded_again["by_raw"]) >= 1
    assert "INJECTED 999" not in loaded_again["by_course"]


def test_layer2_catalog_validation_keeps_legacy_code_and_warns():
    warnings = []
    ast = parse_prereq_to_ast(
        "ACCT 222 or ACCT 322",
        course_code="ACCT 400",
        known_courses={"ACCT 222"},
        warnings_out=warnings,
    )
    assert ast == logic("OR", course("ACCT 222"), course("ACCT 322"))
    assert len(warnings) == 1
    assert warnings[0]["kind"] == "UNKNOWN_COURSE_CODE"
    assert warnings[0]["course_code"] == "ACCT 400"
    assert warnings[0]["unknown_course_code"] == "ACCT 322"

    # Also validates excluded course codes inside LEVEL_CHECK and CREDIT_CHECK
    lvl_warnings = []
    parse_prereq_to_ast(
        "a 300-level CMPT course not including CMPT 399",
        course_code="CMPT 490",
        known_courses={"CMPT 490"},
        warnings_out=lvl_warnings,
    )
    assert len(lvl_warnings) == 1
    assert lvl_warnings[0]["kind"] == "UNKNOWN_COURSE_CODE"
    assert lvl_warnings[0]["course_code"] == "CMPT 490"
    assert lvl_warnings[0]["unknown_course_code"] == "CMPT 399"

    cr_warnings = []
    parse_prereq_to_ast(
        "3 credits of ENGL (not including ENGL 198)",
        course_code="ENGL 200",
        known_courses={"ENGL 200"},
        warnings_out=cr_warnings,
    )
    assert len(cr_warnings) == 1
    assert cr_warnings[0]["kind"] == "UNKNOWN_COURSE_CODE"
    assert cr_warnings[0]["course_code"] == "ENGL 200"
    assert cr_warnings[0]["unknown_course_code"] == "ENGL 198"


def test_layer3_adjacent_course_heuristic_and_warning():
    warnings_short = []
    assert parse_prereq_to_ast("CMPT 272 276", warnings_out=warnings_short) == logic(
        "AND",
        course("CMPT 272", "D"),
        course("CMPT 276", "D"),
    )
    assert any(w["kind"] == "HEURISTIC_ADJACENT_COURSES" for w in warnings_short)

    warnings_full = []
    assert parse_prereq_to_ast("ACUP 101 ACUP 104", warnings_out=warnings_full) == logic(
        "AND",
        course("ACUP 101", "D"),
        course("ACUP 104", "D"),
    )
    assert any(w["kind"] == "HEURISTIC_ADJACENT_COURSES" for w in warnings_full)


def test_layer4_ambiguity_warning_and_audit_catalog(tmp_path):
    # No false positives on unambiguous grade/slash/quantifier inputs
    for clear_raw in [
        "CMPT 103 with a minimum grade of B or better and CMPT 200.",
        "MATH 114 / 115 and STAT 151.",
        "Minimum grade of C- in two of BCSC 340, BCSC 440, BCSC 441 and consent of the department.",
    ]:
        clear_warnings = []
        parse_prereq_to_ast(clear_raw, warnings_out=clear_warnings)
        assert [w for w in clear_warnings if w["kind"] == "AMBIGUOUS_PRECEDENCE"] == []

    # No false negatives even when parens, editorial notes, or semicolons are present;
    # all unparenthesized mixed AND/OR expressions fail closed to MANUAL_APPROVAL.
    for ambig_raw in [
        "MSYS 200 and minimum grade of C- in ACCT 222 or ACCT 322.",
        "CMPT 101 or CMPT 103 and MATH 114 (Note: CMPT 103 is preferred).",
        "(CMPT 101 or CMPT 103) and MATH 114 or STAT 151.",
        "CMPT 101; CMPT 200 or CMPT 201 and MATH 114.",
    ]:
        ambig_warnings = []
        ambig_ast = parse_prereq_to_ast(ambig_raw, warnings_out=ambig_warnings)
        assert len([w for w in ambig_warnings if w["kind"] == "AMBIGUOUS_PRECEDENCE"]) == 1
        assert len(collect_manual_texts(ambig_ast)) >= 1

    sample_catalog = {
        "CMPT 101": {"Prerequisites": "N/A"},
        "CMPT 272": {
            "Prerequisites": (
                "A minimum grade of C- in CMPT 101 or CMPT 103 or CMPT 200 "
                "and a minimum grade of C- in MATH 114 and C- in MATH 120 or MATH 125."
            )
        },
        "ACCT 430": {"Prerequisites": "MSYS 200 and minimum grade of C- in ACCT 222 or ACCT 322."},
        "ACUP 112": {"Prerequisites": "ACUP 101 ACUP 104"},
        "CMPT 399": {"Prerequisites": "Consent of the department."},
    }
    log_path = tmp_path / "warnings.json"
    report = audit_catalog(sample_catalog, warning_log_path=log_path)

    assert report["total_courses"] == 5
    assert report["non_na_courses"] == 4
    assert report["pure_structured_asts"] == 2
    assert report["courses_with_manual_approval"] == 2
    assert report["manual_approval_nodes"] == 2
    assert report["override_hits"] == 1
    assert report["warning_counts"] == {
        "UNKNOWN_COURSE_CODE": 7,
        "AMBIGUOUS_PRECEDENCE": 1,
        "HEURISTIC_ADJACENT_COURSES": 1,
    }
    assert all(
        {"kind", "course_code", "raw", "detail"} <= set(w.keys())
        for w in report["warnings"]
    )
    assert all(
        w["course_code"] in sample_catalog for w in report["warnings"]
    )
    assert log_path.exists()
    written = json.loads(log_path.read_text(encoding="utf-8"))
    assert written["warning_counts"] == report["warning_counts"]

    # Whitespace-only strings are not non-N/A; by_course override on N/A is counted.
    edge_catalog = {
        "BLANK 100": {"Prerequisites": "   "},
        "OVER 100": {"Prerequisites": "N/A"},
    }
    edge_overrides = {
        "by_raw": {},
        "by_course": {"OVER 100": course("BLANK 100", "D")},
    }
    edge_report = audit_catalog(edge_catalog, overrides=edge_overrides)
    assert edge_report["total_courses"] == 2
    assert edge_report["non_na_courses"] == 0
    assert edge_report["pure_structured_asts"] == 1
    assert edge_report["courses_with_manual_approval"] == 0
    assert edge_report["manual_approval_nodes"] == 0
    assert edge_report["override_hits"] == 1
    assert edge_report["warning_counts"] == {}


def test_at_least_n_never_swallows_adjacent_and_clause():
    raw_biol = "Minimum grade of C- in any two of BIOL 310, BIOL 312, or BIOL 314, and CHEM 101."
    ast_biol = parse_prereq_to_ast(raw_biol)
    assert ast_biol == logic(
        "AND",
        at_least_n(
            2,
            course("BIOL 310", "C-"),
            course("BIOL 312", "C-"),
            course("BIOL 314", "C-"),
        ),
        course("CHEM 101", "C-"),
    )
    assert evaluate_ast(ast_biol, {"BIOL 310": "A", "BIOL 312": "A"})["satisfied"] is False
    assert evaluate_ast(
        ast_biol, {"BIOL 310": "A", "BIOL 312": "A", "CHEM 101": "C-"}
    )["satisfied"] is True

    raw_comma_after_or = "any two of BIOL 310, BIOL 312, or BIOL 314, CHEM 101."
    assert parse_prereq_to_ast(raw_comma_after_or) == logic(
        "AND",
        at_least_n(2, course("BIOL 310"), course("BIOL 312"), course("BIOL 314")),
        course("CHEM 101"),
    )

    for suffix, expected_rhs in [
        ("(MATH 114 or MATH 120).", logic("OR", course("MATH 114"), course("MATH 120"))),
        ("MATH 114 / 120.", logic("OR", course("MATH 114"), course("MATH 120"))),
        ("one of MATH 114 or MATH 120.", logic("OR", course("MATH 114"), course("MATH 120"))),
        (
            "two of MATH 114, MATH 120, MATH 125.",
            at_least_n(2, course("MATH 114"), course("MATH 120"), course("MATH 125")),
        ),
    ]:
        ast = parse_prereq_to_ast(f"Two of CMPT 201, CMPT 204, CMPT 291 and {suffix}")
        assert ast == logic(
            "AND",
            at_least_n(2, course("CMPT 201"), course("CMPT 204"), course("CMPT 291")),
            expected_rhs,
        )


def test_lowercase_words_never_become_course_codes_or_heuristics():
    for raw in ["any 200 300 level course", "from 200 CMPT 300"]:
        warnings = []
        ast = parse_prereq_to_ast(raw, warnings_out=warnings)
        assert not any(w["kind"] == "HEURISTIC_ADJACENT_COURSES" for w in warnings)
        assert ast["node_type"] == "MANUAL_APPROVAL"

    # Must not fabricate ANY 200 / ONE 200 / TWO 200 course codes
    for word in ["any", "one", "two"]:
        ast = parse_prereq_to_ast(f"Minimum grade of C- in {word} 200 or 300-level CMPT course.")
        assert f"{word.upper()} 200" not in json.dumps(ast)


def test_parser_rejects_d_minus_without_evaluator_crash():
    for raw in ["Minimum grade of D- in CMPT 101.", "CMPT 101 with a minimum grade of D-"]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert "D-" in ast["raw_text"]
        res = evaluate_ast(ast, {"CMPT 101": "A+"})
        assert res["satisfied"] is False


def test_semicolon_or_preserves_leading_grade_scope_and_quantifier_comma_boundary():
    assert parse_prereq_to_ast("Minimum grade of C- in CMPT 101; or CMPT 103.") == logic(
        "OR",
        course("CMPT 101", "C-"),
        course("CMPT 103", "C-"),
    )
    assert parse_prereq_to_ast("Minimum grade of C- in CMPT 101; CMPT 103; or CMPT 200.") == logic(
        "OR",
        course("CMPT 101", "C-"),
        course("CMPT 103", "C-"),
        course("CMPT 200", "C-"),
    )
    assert parse_prereq_to_ast("Minimum grade of C- in BCSC 100 AND ENGL 102; OR PROW 210.") == logic(
        "OR",
        logic("AND", course("BCSC 100", "C-"), course("ENGL 102", "C-")),
        course("PROW 210", "C-"),
    )

    ast_q = parse_prereq_to_ast("One of CMPT 101 or CMPT 103, STAT 151, and MATH 114.")
    assert ast_q == logic(
        "AND",
        logic("OR", course("CMPT 101"), course("CMPT 103")),
        course("STAT 151"),
        course("MATH 114"),
    )
    assert evaluate_ast(ast_q, {"CMPT 101": "A", "MATH 114": "A"})["satisfied"] is False
    assert evaluate_ast(
        ast_q, {"CMPT 101": "A", "STAT 151": "D", "MATH 114": "D"}
    )["satisfied"] is True


def test_manual_approval_preserves_trailing_grade_text_and_misc_normalizations():
    assert parse_prereq_to_ast("CMPT 101 with a minimum grade of B in the previous term.") == manual(
        "CMPT 101 with a minimum grade of B in the previous term."
    )
    assert parse_prereq_to_ast("CMPT 101 with a B, CMPT 200.") == manual(
        "CMPT 101 with a B, CMPT 200."
    )

    ast_and_or = parse_prereq_to_ast("CMPT 101 and/or CMPT 103")
    assert ast_and_or == logic("OR", course("CMPT 101"), course("CMPT 103"))
    assert evaluate_ast(ast_and_or, {"CMPT 101": "D"})["satisfied"] is True
    assert evaluate_ast(ast_and_or, {"CMPT 103": "D"})["satisfied"] is True

    assert parse_prereq_to_ast("CMPT 200 (Note: see also (MATH 114)).") == course("CMPT 200")
    assert parse_prereq_to_ast(
        "One of the following courses: CMPT 101, CMPT 103, or CMPT 200."
    ) == logic("OR", course("CMPT 101"), course("CMPT 103"), course("CMPT 200"))


def test_dept_lists_exclude_and_and_lowercase_english_words():
    assert parse_prereq_to_ast("6 credits of ANTH and SOCI courses.") == credit_check(
        6.0, ["ANTH", "SOCI"]
    )
    assert parse_prereq_to_ast(
        "6 credits of any combination of ANTH, PSYC, and SOCI."
    ) == credit_check(6.0, ["ANTH", "PSYC", "SOCI"])

    ast_core_open = parse_prereq_to_ast("6 credits of core or open courses.")
    assert ast_core_open == logic(
        "OR",
        manual("6 credits of core"),
        manual("open courses."),
    )
    assert "CORE" not in json.dumps(ast_core_open)
    assert "OPEN" not in json.dumps(ast_core_open)
    assert parse_prereq_to_ast("any arts or fine course.") == manual(
        "any arts or fine course."
    )


def test_or_higher_and_multi_level_or_keep_department_restriction():
    ast_higher_lvl = parse_prereq_to_ast("Minimum grade of C- in a 300-level or higher CMPT course.")
    assert ast_higher_lvl == level_check(["CMPT"], 300, 999, 1, "C-")
    assert evaluate_ast(ast_higher_lvl, {"ENGL 301": "A+"})["satisfied"] is False
    assert evaluate_ast(ast_higher_lvl, {"CMPT 305": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_higher_lvl, {"CMPT 491": "C-"})["satisfied"] is True

    ast_higher_cr = parse_prereq_to_ast("6 credits of 200-level or higher CMPT courses.")
    assert ast_higher_cr == credit_check(6.0, ["CMPT"], 200, 999, "D")
    assert evaluate_ast(ast_higher_cr, {"ENGL 201": "A", "ENGL 202": "A"})["satisfied"] is False
    assert evaluate_ast(ast_higher_cr, {"CMPT 200": "D", "CMPT 401": "D"})["satisfied"] is True

    ast_multi_lvl = parse_prereq_to_ast("Minimum grade of C- in a 200-level or 300-level CMPT course.")
    assert ast_multi_lvl == level_check(["CMPT"], 200, 399, 1, "C-")
    assert evaluate_ast(ast_multi_lvl, {"ENGL 201": "A+"})["satisfied"] is False
    assert evaluate_ast(ast_multi_lvl, {"CMPT 401": "A+"})["satisfied"] is False
    assert evaluate_ast(ast_multi_lvl, {"CMPT 200": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_multi_lvl, {"CMPT 305": "C-"})["satisfied"] is True

    assert parse_prereq_to_ast(
        "Minimum grade of C- in any 200 or 300-level CMPT course."
    ) == level_check(["CMPT"], 200, 399, 1, "C-")
    assert parse_prereq_to_ast(
        "Minimum grade of C- in any 100- or 200-level HIST course."
    ) == level_check(["HIST"], 100, 299, 1, "C-")

    ast_non_contig = parse_prereq_to_ast(
        "Minimum grade of C- in a 100-level or 300-level CMPT course."
    )
    assert ast_non_contig == logic(
        "OR",
        level_check(["CMPT"], 100, 199, 1, "C-"),
        level_check(["CMPT"], 300, 399, 1, "C-"),
    )
    assert evaluate_ast(ast_non_contig, {"CMPT 200": "A+"})["satisfied"] is False
    assert evaluate_ast(ast_non_contig, {"ENGL 101": "A+"})["satisfied"] is False
    assert evaluate_ast(ast_non_contig, {"CMPT 101": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_non_contig, {"CMPT 305": "C-"})["satisfied"] is True

    # BIOL 315 must never allow two unrelated 200-level courses to satisfy it.
    ast_biol_315 = parse_prereq_to_ast(
        "Minimum grades of C- in two 200-level or higher Biological Sciences courses "
        "(BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208."
    )
    assert evaluate_ast(ast_biol_315, {"ENGL 201": "A", "ENGL 202": "A"})["satisfied"] is False


def test_exclusions_never_swallow_required_courses_or_drop_non_courses():
    ast_lvl_and = parse_prereq_to_ast(
        "a 300-level CMPT course not including CMPT 310 and STAT 266."
    )
    assert ast_lvl_and == logic(
        "AND",
        level_check(["CMPT"], 300, 399, 1, "D", ["CMPT 310"]),
        course("STAT 266", "D"),
    )
    assert evaluate_ast(ast_lvl_and, {"CMPT 305": "A"})["satisfied"] is False
    assert evaluate_ast(ast_lvl_and, {"CMPT 305": "A", "STAT 266": "D"})["satisfied"] is True

    ast_cr_and = parse_prereq_to_ast("3 credits of ENGL not including ENGL 108 and CMPT 101.")
    assert ast_cr_and == logic(
        "AND",
        credit_check(3.0, ["ENGL"], min_grade="D", exclude=["ENGL 108"]),
        course("CMPT 101", "D"),
    )
    assert evaluate_ast(ast_cr_and, {"ENGL 102": "A"})["satisfied"] is False
    assert evaluate_ast(ast_cr_and, {"ENGL 102": "A", "CMPT 101": "D"})["satisfied"] is True

    assert parse_prereq_to_ast(
        "3 credits of ENGL (not including creative writing courses)."
    ) == manual("3 credits of ENGL (not including creative writing courses)")
    assert parse_prereq_to_ast(
        "3 credits of ENGL (not including ENGL 108 or creative writing courses)."
    ) == manual("3 credits of ENGL (not including ENGL 108 or creative writing courses)")

    assert parse_prereq_to_ast(
        "3 credits of ENGL (not including ENGL 108 and ENGL 111)."
    ) == credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"])

    assert parse_prereq_to_ast(
        "Minimum grades of C- in ENGL 102 and in three credits of university ENGL, "
        "not including ENGL 108, ENGL 111, ENGL 199, or ENGL 211."
    ) == logic(
        "AND",
        course("ENGL 102", "C-"),
        credit_check(
            3.0, ["ENGL"], min_grade="C-", exclude=["ENGL 108", "ENGL 111", "ENGL 199", "ENGL 211"]
        ),
    )


def test_zero_counts_credits_and_banned_keywords_with_exclusions_fall_back_manual():
    assert parse_prereq_to_ast("0 300-level CMPT courses") == manual("0 300-level CMPT courses")
    assert parse_prereq_to_ast("0 credits of CMPT") == manual("0 credits of CMPT")
    assert parse_prereq_to_ast(
        "a 300-level CMPT course with a lab not including CMPT 310"
    ) == manual("a 300-level CMPT course with a lab (not including CMPT 310)")


def test_strict_ip_parity_and_completed_preference_across_nodes():
    nodes = [
        course("CMPT 305", "C-"),
        level_check(["CMPT"], 300, 399, 1, "C-"),
        credit_check(3.0, ["CMPT"], 300, 399, "C-"),
        at_least_n(1, course("CMPT 305", "C-"), course("CMPT 310", "C-")),
    ]
    for node in nodes:
        strict = evaluate_ast(node, {"CMPT 305": "IP"}, allow_in_progress=False)
        assert strict["satisfied"] is False
        assert strict["in_progress"] == ["CMPT 305"]

        lenient = evaluate_ast(node, {"CMPT 305": "IP"}, allow_in_progress=True)
        assert lenient["satisfied"] is True
        assert lenient["in_progress"] == ["CMPT 305"]

    # Completed courses are preferred over IP courses in LEVEL_CHECK (count=2) and CREDIT_CHECK
    lvl2 = level_check(["CMPT"], 300, 399, 2, "C-")
    assert evaluate_ast(
        lvl2, {"CMPT 305": "IP", "CMPT 310": "A"}, allow_in_progress=False
    )["satisfied"] is False
    assert evaluate_ast(
        lvl2, {"CMPT 305": "IP", "CMPT 310": "A"}, allow_in_progress=False
    )["in_progress"] == ["CMPT 305"]
    res_lvl2_pref = evaluate_ast(
        lvl2, {"CMPT 305": "IP", "CMPT 310": "A", "CMPT 315": "B"}, allow_in_progress=True
    )
    assert res_lvl2_pref["satisfied"] is True
    assert res_lvl2_pref["in_progress"] == []

    cr_lvl = credit_check(6.0, ["ANTH"], 300, 399, "C-", ["ANTH 300"])
    res_cr_pref = evaluate_ast(
        cr_lvl,
        {"ANTH 300": "A", "ANTH 301": "IP", "ANTH 302": "A", "ANTH 303": "B"},
        allow_in_progress=True,
    )
    assert res_cr_pref["satisfied"] is True
    assert res_cr_pref["in_progress"] == []

    # Respects min_level/max_level and custom default_credits in CREDIT_CHECK
    assert evaluate_ast(cr_lvl, {"ANTH 201": "A", "ANTH 302": "A"})["satisfied"] is False
    assert evaluate_ast(
        cr_lvl, {"ANTH 302": "A", "ANTH 303": "B"}, default_credits=2.0
    )["satisfied"] is False
    assert evaluate_ast(
        cr_lvl, {"ANTH 302": "A", "ANTH 303": "B", "ANTH 304": "C-"}, default_credits=2.0
    )["satisfied"] is True


def test_evaluator_descriptions_eager_validation_unicode_dashes_and_non_letter_grades():
    lvl_desc = evaluate_ast(level_check(["CMPT"], 300, 399, 1, "C-", ["CMPT 310"]), {})
    assert "300-level" in lvl_desc["missing"][0]
    assert "CMPT 310" in lvl_desc["missing"][0]
    assert "CMPT 310" in lvl_desc["reason"]

    cr_desc = evaluate_ast(credit_check(6.0, ["ANTH"], 300, 399, "C-", ["ANTH 301"]), {})
    assert "300-level" in cr_desc["missing"][0]
    assert "ANTH 301" in cr_desc["missing"][0]
    assert "ANTH 301" in cr_desc["reason"]

    for bad_node in [
        course("CMPT 101", "D-"),
        level_check(["CMPT"], 300, 399, 1, "D-"),
        credit_check(3.0, ["CMPT"], 300, 399, "D-"),
    ]:
        with pytest.raises(ValueError, match="Unknown minimum grade"):
            evaluate_ast(bad_node, {})

    # Unicode dashes normalized in taken grades and grade_satisfies
    assert evaluate_ast(course("CMPT 101", "C-"), {"CMPT 101": "C\u2013"})["satisfied"] is True
    assert evaluate_ast(course("CMPT 101", "C-"), {"CMPT 101": "C\u2212"})["satisfied"] is True
    assert grade_satisfies("C\u2013", "C\u2212")[0] is True

    # Non-letter non-credit symbols never satisfy letter grade thresholds
    for sym in ["NC", "NCR", "W", "AU", "AW", "IN"]:
        for req in ["D", "C-"]:
            res = evaluate_ast(course("CMPT 200", req), {"CMPT 200": sym})
            assert res["satisfied"] is False
            assert res["in_progress"] == []


def test_unparenthesized_mixed_and_comma_exclusions_invariant():
    for raw, probe_taken in [
        (
            "3 credits of ENGL not including ENGL 108 or creative writing courses",
            {"ENGL 205": "A"},
        ),
        (
            "3 credits of ENGL not including ENGL 108, ENGL 111, or creative writing courses",
            {"ENGL 205": "A"},
        ),
        (
            "a 300-level CMPT course not including CMPT 310 or topics courses",
            {"CMPT 305": "A"},
        ),
        (
            "a 300-level CMPT course not including creative writing or CMPT 310",
            {"CMPT 310": "A"},
        ),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe_taken)["satisfied"] is False

    for raw in [
        "3 credits of ENGL not including ENGL 108, ENGL 111",
        "3 credits of ENGL not including ENGL 108, 111",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"])
        assert evaluate_ast(ast, {"ENGL 111": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"ENGL 205": "A"})["satisfied"] is True

    ast_excl_and = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108, ENGL 111, and CMPT 101."
    )
    assert ast_excl_and == logic(
        "AND",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"]),
        course("CMPT 101"),
    )


def test_at_least_n_bounds_and_word_counts_and_quantifier_rule_grouping():
    for raw, probe_taken in [
        (
            "Three of CMPT 101, CMPT 103, and CMPT 200.",
            {"CMPT 101": "A", "CMPT 103": "A", "CMPT 200": "A"},
        ),
        (
            "Two of CMPT 101, CMPT 103, and CMPT 200.",
            {"CMPT 101": "A", "CMPT 103": "A"},
        ),
        ("Three of CMPT 101 or CMPT 103.", {"CMPT 103": "A"}),
        ("at least 3 of (CMPT 101 or CMPT 103)", {"CMPT 101": "A", "CMPT 103": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe_taken)["satisfied"] is False

    assert parse_prereq_to_ast("at least two of (CMPT 101 or CMPT 103 or CMPT 200)") == at_least_n(
        2, course("CMPT 101"), course("CMPT 103"), course("CMPT 200")
    )

    assert parse_prereq_to_ast(
        "One of a 200-level CMPT course or a 200-level MATH course, and STAT 151"
    ) == logic(
        "AND",
        logic("OR", level_check(["CMPT"], 200, 299), level_check(["MATH"], 200, 299)),
        course("STAT 151"),
    )
    assert parse_prereq_to_ast(
        "Either 6 credits of ANTH or 6 credits of SOCI, and STAT 151"
    ) == logic(
        "AND",
        logic("OR", credit_check(6.0, ["ANTH"]), credit_check(6.0, ["SOCI"])),
        course("STAT 151"),
    )
    assert parse_prereq_to_ast(
        "CMPT 103 with a minimum grade of B or above and CMPT 200"
    ) == logic("AND", course("CMPT 103", "B"), course("CMPT 200", "D"))


def test_dept_lists_before_parens_and_bare_dept_rejection():
    ast_or = parse_prereq_to_ast("6 credits of ANTH or SOCI (not including ANTH 101)")
    assert ast_or == credit_check(6.0, ["ANTH", "SOCI"], exclude=["ANTH 101"])
    assert evaluate_ast(ast_or, {"ANTH 101": "A", "ANTH 102": "A"})["satisfied"] is False
    assert evaluate_ast(ast_or, {"SOCI 100": "A"})["satisfied"] is False
    assert evaluate_ast(ast_or, {"ANTH 102": "A", "SOCI 100": "A"})["satisfied"] is True

    ast_and = parse_prereq_to_ast("6 credits of ANTH and SOCI (not including ANTH 101)")
    assert ast_and == credit_check(6.0, ["ANTH", "SOCI"], exclude=["ANTH 101"])
    assert evaluate_ast(ast_and, {"ANTH 101": "A", "ANTH 102": "A"})["satisfied"] is False

    ast_lvl = parse_prereq_to_ast("any 200-level ANTH or SOCI (not including ANTH 201)")
    assert ast_lvl == level_check(["ANTH", "SOCI"], 200, 299, exclude=["ANTH 201"])
    assert evaluate_ast(ast_lvl, {"SOCI 100": "A"})["satisfied"] is False
    assert evaluate_ast(ast_lvl, {"ANTH 201": "A"})["satisfied"] is False
    assert evaluate_ast(ast_lvl, {"SOCI 205": "A"})["satisfied"] is True

    assert parse_prereq_to_ast("SOCI (not including ANTH 101)")["node_type"] == "MANUAL_APPROVAL"

    # Inverted and article-less multi-department phrases
    assert parse_prereq_to_ast("a 100-level course in ANTH or SOCI") == level_check(
        ["ANTH", "SOCI"], 100, 199
    )
    assert parse_prereq_to_ast("300-level CMPT or ENGL course") == level_check(
        ["CMPT", "ENGL"], 300, 399
    )
    assert parse_prereq_to_ast("300-level CMPT or ENGL courses")["node_type"] == "MANUAL_APPROVAL"
    assert parse_prereq_to_ast("300-level LEGL course.") == level_check(["LEGL"], 300, 399)


def test_truncated_level_fragments_multi_level_chains_range_or_higher_and_zero_level():
    ast_3lvl = parse_prereq_to_ast(
        "Minimum grade of C- in a 200-level or 300-level or 400-level CMPT course."
    )
    assert ast_3lvl == level_check(["CMPT"], 200, 499, 1, "C-")
    assert evaluate_ast(ast_3lvl, {"ENGL 201": "A"})["satisfied"] is False
    assert evaluate_ast(ast_3lvl, {"CMPT 401": "C-"})["satisfied"] is True

    for raw in [
        "Minimum grade of C- in a 200-level or upper-level CMPT course.",
        "Minimum grade of C- in a 200-level or senior CMPT course.",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"ENGL 201": "A"})["satisfied"] is False

    ast_and_lvl = parse_prereq_to_ast(
        "Minimum grade of C- in a 200-level and a 300-level CMPT course."
    )
    assert evaluate_ast(ast_and_lvl, {"ENGL 201": "A", "CMPT 305": "A"})["satisfied"] is False

    ast_cr_3lvl = parse_prereq_to_ast(
        "6 credits of 200-level or 300-level or 400-level CMPT courses."
    )
    assert ast_cr_3lvl == credit_check(6.0, ["CMPT"], 200, 499)
    assert evaluate_ast(ast_cr_3lvl, {"ENGL 201": "A", "ENGL 202": "A"})["satisfied"] is False
    assert evaluate_ast(ast_cr_3lvl, {"CMPT 401": "A"})["satisfied"] is False
    assert evaluate_ast(ast_cr_3lvl, {"CMPT 201": "D", "CMPT 401": "D"})["satisfied"] is True

    ast_cr_senior = parse_prereq_to_ast("6 credits of 200-level or senior CMPT courses.")
    assert evaluate_ast(ast_cr_senior, {"ENGL 201": "A", "ENGL 202": "A"})["satisfied"] is False

    ast_range_higher_lvl = parse_prereq_to_ast(
        "Minimum grade of C- in a 200-level or 300-level or higher CMPT course."
    )
    assert ast_range_higher_lvl == level_check(["CMPT"], 200, 999, 1, "C-")
    assert evaluate_ast(ast_range_higher_lvl, {"CMPT 401": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_range_higher_lvl, {"ENGL 301": "A"})["satisfied"] is False

    assert parse_prereq_to_ast(
        "6 credits of 200-level or 300-level or higher CMPT courses."
    ) == credit_check(6.0, ["CMPT"], 200, 999)

    # 000-level must never parse as LEVEL_CHECK or CREDIT_CHECK
    assert parse_prereq_to_ast("a 000-level CMPT course")["node_type"] == "MANUAL_APPROVAL"
    assert parse_prereq_to_ast("6 credits of 000-level CMPT courses")["node_type"] == "MANUAL_APPROVAL"


def test_unquantified_plural_levels_reversed_ranges_and_trailing_level_chains():
    for raw, probe in [
        ("6 credits of CMPT or 300-level MATH courses", {"MATH 301": "A"}),
        ("6 credits of 200-level CMPT or 300-level CMPT courses", {"CMPT 305": "A"}),
        ("6 credits of CMPT or 300-level courses", {"ENGL 301": "A"}),
        ("two 200-level CMPT or 300-level MATH courses", {"MATH 301": "A"}),
        ("two 200-level courses in ANTH or 300-level courses in SOCI", {"SOCI 301": "A"}),
        ("6 credits of 200-level CMPT or 300-level MATH", {"MATH 301": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, probe)["satisfied"] is False

    ast_trail = parse_prereq_to_ast("CMPT 200 or 300-level or 400-level MATH course")
    assert ast_trail == logic("OR", course("CMPT 200"), level_check(["MATH"], 300, 499))
    assert evaluate_ast(ast_trail, {"MATH 301": "D"})["satisfied"] is True
    assert evaluate_ast(ast_trail, {"ENGL 301": "A"})["satisfied"] is False

    for bad_range in [
        "a 300-200 level CMPT course",
        "6 credits of 300-200 level CMPT courses",
        "a 300-200 level or higher CMPT course",
    ]:
        assert parse_prereq_to_ast(bad_range)["node_type"] == "MANUAL_APPROVAL"


def test_leading_grade_scopes_or_higher_grade_of_and_unparsed_fail_closed():
    ast_higher = parse_prereq_to_ast("Minimum grade of C- or higher in CMPT 101 or CMPT 103.")
    assert ast_higher == logic("OR", course("CMPT 101", "C-"), course("CMPT 103", "C-"))
    assert evaluate_ast(ast_higher, {"CMPT 103": "D"})["satisfied"] is False
    assert evaluate_ast(ast_higher, {"CMPT 103": "C-"})["satisfied"] is True

    ast_above = parse_prereq_to_ast("Minimum grade of B or above in CMPT 101 or CMPT 103.")
    assert ast_above == logic("OR", course("CMPT 101", "B"), course("CMPT 103", "B"))
    assert evaluate_ast(ast_above, {"CMPT 103": "D"})["satisfied"] is False

    assert parse_prereq_to_ast("A grade of B in CMPT 101 or CMPT 103.") == logic(
        "OR", course("CMPT 101", "B"), course("CMPT 103", "B")
    )
    assert parse_prereq_to_ast("C- or higher in CMPT 101 or CMPT 103.") == logic(
        "OR", course("CMPT 101", "C-"), course("CMPT 103", "C-")
    )

    # Soft hyphen in source catalog (e.g. ECON 489) normalized before grade parsing
    assert parse_prereq_to_ast("A minimum grade of C\xad- in ECON 389.") == course("ECON 389", "C-")

    for bad_scope in [
        "Minimum grade of 70% in CMPT 101 or CMPT 103.",
        "Minimum grade of D- in CMPT 101 or CMPT 103.",
        "Minimum grade of D- in CMPT 101; or CMPT 103.",
    ]:
        ast = parse_prereq_to_ast(bad_scope)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False

    ast_mixed = parse_prereq_to_ast(
        "CMPT 200 or minimum grade of 70% in CMPT 101 or CMPT 103."
    )
    assert evaluate_ast(ast_mixed, {"CMPT 103": "D"})["satisfied"] is False
    assert evaluate_ast(ast_mixed, {"CMPT 200": "D"})["satisfied"] is True

    # MATH 114 preserves valid C- in MATH 099 branch after unparsed 80% high-school branch
    ast_math_114 = parse_prereq_to_ast(
        "A minimum grade of 80% in Mathematics 30-1, or successful completion (50% or better) "
        "of Mathematics 31, or a minimum grade of C- in MATH 099, or successful completion "
        "of the MATH 114 gateway exam."
    )
    assert evaluate_ast(ast_math_114, {"MATH 099": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_math_114, {"MATH 099": "D"})["satisfied"] is False


def test_declined_at_least_n_clauses_never_leak_single_options():
    ast_or_three = parse_prereq_to_ast("STAT 151 or three of CMPT 101 or CMPT 103.")
    assert evaluate_ast(ast_or_three, {"CMPT 103": "A"})["satisfied"] is False
    assert evaluate_ast(ast_or_three, {"STAT 151": "D"})["satisfied"] is True

    ast_or_lvl = parse_prereq_to_ast(
        "CMPT 200 or two of the following: a 200-level CMPT course or a 200-level MATH course."
    )
    assert evaluate_ast(ast_or_lvl, {"MATH 200": "A"})["satisfied"] is False
    assert evaluate_ast(ast_or_lvl, {"CMPT 200": "D"})["satisfied"] is True

    for raw, probe in [
        ("Three of the following; CMPT 101; or CMPT 103.", {"CMPT 101": "A"}),
        (
            "Two of the following; a 200-level CMPT course; or a 200-level MATH course.",
            {"CMPT 200": "A"},
        ),
        ("0 of CMPT 101 or CMPT 103.", {"CMPT 103": "A"}),
        ("10 of CMPT 101 or CMPT 103.", {"CMPT 103": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe)["satisfied"] is False


def test_generalized_exclusions_after_parens_and_slash_exclusions():
    # Must-Fix #4: excluding / except / other than never leak excluded courses into OR
    for raw in [
        "3 credits of ENGL, excluding ENGL 108 or ENGL 111",
        "3 credits of ENGL, except ENGL 108 or ENGL 111",
        "3 credits of ENGL, other than ENGL 108 or ENGL 111",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"])
        assert evaluate_ast(ast, {"ENGL 111": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"ENGL 205": "A"})["satisfied"] is True

    ast_excl_lvl = parse_prereq_to_ast(
        "a 300-level CMPT course excluding CMPT 310 or CMPT 315"
    )
    assert ast_excl_lvl == level_check(["CMPT"], 300, 399, exclude=["CMPT 310", "CMPT 315"])
    assert evaluate_ast(ast_excl_lvl, {"CMPT 315": "A"})["satisfied"] is False
    assert evaluate_ast(ast_excl_lvl, {"CMPT 305": "A"})["satisfied"] is True

    ast_excl_mixed = parse_prereq_to_ast(
        "3 credits of ENGL, excluding creative writing or ENGL 108"
    )
    assert ast_excl_mixed["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_excl_mixed, {"ENGL 108": "A"})["satisfied"] is False

    # Should-Fix #1: trailing comma + exclusion stays attached after ')'
    ast_q1 = parse_prereq_to_ast(
        "One of CHEM 102 or a 100-level PHYS or MATH course, not including MATH 160."
    )
    assert ast_q1 == logic(
        "OR",
        course("CHEM 102"),
        level_check(["PHYS", "MATH"], 100, 199, exclude=["MATH 160"]),
    )
    assert evaluate_ast(ast_q1, {"CHEM 102": "A"})["satisfied"] is True
    assert evaluate_ast(ast_q1, {"MATH 160": "A"})["satisfied"] is False
    assert evaluate_ast(ast_q1, {"PHYS 101": "A"})["satisfied"] is True

    ast_q2 = parse_prereq_to_ast(
        "One of a 100-level PHYS or MATH course, not including MATH 160."
    )
    assert ast_q2 == level_check(["PHYS", "MATH"], 100, 199, exclude=["MATH 160"])
    assert evaluate_ast(ast_q2, {"PHYS 101": "A"})["satisfied"] is True
    assert evaluate_ast(ast_q2, {"MATH 160": "A"})["satisfied"] is False

    ast_p = parse_prereq_to_ast(
        "Minimum grade of C- in (a 300-level CMPT course), not including CMPT 310."
    )
    assert ast_p == level_check(["CMPT"], 300, 399, 1, "C-", ["CMPT 310"])
    assert evaluate_ast(ast_p, {"CMPT 305": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_p, {"CMPT 310": "A"})["satisfied"] is False

    ast_double = parse_prereq_to_ast(
        "3 credits of ENGL (not including ENGL 108), not including ENGL 111."
    )
    assert ast_double == credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"])
    assert evaluate_ast(ast_double, {"ENGL 201": "A"})["satisfied"] is True
    assert evaluate_ast(ast_double, {"ENGL 108": "A"})["satisfied"] is False
    assert evaluate_ast(ast_double, {"ENGL 111": "A"})["satisfied"] is False

    # Should-Fix #3: slash-separated exclusions
    for raw_slash in [
        "3 credits of ENGL not including ENGL 108 / 111",
        "3 credits of ENGL (not including ENGL 108 / ENGL 111)",
    ]:
        assert parse_prereq_to_ast(raw_slash) == credit_check(
            3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"]
        )


def test_at_least_n_partial_prefix_and_leading_paren_fail_closed():
    for raw, probe in [
        ("Two of CMPT 101, CMPT 103, or MATH 114 / 115", {"MATH 114": "A"}),
        ("Two of CMPT 101, CMPT 103, or a minimum grade of B in MATH 114", {"MATH 114": "B"}),
        ("Two of CMPT 101, CMPT 103, or 3 credits of MATH", {"MATH 114": "A"}),
        ("Two of CMPT 101, CMPT 103, a 200-level MATH course, or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101, CMPT 103 with a minimum grade of B, or CMPT 200", {"CMPT 200": "A"}),
        ("Two of CMPT 101, CMPT 103, and MATH 114 / 115", {"MATH 114": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert "__DECLINED_AT_LEAST_" not in json.dumps(ast)
        assert evaluate_ast(ast, probe)["satisfied"] is False

    for raw, req_course, probe in [
        ("CMPT 200 and two of CMPT 101, CMPT 103, or MATH 114 / 115", "CMPT 200", {"MATH 114": "A"}),
        ("STAT 151 and two of CMPT 101, CMPT 103, or a 200-level MATH course", "STAT 151", {"MATH 200": "A"}),
        ("CMPT 200 and two of CMPT 101 / 103, MATH 114, or STAT 151.", "CMPT 200", {"STAT 151": "A"}),
        ("CMPT 200 and at least 2 of CMPT 101 / 103, MATH 114, or STAT 151.", "CMPT 200", {"STAT 151": "A"}),
        ("CMPT 200 and at least 2 of CMPT 101 / 103, MATH 114.", "CMPT 200", {"MATH 114": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "AND"
        assert ast["children"][0] == course(req_course)
        assert ast["children"][1]["node_type"] == "MANUAL_APPROVAL"
        assert "__DECLINED_AT_LEAST_" not in json.dumps(ast)
        assert evaluate_ast(ast, probe)["satisfied"] is False

    for raw, ok_course, bad_probe in [
        ("CMPT 200 or two of CMPT 101 / 103, MATH 114, or STAT 151.", "CMPT 200", {"STAT 151": "A"}),
        ("STAT 151 or two of (CMPT 101 or CMPT 103) or STAT 252", "STAT 151", {"STAT 252": "A"}),
        ("STAT 151 or at least 2 of (CMPT 101 or CMPT 103) or STAT 252", "STAT 151", {"STAT 252": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert "__DECLINED_AT_LEAST_" not in json.dumps(ast)
        assert evaluate_ast(ast, bad_probe)["satisfied"] is False
        assert evaluate_ast(ast, {ok_course: "D"})["satisfied"] is True


def test_multi_branch_trailing_exclusions_apply_across_branches_or_fail_closed():
    ast_cmpt_math = parse_prereq_to_ast(
        "One of a 300-level CMPT course or a 300-level MATH course, not including CMPT 310."
    )
    assert evaluate_ast(ast_cmpt_math, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_cmpt_math, {"CMPT 305": "A"})["satisfied"] is True
    assert evaluate_ast(ast_cmpt_math, {"MATH 301": "A"})["satisfied"] is True

    ast_reversed = parse_prereq_to_ast(
        "One of a 100-level PHYS or MATH course or CHEM 102, not including MATH 160."
    )
    assert evaluate_ast(ast_reversed, {"MATH 160": "A"})["satisfied"] is False
    assert evaluate_ast(ast_reversed, {"PHYS 101": "A"})["satisfied"] is True
    assert evaluate_ast(ast_reversed, {"CHEM 102": "A"})["satisfied"] is True

    ast_cr = parse_prereq_to_ast(
        "One of 3 credits of ENGL or 3 credits of HIST, not including ENGL 108."
    )
    assert evaluate_ast(ast_cr, {"ENGL 108": "A"})["satisfied"] is False
    assert evaluate_ast(ast_cr, {"ENGL 102": "A"})["satisfied"] is True
    assert evaluate_ast(ast_cr, {"HIST 101": "A"})["satisfied"] is True

    ast_non_course = parse_prereq_to_ast(
        "One of a 300-level CMPT course or a 300-level MATH course, not including topics courses"
    )
    assert ast_non_course["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_non_course, {"CMPT 399": "A"})["satisfied"] is False
    assert evaluate_ast(ast_non_course, {"MATH 301": "A"})["satisfied"] is False

    for raw in [
        "a 300-level CMPT course or a 300-level MATH course, not including CMPT 310.",
        "a 300-level CMPT course; or a 300-level MATH course, not including CMPT 310.",
        "(a 300-level CMPT course or a 300-level MATH course), not including CMPT 310.",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"CMPT 310": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 305": "A"})["satisfied"] is True
        assert evaluate_ast(ast, {"MATH 301": "A"})["satisfied"] is True

    ast_and_excl = parse_prereq_to_ast(
        "a 300-level CMPT course and a 300-level MATH course, not including CMPT 310."
    )
    assert evaluate_ast(ast_and_excl, {"CMPT 310": "A", "MATH 301": "A"})["satisfied"] is False
    assert evaluate_ast(ast_and_excl, {"CMPT 305": "A", "MATH 301": "A"})["satisfied"] is True

    ast_contradict = parse_prereq_to_ast(
        "One of a 300-level CMPT course or CMPT 310, not including CMPT 310."
    )
    assert ast_contradict["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_contradict, {"CMPT 310": "A"})["satisfied"] is False

    ast_with_and = parse_prereq_to_ast(
        "One of a 300-level CMPT course or a 300-level MATH course, not including CMPT 310, and STAT 151."
    )
    assert evaluate_ast(ast_with_and, {"CMPT 310": "A", "STAT 151": "A"})["satisfied"] is False
    assert evaluate_ast(ast_with_and, {"CMPT 305": "A"})["satisfied"] is False
    assert evaluate_ast(ast_with_and, {"CMPT 305": "A", "STAT 151": "A"})["satisfied"] is True


def test_slash_and_omitted_dept_exclusions_and_optional_a_minimum():
    for raw_slash in [
        "3 credits of ENGL not including ENGL 108 / 111, STAT 151",
        "3 credits of ENGL not including ENGL 108 / ENGL 111, STAT 151",
        "3 credits of ENGL not including (ENGL 108 or ENGL 111), STAT 151",
    ]:
        ast = parse_prereq_to_ast(raw_slash)
        assert ast == logic(
            "AND",
            credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"]),
            course("STAT 151"),
        )
        assert evaluate_ast(ast, {"ENGL 102": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"ENGL 108": "A", "STAT 151": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"ENGL 102": "A", "STAT 151": "A"})["satisfied"] is True

    ast_triple_slash = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 / 111 / 211, STAT 151"
    )
    assert ast_triple_slash == logic(
        "AND",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]),
        course("STAT 151"),
    )

    ast_omitted = parse_prereq_to_ast("3 credits of ENGL not including ENGL 108, 111, and 211")
    assert ast_omitted == credit_check(
        3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]
    )
    assert evaluate_ast(ast_omitted, {"ENGL 211": "A"})["satisfied"] is False
    assert evaluate_ast(ast_omitted, {"ENGL 102": "A"})["satisfied"] is True

    for raw_req in [
        "3 credits of ENGL not including ENGL 108, 111, and 211, STAT 151",
        "3 credits of ENGL not including ENGL 108, 111, and 211, and STAT 151",
    ]:
        ast = parse_prereq_to_ast(raw_req)
        assert ast == logic(
            "AND",
            credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]),
            course("STAT 151"),
        )

    ast_excl_and_omitted = parse_prereq_to_ast(
        "a 300-level CMPT course excluding CMPT 310 and 315"
    )
    assert ast_excl_and_omitted == level_check(
        ["CMPT"], 300, 399, exclude=["CMPT 310", "CMPT 315"]
    )
    assert evaluate_ast(ast_excl_and_omitted, {"CMPT 315": "A"})["satisfied"] is False
    assert evaluate_ast(ast_excl_and_omitted, {"CMPT 305": "A"})["satisfied"] is True

    ast_excl_and_stat = parse_prereq_to_ast(
        "a 300-level CMPT course excluding CMPT 310 and 315 and STAT 266"
    )
    assert ast_excl_and_stat == logic(
        "AND",
        level_check(["CMPT"], 300, 399, exclude=["CMPT 310", "CMPT 315"]),
        course("STAT 266"),
    )

    # Should-Fix #2: optional "a" before "minimum" after exclusion
    assert parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 or a minimum grade of C- in CMPT 101"
    ) == logic(
        "OR",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108"]),
        course("CMPT 101", "C-"),
    )


def test_leading_grade_variants_fail_closed_and_parse_greater_and_missing_of():
    for raw, probe in [
        ("Minimum grade of C- or equivalent in CMPT 101 or CMPT 103", {"CMPT 103": "D"}),
        ("Minimum grade of 70% in CMPT 101 or equivalent or CMPT 103", {"CMPT 103": "D"}),
        ("70 percent in CMPT 101 or CMPT 103", {"CMPT 103": "D"}),
        ("Minimum grade of C minus in CMPT 101 or CMPT 103", {"CMPT 103": "D"}),
        ("C- or equivalent in CMPT 101 or CMPT 103", {"CMPT 103": "D"}),
        ("C minus in CMPT 101 or CMPT 103", {"CMPT 103": "D"}),
        ("Minimum grade of C - in PNRS 311 and PNRS 325", {"PNRS 311": "D", "PNRS 325": "D"}),
        (
            "Minimum grade of 70% in CMPT 101 or consent of department or CMPT 103",
            {"CMPT 103": "D"},
        ),
        ("Minimum grade of 70% in CMPT 101; equivalent; or CMPT 103", {"CMPT 103": "D"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe)["satisfied"] is False

    for raw in [
        "Minimum grade of C- or greater in CMPT 101 or CMPT 103",
        "C- or greater in CMPT 101 or CMPT 103",
        "Minimum grade C- in CMPT 101 or CMPT 103",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == logic("OR", course("CMPT 101", "C-"), course("CMPT 103", "C-"))
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 103": "C-"})["satisfied"] is True

    ast_valid_rhs = parse_prereq_to_ast(
        "Minimum grade of 70% in CMPT 101 or equivalent or a minimum grade of C- in CMPT 103"
    )
    assert ast_valid_rhs == logic(
        "OR",
        manual("Minimum grade of 70% in CMPT 101 or equivalent"),
        course("CMPT 103", "C-"),
    )
    assert evaluate_ast(ast_valid_rhs, {"CMPT 103": "D"})["satisfied"] is False
    assert evaluate_ast(ast_valid_rhs, {"CMPT 103": "C-"})["satisfied"] is True

    # Bare "or equivalent" after a course code must still split on OR.
    assert parse_prereq_to_ast("BIOL 020 or equivalent.") == logic(
        "OR", course("BIOL 020", "D"), manual("equivalent.")
    )


def test_soft_hyphen_overrides_semicolon_one_of_and_ambiguity_edges():
    # Should-Fix #1: soft hyphen normalization in by_raw override lookup (distinct sentinel AST)
    overrides_plain = {
        "by_raw": {"a minimum grade of c- in econ 389.": course("ECON 389", "B+")},
        "by_course": {},
    }
    assert parse_prereq_to_ast(
        "A minimum grade of C\u00ad- in ECON 389.", overrides=overrides_plain
    ) == course("ECON 389", "B+")
    assert (
        audit_catalog(
            {"ECON 489": {"Prerequisites": "A minimum grade of C\u00ad- in ECON 389."}},
            overrides=overrides_plain,
        )["override_hits"]
        == 1
    )

    overrides_soft = {
        "by_raw": {"a minimum grade of c\u00ad- in econ 389.": course("ECON 389", "B+")},
        "by_course": {},
    }
    assert parse_prereq_to_ast(
        "A minimum grade of C- in ECON 389.", overrides=overrides_soft
    ) == course("ECON 389", "B+")

    # Should-Fix #3: semicolon-separated "One of the following: ..."
    ast_semi_one = parse_prereq_to_ast(
        "One of the following: CMPT 101; CMPT 103; or CMPT 200."
    )
    assert ast_semi_one == logic("OR", course("CMPT 101"), course("CMPT 103"), course("CMPT 200"))
    assert evaluate_ast(ast_semi_one, {"CMPT 101": "D"})["satisfied"] is True

    assert parse_prereq_to_ast(
        "Minimum grade of C- in one of the following: CMPT 101; CMPT 103; or CMPT 200."
    ) == logic(
        "OR",
        course("CMPT 101", "C-"),
        course("CMPT 103", "C-"),
        course("CMPT 200", "C-"),
    )

    assert parse_prereq_to_ast(
        "One of the following: CMPT 101; CMPT 103; or CMPT 200; and STAT 151."
    ) == logic(
        "AND",
        logic("OR", course("CMPT 101"), course("CMPT 103"), course("CMPT 200")),
        course("STAT 151"),
    )

    # Preserve CHEM 342: semicolon after an already-ORed quantifier list closes the quantifier
    assert parse_prereq_to_ast(
        "Minimum grades of C- in MATH 114 and one of CHEM 232, CHEM 242, or CHEM 261; "
        "or a C- in both CHEM 102 and PHYS 224."
    ) == logic(
        "OR",
        logic(
            "AND",
            course("MATH 114", "C-"),
            logic(
                "OR",
                course("CHEM 232", "C-"),
                course("CHEM 242", "C-"),
                course("CHEM 261", "C-"),
            ),
        ),
        logic("AND", course("CHEM 102", "C-"), course("PHYS 224", "C-")),
    )

    # Should-Fix #4: trailing bare semicolon after "; or" and mixed and/or inside at least N of (...)
    semi_warnings = []
    ast_semi_ambig = parse_prereq_to_ast(
        "CMPT 101; CMPT 103; or CMPT 200; STAT 151.", warnings_out=semi_warnings
    )
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in semi_warnings)
    assert evaluate_ast(ast_semi_ambig, {"STAT 151": "A"})["satisfied"] is False

    aln_warnings = []
    parse_prereq_to_ast(
        "at least 2 of (CMPT 101 or CMPT 103 and MATH 114 or STAT 151)",
        warnings_out=aln_warnings,
    )
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in aln_warnings)

    aln_clear_warnings = []
    parse_prereq_to_ast(
        "at least 2 of (CMPT 101 or (CMPT 103 and MATH 114) or STAT 151)",
        warnings_out=aln_clear_warnings,
    )
    assert [w for w in aln_clear_warnings if w["kind"] == "AMBIGUOUS_PRECEDENCE"] == []


def test_at_least_n_semicolon_or_post_or_comma_and_comma_and_leaks():
    for raw, probe in [
        ("At least 2 of CMPT 101 / 103; CMPT 200; or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101, CMPT 103; or CMPT 200", {"CMPT 200": "A"}),
        ("Two of CMPT 101, CMPT 103; CMPT 200; or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101, CMPT 103; or a 200-level MATH course", {"MATH 200": "A"}),
        ("Two of CMPT 101, CMPT 103, or CMPT 200; or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101 or CMPT 103, MATH 114 / 115, or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101 and/or CMPT 103, MATH 114 / 115, or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101 or CMPT 103, a 200-level MATH course, or STAT 151", {"STAT 151": "A"}),
        (
            "Two of CMPT 101, CMPT 103, CMPT 200, and CMPT 201",
            {"CMPT 101": "A", "CMPT 103": "A", "CMPT 201": "A"},
        ),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert "__DECLINED_AT_LEAST_" not in json.dumps(ast)
        assert evaluate_ast(ast, probe)["satisfied"] is False

    for raw, req_course, probe in [
        ("CMPT 200 and at least 2 of CMPT 101 / 103; CMPT 201; or STAT 151", "CMPT 200", {"STAT 151": "A"}),
        (
            "CMPT 200 and two of CMPT 101 or CMPT 103, MATH 114 / 115, or STAT 151",
            "CMPT 200",
            {"STAT 151": "A"},
        ),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "AND"
        assert ast["children"][0] == course(req_course)
        assert ast["children"][1]["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe)["satisfied"] is False

    # Preserve PSYC 475: '; or consent of the department.' is not a parseable OR option.
    ast_psyc_475 = parse_prereq_to_ast(
        "Minimum grades of C- in PSYC 212 and PSYC 275 and in two of "
        "PSYC 358, PSYC 367, PSYC 375, or PSYC 377; or consent of the department."
    )
    assert ast_psyc_475 == logic(
        "OR",
        logic(
            "AND",
            course("PSYC 212", "C-"),
            course("PSYC 275", "C-"),
            at_least_n(
                2,
                course("PSYC 358", "C-"),
                course("PSYC 367", "C-"),
                course("PSYC 375", "C-"),
                course("PSYC 377", "C-"),
            ),
        ),
        manual("consent of the department."),
    )

    semi_aln_warnings = []
    parse_prereq_to_ast(
        "at least 2 of (CMPT 101; CMPT 103 or MATH 114 or STAT 151)",
        warnings_out=semi_aln_warnings,
    )
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in semi_aln_warnings)


def test_non_final_multi_branch_exclusions_and_paren_same_dept_comma_or_exclusions():
    ast_non_final_1 = parse_prereq_to_ast(
        "One of a 300-level CMPT course or a 300-level MATH course, not including CMPT 310, or a 200-level STAT course"
    )
    assert evaluate_ast(ast_non_final_1, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_non_final_1, {"CMPT 305": "A"})["satisfied"] is True
    assert evaluate_ast(ast_non_final_1, {"STAT 201": "A"})["satisfied"] is True

    ast_non_final_2 = parse_prereq_to_ast(
        "a 300-level CMPT course or a 300-level MATH course, not including CMPT 310 or a 200-level STAT course"
    )
    assert evaluate_ast(ast_non_final_2, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_non_final_2, {"STAT 201": "A"})["satisfied"] is True

    ast_grade_bypass = parse_prereq_to_ast(
        "Minimum grade of C- in a 300-level CMPT course or a 300-level MATH course, "
        "not including CMPT 310 or a minimum grade of B in CMPT 310"
    )
    assert evaluate_ast(ast_grade_bypass, {"CMPT 310": "C-"})["satisfied"] is False
    assert evaluate_ast(ast_grade_bypass, {"CMPT 310": "B"})["satisfied"] is True
    assert evaluate_ast(ast_grade_bypass, {"CMPT 305": "C-"})["satisfied"] is True

    ast_semi_mid = parse_prereq_to_ast(
        "a 300-level CMPT course; or a 300-level MATH course, not including CMPT 310; or STAT 151"
    )
    assert evaluate_ast(ast_semi_mid, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_semi_mid, {"STAT 151": "A"})["satisfied"] is True

    ast_case_b_ambig_warnings = []
    ast_case_b = parse_prereq_to_ast(
        "a 300-level CMPT course or a 300-level MATH course, not including CMPT 310, and STAT 151.",
        warnings_out=ast_case_b_ambig_warnings,
    )
    assert ast_case_b["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in ast_case_b_ambig_warnings)
    assert evaluate_ast(ast_case_b, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_case_b, {"CMPT 305": "A"})["satisfied"] is False

    ast_case_b_paren = parse_prereq_to_ast(
        "(a 300-level CMPT course or a 300-level MATH course, not including CMPT 310) and STAT 151."
    )
    assert evaluate_ast(ast_case_b_paren, {"CMPT 310": "A", "STAT 151": "A"})["satisfied"] is False
    assert evaluate_ast(ast_case_b_paren, {"CMPT 305": "A"})["satisfied"] is False
    assert evaluate_ast(ast_case_b_paren, {"CMPT 305": "A", "STAT 151": "A"})["satisfied"] is True

    ast_case_b_manual = parse_prereq_to_ast(
        "a 300-level CMPT course or a 300-level MATH course, not including topics courses, and STAT 151."
    )
    assert ast_case_b_manual["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_case_b_manual, {"CMPT 399": "A"})["satisfied"] is False

    # Should-Fix #5: non-wildcard AT_LEAST_N trailing exclusion fails closed
    ast_aln_excl = parse_prereq_to_ast(
        "One of CMPT 200 or at least 2 of (CMPT 201 or CMPT 204 or CMPT 205), not including CMPT 310"
    )
    assert ast_aln_excl["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_aln_excl, {"CMPT 200": "A"})["satisfied"] is False

    # Must-Fix #3: pre-parenthesized exclusions without or/slash stop before ", COURSE"
    for raw_paren, expected_excl in [
        ("3 credits of ENGL not including (ENGL 108 and ENGL 111), STAT 151", ["ENGL 108", "ENGL 111"]),
        ("3 credits of ENGL not including (ENGL 108, ENGL 111), STAT 151", ["ENGL 108", "ENGL 111"]),
        ("3 credits of ENGL not including (ENGL 108), STAT 151", ["ENGL 108"]),
    ]:
        ast = parse_prereq_to_ast(raw_paren)
        assert ast == logic(
            "AND",
            credit_check(3.0, ["ENGL"], exclude=expected_excl),
            course("STAT 151"),
        )
        assert evaluate_ast(ast, {"ENGL 102": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"ENGL 102": "A", "STAT 151": "A"})["satisfied"] is True

    # Should-Fix #2: same-dept "and DEPT NUM" stays inside exclusion
    ast_same_3 = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108, ENGL 111, and ENGL 211"
    )
    assert ast_same_3 == credit_check(
        3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]
    )
    assert evaluate_ast(ast_same_3, {"ENGL 211": "A"})["satisfied"] is False
    assert evaluate_ast(ast_same_3, {"ENGL 102": "A"})["satisfied"] is True

    ast_same_2 = parse_prereq_to_ast("3 credits of ENGL not including ENGL 108 and ENGL 111")
    assert ast_same_2 == credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"])
    assert evaluate_ast(ast_same_2, {"ENGL 111": "A"})["satisfied"] is False

    assert parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108, ENGL 111, and ENGL 211, and STAT 151"
    ) == logic(
        "AND",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]),
        course("STAT 151"),
    )
    assert parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 and ENGL 111 and ENGL 102"
    ) == logic(
        "AND",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"]),
        course("ENGL 102"),
    )

    # Should-Fix #3: slash exclusion followed by ", or COURSE"
    ast_slash_or_stat = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 / 111, or STAT 151"
    )
    assert ast_slash_or_stat == logic(
        "OR",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"]),
        course("STAT 151"),
    )
    assert evaluate_ast(ast_slash_or_stat, {"STAT 151": "A"})["satisfied"] is True

    ast_slash_or_engl = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 / 111, or ENGL 211"
    )
    assert ast_slash_or_engl == credit_check(
        3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]
    )
    assert evaluate_ast(ast_slash_or_engl, {"ENGL 211": "A"})["satisfied"] is False


def test_leading_grade_mid_clause_parens_spaced_signs_and_sibling_propagation():
    # Parsed cleanly (never downgraded to D)
    for raw, grade_val in [
        ("Grade C- in CMPT 101 or CMPT 103", "C-"),
        ("Minimum of a C- in CMPT 101 or CMPT 103", "C-"),
        ("A minimum of a B in CMPT 101 or CMPT 103", "B"),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == logic("OR", course("CMPT 101", grade_val), course("CMPT 103", grade_val))
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 103": grade_val})["satisfied"] is True

    # Failed closed MANUAL_APPROVAL (never downgraded to D)
    for raw in [
        "At least a minimum grade of C- in CMPT 101 or CMPT 103",
        "A passing grade of C- in CMPT 101 or CMPT 103",
        "Minimum final grade of C- in CMPT 101 or CMPT 103",
        "Minimum grade of C- (70%) in CMPT 101 or CMPT 103",
        "Minimum grade of 70% (B-) in CMPT 101 or CMPT 103",
        "70% (B-) in CMPT 101 or CMPT 103",
        "Minimum grade of C- or higher (or equivalent) in CMPT 101 or CMPT 103",
        "At least a C - in CMPT 101 or CMPT 103",
        "C - in CMPT 101 or CMPT 103",
        "C- or equivalent grade in CMPT 101 or CMPT 103",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False

    ast_or_unparsed = parse_prereq_to_ast(
        "CMPT 200 or a passing grade of C- in CMPT 101 or CMPT 103"
    )
    assert evaluate_ast(ast_or_unparsed, {"CMPT 103": "D"})["satisfied"] is False
    assert evaluate_ast(ast_or_unparsed, {"CMPT 200": "D"})["satisfied"] is True

    # Sibling grade-scope propagation across OR / AND / ; (never downgraded to D)
    for raw in [
        "Minimum grade of 70% in CMPT 101 or a minimum grade of C- in CMPT 103 or CMPT 200",
        "Consent of department or a minimum grade of C- in CMPT 103 or CMPT 200",
        "CMPT 101; or a minimum grade of C- in CMPT 103; or CMPT 200",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"CMPT 200": "D"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 200": "C-"})["satisfied"] is True

    ast_or_prop = parse_prereq_to_ast(
        "CMPT 101 or a minimum grade of C- in CMPT 103 or CMPT 200"
    )
    assert evaluate_ast(ast_or_prop, {"CMPT 200": "D"})["satisfied"] is False
    assert evaluate_ast(ast_or_prop, {"CMPT 200": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_or_prop, {"CMPT 101": "D"})["satisfied"] is True

    assert parse_prereq_to_ast(
        "ECCS 155, and a minimum grade of C in ECCS 170 and ECCS 175."
    ) == logic(
        "AND",
        course("ECCS 155", "D"),
        course("ECCS 170", "C"),
        course("ECCS 175", "C"),
    )

    # Explicit parenthesized grade scope must not leak to subsequent siblings
    ast_paren_no_leak = parse_prereq_to_ast(
        "CMPT 101 and a minimum grade of C- in (CMPT 103 or CMPT 200) and STAT 151"
    )
    assert evaluate_ast(
        ast_paren_no_leak, {"CMPT 101": "D", "CMPT 103": "C-", "STAT 151": "D"}
    )["satisfied"] is True


def test_semicolon_one_of_with_prose_middle_branch():
    ast_prose = parse_prereq_to_ast(
        "One of the following: CMPT 101; consent of department; or CMPT 200."
    )
    assert ast_prose == logic(
        "OR",
        course("CMPT 101"),
        manual("consent of department"),
        course("CMPT 200"),
    )
    assert evaluate_ast(ast_prose, {"CMPT 101": "D"})["satisfied"] is True

    ast_all_prose = parse_prereq_to_ast(
        "One of the following: consent of instructor; or permission of department."
    )
    assert ast_all_prose["node_type"] == "MANUAL_APPROVAL"


def test_at_least_n_inner_grade_exclusion_plus_gpa_and_phrasing():
    # Must-Fix #1: unparsed leading grades inside at least N of (...) fail closed
    for raw in [
        "at least 2 of (70% in CMPT 101 or CMPT 103 or CMPT 200)",
        "at least 2 of (minimum grade of 70% in CMPT 101 or CMPT 103 or CMPT 200)",
        "at least 2 of (minimum grade of D- in CMPT 101 or CMPT 103 or CMPT 200)",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D", "CMPT 200": "D"})["satisfied"] is False

    # Must-Fix #1: leading valid grade inside at least N of (...) propagates to siblings
    for raw in [
        "at least 2 of (minimum grade of C- in CMPT 101 or CMPT 103 or CMPT 200)",
        "Two of C- in CMPT 101, CMPT 103, or CMPT 200",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == at_least_n(
            2,
            course("CMPT 101", "C-"),
            course("CMPT 103", "C-"),
            course("CMPT 200", "C-"),
        )
        assert evaluate_ast(ast, {"CMPT 103": "D", "CMPT 200": "D"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 103": "C-", "CMPT 200": "C-"})["satisfied"] is True

    # Outer C- must not be downgraded to CR for subsequent items
    ast_no_cr_downgrade = parse_prereq_to_ast(
        "Minimum of C- in two of BCSC 205, CR in BCSC 397, or BCSC 313"
    )
    assert ast_no_cr_downgrade == at_least_n(
        2,
        course("BCSC 205", "C-"),
        course("BCSC 397", "CR"),
        course("BCSC 313", "C-"),
    )

    # Must-Fix #1: trailing exclusions inside at least N of (...) apply to earlier wildcards or fail closed
    ast_aln_inner_excl = parse_prereq_to_ast(
        "at least 2 of (a 300-level CMPT course or a 300-level MATH course or a 300-level STAT course, not including CMPT 310)"
    )
    assert evaluate_ast(ast_aln_inner_excl, {"CMPT 310": "A", "MATH 301": "A"})["satisfied"] is False
    assert evaluate_ast(ast_aln_inner_excl, {"CMPT 305": "A", "MATH 301": "A"})["satisfied"] is True

    ast_aln_inner_excl_manual = parse_prereq_to_ast(
        "at least 2 of (a 300-level CMPT course or a 300-level MATH course or a 300-level STAT course, not including topics courses)"
    )
    assert ast_aln_inner_excl_manual["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_aln_inner_excl_manual, {"CMPT 399": "A", "MATH 301": "A"})["satisfied"] is False

    # Must-Fix #2: word-sign "plus" grades are preserved and fail closed (never rewritten to "and")
    for raw in [
        "B plus in CMPT 101 or CMPT 103",
        "C plus in CMPT 101 or CMPT 103",
        "At least a B plus in CMPT 101 or CMPT 103",
        "Minimum of B plus in CMPT 101 or CMPT 103",
        "B plus or higher in CMPT 101 or CMPT 103",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False

    ast_c_minus_then_b_plus = parse_prereq_to_ast(
        "Minimum grade of C- in CMPT 101 or B plus in CMPT 103 or CMPT 200"
    )
    assert evaluate_ast(ast_c_minus_then_b_plus, {"CMPT 200": "C-"})["satisfied"] is False
    assert evaluate_ast(ast_c_minus_then_b_plus, {"CMPT 101": "C-"})["satisfied"] is True

    ast_min_b_plus = parse_prereq_to_ast(
        "Minimum grade of B plus in CMPT 101 or CMPT 103"
    )
    assert ast_min_b_plus["node_type"] == "MANUAL_APPROVAL"
    assert "B plus" in ast_min_b_plus["raw_text"]
    assert "B and" not in ast_min_b_plus["raw_text"]

    # Should-Fix #2: N-of-M word counts >10 and "courses from" phrasing
    ast_twelve = parse_prereq_to_ast("Twelve of CMPT 101 or CMPT 103")
    assert ast_twelve["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_twelve, {"CMPT 103": "D"})["satisfied"] is False

    assert parse_prereq_to_ast(
        "At least two courses from CMPT 101, CMPT 103, or CMPT 200"
    ) == at_least_n(2, course("CMPT 101"), course("CMPT 103"), course("CMPT 200"))

    ast_courses_from_level = parse_prereq_to_ast(
        "At least two courses from a 200-level CMPT course or a 200-level MATH course"
    )
    assert ast_courses_from_level["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_courses_from_level, {"MATH 200": "A"})["satisfied"] is False

    # Should-Fix #3: GPA leading phrases fail closed and trailing semicolon inside at least N of (...) warns
    for raw in [
        "Minimum GPA of 2.0 in CMPT 101 or CMPT 103",
        "2.0 GPA in CMPT 101 or CMPT 103",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False

    semi_tail_warnings = []
    parse_prereq_to_ast(
        "at least 2 of (CMPT 101 or CMPT 103; or STAT 151)",
        warnings_out=semi_tail_warnings,
    )
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in semi_tail_warnings)


def test_case_b_multi_dept_exclusions_grade_propagation_and_level_chains():
    # Must-Fix #3a: unparenthesized mixed "; or" + "; and" / bare ";" fails closed
    for raw in [
        "a 300-level CMPT course; or a 300-level MATH course, not including CMPT 310; and STAT 151",
        "a 300-level CMPT course; or a 300-level MATH course, not including CMPT 310; STAT 151",
    ]:
        w_3a = []
        ast = parse_prereq_to_ast(raw, warnings_out=w_3a)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_3a)
        assert evaluate_ast(ast, {"CMPT 310": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 305": "A"})["satisfied"] is False

    ast_3a_unambig = parse_prereq_to_ast(
        "(a 300-level CMPT course; or a 300-level MATH course, not including CMPT 310); and STAT 151"
    )
    assert evaluate_ast(ast_3a_unambig, {"CMPT 310": "A", "STAT 151": "A"})["satisfied"] is False
    assert evaluate_ast(ast_3a_unambig, {"CMPT 305": "A"})["satisfied"] is False
    assert evaluate_ast(ast_3a_unambig, {"CMPT 305": "A", "STAT 151": "A"})["satisfied"] is True

    ast_3a_manual = parse_prereq_to_ast(
        "a 300-level CMPT course; or a 300-level MATH course, not including topics courses; and STAT 151"
    )
    assert ast_3a_manual["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_3a_manual, {"CMPT 399": "A"})["satisfied"] is False

    # Must-Fix #3b: unparenthesized mixed or/and fails closed; parenthesized keeps exclusions
    w_3b = []
    ast_3b = parse_prereq_to_ast(
        "a 300-level CMPT course or STAT 151 and a 300-level MATH course, not including CMPT 310, and STAT 252",
        warnings_out=w_3b,
    )
    assert ast_3b["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_3b)
    assert evaluate_ast(ast_3b, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_3b, {"CMPT 305": "A"})["satisfied"] is False

    ast_3b_paren = parse_prereq_to_ast(
        "a 300-level CMPT course; or STAT 151 and a 300-level MATH course, not including CMPT 310, and STAT 252"
    )
    assert evaluate_ast(ast_3b_paren, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_3b_paren, {"CMPT 305": "A"})["satisfied"] is True

    ast_3b_manual = parse_prereq_to_ast(
        "a 300-level CMPT course or STAT 151 and a 300-level MATH course, not including topics courses, and STAT 252"
    )
    assert ast_3b_manual["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_3b_manual, {"CMPT 399": "A"})["satisfied"] is False

    # Must-Fix #3c: Case B pure non-wildcard branches (incl. declined AT_LEAST_N) fail closed
    for raw in [
        "CMPT 200 or CMPT 201, not including CMPT 310, and STAT 151",
        "CMPT 200 or at least 2 of (CMPT 201 or CMPT 204 or CMPT 205), not including CMPT 310, and STAT 151",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 200": "A"})["satisfied"] is False

    # Must-Fix #3d: unparenthesized Case B fails closed; parenthesized preserves leading grade
    w_3d = []
    ast_3d = parse_prereq_to_ast(
        "a 300-level MATH course or a minimum grade of B in a 300-level CMPT course, not including CMPT 310, and STAT 151",
        warnings_out=w_3d,
    )
    assert ast_3d["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_3d)
    assert evaluate_ast(ast_3d, {"CMPT 310": "B", "STAT 151": "B"})["satisfied"] is False
    assert evaluate_ast(ast_3d, {"CMPT 305": "B", "STAT 151": "B"})["satisfied"] is False

    ast_3d_paren = parse_prereq_to_ast(
        "a 300-level MATH course or (a minimum grade of B in a 300-level CMPT course, not including CMPT 310, and STAT 151)"
    )
    assert evaluate_ast(ast_3d_paren, {"CMPT 310": "B", "STAT 151": "B"})["satisfied"] is False
    assert evaluate_ast(ast_3d_paren, {"CMPT 305": "B", "STAT 151": "D"})["satisfied"] is False
    assert evaluate_ast(ast_3d_paren, {"CMPT 305": "B", "STAT 151": "B"})["satisfied"] is True

    # Must-Fix #4: multi-dept and any-dept "and" exclusions keep excluded courses excluded
    ast_4_level = parse_prereq_to_ast(
        "a 300-level CMPT or MATH course not including CMPT 310 and MATH 310"
    )
    assert ast_4_level == level_check(
        ["CMPT", "MATH"], 300, 399, 1, "D", exclude=["CMPT 310", "MATH 310"]
    )
    assert evaluate_ast(ast_4_level, {"MATH 310": "A"})["satisfied"] is False

    ast_4_credit = parse_prereq_to_ast(
        "3 credits of ANTH or SOCI not including ANTH 101 and SOCI 100"
    )
    assert ast_4_credit == credit_check(
        3.0, ["ANTH", "SOCI"], exclude=["ANTH 101", "SOCI 100"]
    )
    assert evaluate_ast(ast_4_credit, {"SOCI 100": "A"})["satisfied"] is False

    ast_4_one_of = parse_prereq_to_ast(
        "One of a 300-level CMPT course or a 300-level MATH course, not including CMPT 310 and MATH 310"
    )
    assert evaluate_ast(ast_4_one_of, {"MATH 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_4_one_of, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_4_one_of, {"MATH 305": "A"})["satisfied"] is True

    ast_4_any = parse_prereq_to_ast(
        "any 300-level course not including CMPT 310 and MATH 310"
    )
    assert ast_4_any == level_check(
        [], 300, 399, 1, "D", exclude=["CMPT 310", "MATH 310"]
    )
    assert evaluate_ast(ast_4_any, {"MATH 310": "A"})["satisfied"] is False

    ast_4_third_req = parse_prereq_to_ast(
        "a 300-level CMPT or MATH course not including CMPT 310 and MATH 310 and STAT 151"
    )
    assert ast_4_third_req == logic(
        "AND",
        level_check(["CMPT", "MATH"], 300, 399, 1, "D", exclude=["CMPT 310", "MATH 310"]),
        course("STAT 151"),
    )

    # Must-Fix #5: unparenthesized mixed AND/OR fails closed; unambiguous synthetic slash propagates
    w_5_msys = []
    ast_5_msys = parse_prereq_to_ast(
        "MSYS 200 and minimum grade of C- in ACCT 222 and ACCT 223 or ACCT 322.",
        warnings_out=w_5_msys,
    )
    assert ast_5_msys["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_5_msys)
    assert evaluate_ast(ast_5_msys, {"ACCT 322": "D"})["satisfied"] is False
    assert evaluate_ast(ast_5_msys, {"ACCT 322": "C-"})["satisfied"] is False

    ast_5_msys_semi = parse_prereq_to_ast(
        "MSYS 200 and minimum grade of C- in ACCT 222 and ACCT 223; or ACCT 322."
    )
    assert evaluate_ast(ast_5_msys_semi, {"ACCT 322": "D"})["satisfied"] is False
    assert evaluate_ast(ast_5_msys_semi, {"ACCT 322": "C-"})["satisfied"] is True

    ast_5_slash_or = parse_prereq_to_ast(
        "CMPT 101 or a minimum grade of B in CMPT 103 / CMPT 200 or STAT 151"
    )
    assert evaluate_ast(ast_5_slash_or, {"STAT 151": "D"})["satisfied"] is False
    assert evaluate_ast(ast_5_slash_or, {"STAT 151": "B"})["satisfied"] is True

    ast_5_slash_and = parse_prereq_to_ast(
        "CMPT 100 and a minimum grade of C- in CMPT 101 / CMPT 103 and STAT 151"
    )
    assert evaluate_ast(
        ast_5_slash_and, {"CMPT 100": "D", "CMPT 101": "C-", "STAT 151": "D"}
    )["satisfied"] is False
    assert evaluate_ast(
        ast_5_slash_and, {"CMPT 100": "D", "CMPT 101": "C-", "STAT 151": "C-"}
    )["satisfied"] is True

    # Explicit user parens around a slash pair must NOT leak grade scope to siblings
    ast_5_user_parens = parse_prereq_to_ast(
        "CMPT 101 and a minimum grade of C- in (CMPT 103 / CMPT 200) and STAT 151"
    )
    assert evaluate_ast(
        ast_5_user_parens, {"CMPT 101": "D", "CMPT 103": "C-", "STAT 151": "D"}
    )["satisfied"] is True

    # Should-Fix #1: expand_chain must not prepend dept to numbers starting a level chain/range
    for raw in [
        "CMPT 200 or 300 or 400-level MATH course",
        "CMPT 200 or 300-400 level MATH course",
        "CMPT 200 or 300- or 400-level MATH course",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"CMPT 300": "A"})["satisfied"] is False
        assert "CMPT 300" not in json.dumps(ast)


def test_level_spec_crashes_decimal_periods_grade_variants_and_slash_level_chains():
    # Must-Fix #1: multi-hyphen, mixed slash/hyphen, and reversed slash level specs fail closed
    for raw in [
        "a 200-300-400 level CMPT course",
        "a 100/200-300 level CMPT course",
        "a 300/100-level or higher CMPT course",
        "a 300/100-level CMPT course",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 201": "A"})["satisfied"] is False

    assert parse_prereq_to_ast("a 100/300-level or higher CMPT course") == logic(
        "OR",
        level_check(["CMPT"], 100, 199, 1, "D"),
        level_check(["CMPT"], 300, 999, 1, "D"),
    )

    # Must-Fix #2: decimal points in credits/GPA are not sentence terminators
    for raw, probe in [
        ("At least 2 of 3.0 credits of CMPT, 3.0 credits of MATH, or STAT 151", {"STAT 151": "A"}),
        ("At least 2 of 1.5 credits of MUSC or STAT 151", {"STAT 151": "A"}),
        ("Two of CMPT 101, CMPT 103; 1.5 credits of MUSC; or STAT 151", {"STAT 151": "A"}),
        ("Minimum grade of 70% in 3.0 credits of CMPT or CMPT 103", {"CMPT 103": "D"}),
        ("Minimum grade of 70% in CMPT 101 or 3.0 credits of MATH or CMPT 103", {"CMPT 103": "D"}),
        ("3 credits of ENGL not including 3.0 credits of writing or STAT 151", {"STAT 151": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe)["satisfied"] is False

    assert parse_prereq_to_ast(
        "One of the following: 1.5 credits of MUSC; 3.0 credits of CMPT; or STAT 151."
    ) == logic(
        "OR",
        credit_check(1.5, ["MUSC"]),
        credit_check(3.0, ["CMPT"]),
        course("STAT 151"),
    )

    # Must-Fix #7: hyphenated word signs, % plus, and post-grade minimum/average fail closed
    for raw in [
        "C-minus in CMPT 101 or CMPT 103",
        "B-plus in CMPT 101 or CMPT 103",
        "At least a C-minus in CMPT 101 or CMPT 103",
        "70% plus in CMPT 101 or CMPT 103",
        "At least 70% plus in CMPT 101 or CMPT 103",
        "70% minimum in CMPT 101 or CMPT 103",
        "C- minimum in CMPT 101 or CMPT 103",
        "70% average in CMPT 101 or CMPT 103",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False

    # Preserve catalog "plus Minimum grade of ..."
    assert parse_prereq_to_ast(
        "Minimum grade of C- in SOWK 110, SOWK 111, and SOWK 112 plus Minimum grade of D in PSYC 104."
    ) == logic(
        "AND",
        course("SOWK 110", "C-"),
        course("SOWK 111", "C-"),
        course("SOWK 112", "C-"),
        course("PSYC 104", "D"),
    )

    # Should-Fix #1: slash level chains in expand_chain and adjacent-course heuristic
    assert parse_prereq_to_ast("CMPT 200 or 300/400-level MATH course") == logic(
        "OR",
        course("CMPT 200"),
        level_check(["MATH"], 300, 399, 1, "D"),
        level_check(["MATH"], 400, 499, 1, "D"),
    )
    ast_adj_slash = parse_prereq_to_ast("CMPT 200 300/400-level MATH course")
    assert "CMPT 300" not in json.dumps(ast_adj_slash)


def test_at_least_n_ordering_phrasing_exclusion_boundaries_and_synthetic_marker():
    # Must-Fix #3.1: Step 5c runs before Step 5b so One of ... two of ... never splits mid-list
    for raw in [
        "One of CMPT 101 or two of CMPT 103 / 200, CMPT 201, or STAT 151",
        "One of CMPT 101 or two of CMPT 103, a 200-level MATH course, or STAT 151",
        "One of CMPT 101 or at least 2 of CMPT 103, 3 credits of MATH, or STAT 151",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"STAT 151": "A"})["satisfied"] is False
        assert evaluate_ast(ast, {"CMPT 101": "A"})["satisfied"] is True

    # Must-Fix #3.2: Step 5c runs before expand_slashes and handles '; and ...; or'
    for raw, probe in [
        ("At least 2 of CMPT 101 / 103, and CMPT 200, or STAT 151", {"STAT 151": "A"}),
        ("At least 2 of CMPT 101 / 103 and CMPT 200 or STAT 151", {"STAT 151": "A"}),
        ("At least 2 of CMPT 101 / 103; and STAT 151; or MATH 114", {"MATH 114": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe)["satisfied"] is False

    # Must-Fix #3.3: "courses of/in" phrasing (without breaking "Two courses in DEPT")
    for raw in [
        "Two courses of CMPT 101, CMPT 103, or CMPT 200",
        "At least 2 courses in CMPT 101, CMPT 103, or CMPT 200",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == at_least_n(2, course("CMPT 101"), course("CMPT 103"), course("CMPT 200"))
        assert evaluate_ast(ast, {"CMPT 103": "A"})["satisfied"] is False

    assert parse_prereq_to_ast("Two courses in CMPT") == manual("Two courses in CMPT")
    assert parse_prereq_to_ast("Two courses in ANTH or SOCI") == manual(
        "Two courses in ANTH/SOCI"
    )
    assert parse_prereq_to_ast("Any two 200-level courses in ANTH or SOCI") == level_check(
        ["ANTH", "SOCI"], 200, 299, 2, "D"
    )

    # Must-Fix #4.1: single-exclusion ", COURSE" / ", (GROUP)" must not drop required clauses
    ast_41_a = parse_prereq_to_ast("3 credits of ENGL not including ENGL 108, STAT 151")
    assert ast_41_a == logic(
        "AND", credit_check(3.0, ["ENGL"], exclude=["ENGL 108"]), course("STAT 151")
    )
    assert evaluate_ast(ast_41_a, {"ENGL 102": "A"})["satisfied"] is False
    assert evaluate_ast(ast_41_a, {"ENGL 102": "A", "STAT 151": "A"})["satisfied"] is True

    ast_41_b = parse_prereq_to_ast("a 300-level CMPT course not including CMPT 310, STAT 151")
    assert evaluate_ast(ast_41_b, {"CMPT 305": "A"})["satisfied"] is False
    assert evaluate_ast(ast_41_b, {"CMPT 305": "A", "STAT 151": "A"})["satisfied"] is True

    ast_41_c = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108, (CMPT 101 or CMPT 103)"
    )
    assert evaluate_ast(ast_41_c, {"ENGL 102": "A"})["satisfied"] is False
    assert evaluate_ast(ast_41_c, {"ENGL 102": "A", "CMPT 101": "A"})["satisfied"] is True

    ast_41_d = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108, STAT 151, and MATH 114"
    )
    assert evaluate_ast(ast_41_d, {"ENGL 102": "A", "MATH 114": "A"})["satisfied"] is False
    assert evaluate_ast(
        ast_41_d, {"ENGL 102": "A", "STAT 151": "A", "MATH 114": "A"}
    )["satisfied"] is True

    # Must-Fix #4.2: slash/paren inside exclusion must not eject subsequent target-dept courses
    ast_42_a = parse_prereq_to_ast(
        "3 credits of ANTH or SOCI not including ANTH 101 / 102 and SOCI 100"
    )
    assert ast_42_a == credit_check(
        3.0, ["ANTH", "SOCI"], exclude=["ANTH 101", "ANTH 102", "SOCI 100"]
    )
    assert evaluate_ast(ast_42_a, {"SOCI 100": "A"})["satisfied"] is False

    for raw in [
        "3 credits of ENGL not including ENGL 108 / 111 and ENGL 211",
        "3 credits of ENGL not including (ENGL 108 or ENGL 111) and ENGL 211",
        "3 credits of ENGL not including ENGL 108 / 111, ENGL 211",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast == credit_check(
            3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]
        )
        assert evaluate_ast(ast, {"ENGL 211": "A"})["satisfied"] is False

    # Must-Fix #4.3: mixed any-dept + dept-scoped wildcard keeps any-dept target status
    for raw in [
        "any 300-level course or a 300-level CMPT course, not including CMPT 310 and MATH 310",
        "3 credits of 300-level courses or a 300-level CMPT course, not including CMPT 310 and MATH 310",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"MATH 310": "A"})["satisfied"] is False

    # Must-Fix #4.4: semicolon does not hide earlier wildcard target dept
    ast_44 = parse_prereq_to_ast(
        "One of a 300-level CMPT course; or a 300-level MATH course, not including MATH 310 and CMPT 310"
    )
    assert evaluate_ast(ast_44, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_44, {"CMPT 305": "A"})["satisfied"] is True

    # Should-Fix #2: comma-less "or" after slash exclusion breaks on cross-dept OR branch
    ast_sf2 = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 / 111 or STAT 151"
    )
    assert ast_sf2 == logic(
        "OR",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111"]),
        course("STAT 151"),
    )
    ast_sf2_nw = parse_prereq_to_ast(
        "CMPT 200 or CMPT 201, not including CMPT 310 / 315 or MATH 310"
    )
    assert ast_sf2_nw["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_sf2_nw, {"MATH 310": "A"})["satisfied"] is False

    # Should-Fix #3: per-instance synthetic paren marker keeps user parens distinct
    ast_sf3 = parse_prereq_to_ast(
        "CMPT 101 and a minimum grade of C- in (CMPT 103 or CMPT 200) and STAT 151; "
        "or a minimum grade of B in CMPT 103 / CMPT 200 or STAT 252"
    )
    assert "\ue000" not in json.dumps(ast_sf3)
    assert evaluate_ast(
        ast_sf3, {"CMPT 101": "D", "CMPT 103": "C-", "STAT 151": "D"}
    )["satisfied"] is True
    assert evaluate_ast(ast_sf3, {"STAT 252": "D"})["satisfied"] is False
    assert evaluate_ast(ast_sf3, {"STAT 252": "B"})["satisfied"] is True


def test_recursive_semicolon_exclusions_and_grade_propagation():
    # Must-Fix #5: semicolon-split branches with inner and/or trailing exclusions
    ast_semi_and_inner_and = parse_prereq_to_ast(
        "a 300-level CMPT course; a 300-level MATH course, not including CMPT 310, and STAT 151"
    )
    assert evaluate_ast(
        ast_semi_and_inner_and, {"CMPT 310": "A", "MATH 305": "A", "STAT 151": "A"}
    )["satisfied"] is False
    assert evaluate_ast(
        ast_semi_and_inner_and, {"CMPT 305": "A", "MATH 305": "A", "STAT 151": "A"}
    )["satisfied"] is True

    ast_semi_and_inner_or_manual = parse_prereq_to_ast(
        "a 300-level CMPT course; a 300-level MATH course, not including topics courses, or STAT 151"
    )
    assert ast_semi_and_inner_or_manual["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(
        ast_semi_and_inner_or_manual, {"CMPT 399": "A", "STAT 151": "A"}
    )["satisfied"] is False

    ast_semi_or_inner_or = parse_prereq_to_ast(
        "a 300-level CMPT course; or a 300-level MATH course, not including CMPT 310 or a 300-level STAT course"
    )
    assert evaluate_ast(ast_semi_or_inner_or, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_semi_or_inner_or, {"CMPT 305": "A"})["satisfied"] is True
    assert evaluate_ast(ast_semi_or_inner_or, {"STAT 305": "A"})["satisfied"] is True

    # Must-Fix #6: sibling leading-grade propagation across semicolon branches
    ast_semi_g1 = parse_prereq_to_ast(
        "CMPT 100 and a minimum grade of C- in CMPT 101; STAT 151"
    )
    assert evaluate_ast(
        ast_semi_g1, {"CMPT 100": "D", "CMPT 101": "C-", "STAT 151": "D"}
    )["satisfied"] is False
    assert evaluate_ast(
        ast_semi_g1, {"CMPT 100": "D", "CMPT 101": "C-", "STAT 151": "C-"}
    )["satisfied"] is True

    ast_semi_g2 = parse_prereq_to_ast(
        "CMPT 101; CMPT 103 and minimum grade of C- in CMPT 200; STAT 151"
    )
    assert evaluate_ast(
        ast_semi_g2, {"CMPT 101": "D", "CMPT 103": "D", "CMPT 200": "C-", "STAT 151": "D"}
    )["satisfied"] is False
    assert evaluate_ast(
        ast_semi_g2, {"CMPT 101": "D", "CMPT 103": "D", "CMPT 200": "C-", "STAT 151": "C-"}
    )["satisfied"] is True

    for raw in [
        "CMPT 101; or CMPT 103 or minimum grade of C- in CMPT 200; or STAT 151",
        "CMPT 101; or (CMPT 103 and CMPT 200) or a minimum grade of C- in CMPT 201; or STAT 151",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"STAT 151": "D"})["satisfied"] is False
        assert evaluate_ast(ast, {"STAT 151": "C-"})["satisfied"] is True

    w_semi_mixed = []
    ast_semi_mixed = parse_prereq_to_ast(
        "CMPT 101; or CMPT 103 and CMPT 200 or a minimum grade of C- in CMPT 201; or STAT 151",
        warnings_out=w_semi_mixed,
    )
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_semi_mixed)
    assert evaluate_ast(ast_semi_mixed, {"CMPT 103": "A", "CMPT 200": "A"})["satisfied"] is False
    assert evaluate_ast(ast_semi_mixed, {"STAT 151": "D"})["satisfied"] is False
    assert evaluate_ast(ast_semi_mixed, {"STAT 151": "C-"})["satisfied"] is True

    # Negative user-paren check across semicolons
    ast_semi_paren = parse_prereq_to_ast(
        "CMPT 101; CMPT 103 and a minimum grade of C- in (CMPT 200 or CMPT 201); STAT 151"
    )
    assert evaluate_ast(
        ast_semi_paren,
        {"CMPT 101": "D", "CMPT 103": "D", "CMPT 200": "C-", "STAT 151": "D"},
    )["satisfied"] is True


def test_exclusion_prose_and_paren_target_depts_and_slash_or_boundaries():
    # Must-Fix #1: and / , and after non-course prose must not leak excluded or COURSE
    for raw, probe in [
        ("3 credits of ENGL not including creative writing and topics or ENGL 108", {"ENGL 108": "A"}),
        ("a 300-level CMPT course excluding reading and seminar courses or CMPT 310", {"CMPT 310": "A"}),
        ("3 credits of ENGL not including ENGL 108, creative writing, and ENGL 111 or ENGL 211", {"ENGL 211": "A"}),
        ("a 300-level CMPT course not including topics and CMPT 310, or CMPT 315", {"CMPT 315": "A"}),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, probe)["satisfied"] is False

    ast_and_paren = parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 and (ENGL 111 or ENGL 211)"
    )
    assert ast_and_paren == credit_check(
        3.0, ["ENGL"], exclude=["ENGL 108", "ENGL 111", "ENGL 211"]
    )
    assert evaluate_ast(ast_and_paren, {"ENGL 111": "A"})["satisfied"] is False

    # Must-Fix #2: parenthesized prefixes preserve any-dept wildcard status
    for raw in [
        "(any 300-level course or a 300-level CMPT course), not including CMPT 310 and MATH 310",
        "(3 credits of 300-level courses or 3 credits of CMPT), not including CMPT 310 and MATH 310",
        "(any 300-level course or a 300-level CMPT course), not including CMPT 310, or MATH 310",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, {"MATH 310": "A"})["satisfied"] is False

    # Should-Fix #1: any-dept slash + , COURSE and single-course comma-less cross-dept or
    ast_any_slash = parse_prereq_to_ast(
        "any 300-level course not including CMPT 310 / 315, STAT 151"
    )
    assert ast_any_slash == logic(
        "AND",
        level_check([], 300, 399, 1, "D", exclude=["CMPT 310", "CMPT 315"]),
        course("STAT 151"),
    )
    assert evaluate_ast(ast_any_slash, {"MATH 301": "A"})["satisfied"] is False
    assert evaluate_ast(ast_any_slash, {"MATH 301": "A", "STAT 151": "A"})["satisfied"] is True

    assert parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 or STAT 151"
    ) == logic(
        "OR",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108"]),
        course("STAT 151"),
    )
    assert parse_prereq_to_ast(
        "3 credits of ENGL not including ENGL 108 or (CMPT 101 and STAT 151)"
    ) == logic(
        "OR",
        credit_check(3.0, ["ENGL"], exclude=["ENGL 108"]),
        logic("AND", course("CMPT 101"), course("STAT 151")),
    )


def test_recursive_leading_grade_exclusions_cr_downgrade_and_duplicate_at_least_n():
    # Must-Fix #3a: exclusions behind leading-grade / dangling-connector synthetic quantifier groups
    ast_3a_1 = parse_prereq_to_ast(
        "a 300-level CMPT course or a minimum grade of C- in one of a 300-level MATH course "
        "or a 300-level STAT course, not including CMPT 310"
    )
    assert evaluate_ast(ast_3a_1, {"CMPT 310": "A"})["satisfied"] is False
    assert evaluate_ast(ast_3a_1, {"CMPT 305": "A"})["satisfied"] is True
    assert evaluate_ast(ast_3a_1, {"MATH 301": "C-"})["satisfied"] is True

    ast_3a_2 = parse_prereq_to_ast(
        "a 300-level CMPT course or a minimum grade of C- in one of a 300-level MATH course "
        "or a 300-level STAT course, not including topics courses"
    )
    assert ast_3a_2["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_3a_2, {"CMPT 399": "A"})["satisfied"] is False

    ast_3a_3 = parse_prereq_to_ast(
        "Minimum grade of C- in a 300-level CMPT course or in one of a 300-level MATH course "
        "or a 300-level STAT course, not including CMPT 310"
    )
    assert evaluate_ast(ast_3a_3, {"CMPT 310": "A"})["satisfied"] is False

    ast_3a_4 = parse_prereq_to_ast(
        "a 300-level CMPT course; a minimum grade of C- in one of a 300-level MATH course "
        "or a 300-level STAT course, not including CMPT 310"
    )
    assert evaluate_ast(ast_3a_4, {"CMPT 310": "A", "MATH 301": "C-"})["satisfied"] is False
    assert evaluate_ast(ast_3a_4, {"CMPT 305": "A", "MATH 301": "C-"})["satisfied"] is True

    # Must-Fix #3b: unparenthesized mixed AND/OR fails closed; parenthesized keeps leading grade
    w_3b_1 = []
    ast_3b_1 = parse_prereq_to_ast(
        "a 300-level CMPT course or a minimum grade of B in (CMPT 101 or CMPT 103) "
        "and a 300-level MATH course, not including CMPT 310, and STAT 151",
        warnings_out=w_3b_1,
    )
    assert ast_3b_1["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_3b_1)
    assert evaluate_ast(ast_3b_1, {"CMPT 310": "A"})["satisfied"] is False

    ast_3b_1_paren = parse_prereq_to_ast(
        "a 300-level CMPT course; or a minimum grade of B in (CMPT 101 or CMPT 103) "
        "and a 300-level MATH course, not including CMPT 310, and STAT 151"
    )
    assert evaluate_ast(
        ast_3b_1_paren, {"CMPT 101": "B", "MATH 301": "D", "STAT 151": "D"}
    )["satisfied"] is False
    assert evaluate_ast(
        ast_3b_1_paren, {"CMPT 101": "B", "MATH 301": "B", "STAT 151": "B"}
    )["satisfied"] is True
    assert evaluate_ast(ast_3b_1_paren, {"CMPT 310": "A"})["satisfied"] is False

    ast_3b_2 = parse_prereq_to_ast(
        "a 300-level CMPT course; a minimum grade of B in (CMPT 101 and CMPT 103) "
        "or a 300-level MATH course, not including CMPT 310, or STAT 151"
    )
    assert evaluate_ast(ast_3b_2, {"CMPT 305": "A", "STAT 151": "D"})["satisfied"] is False
    assert evaluate_ast(ast_3b_2, {"CMPT 305": "A", "STAT 151": "B"})["satisfied"] is True
    assert evaluate_ast(ast_3b_2, {"CMPT 310": "A", "STAT 151": "B"})["satisfied"] is False

    w_3b_3 = []
    ast_3b_3 = parse_prereq_to_ast(
        "a 300-level MATH course or a minimum grade of B in (a 300-level CMPT course), "
        "not including CMPT 310, and STAT 151",
        warnings_out=w_3b_3,
    )
    assert ast_3b_3["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in w_3b_3)
    assert evaluate_ast(ast_3b_3, {"CMPT 305": "B", "STAT 151": "B"})["satisfied"] is False

    ast_3b_3_paren = parse_prereq_to_ast(
        "a 300-level MATH course; or a minimum grade of B in (a 300-level CMPT course), "
        "not including CMPT 310, and STAT 151"
    )
    assert evaluate_ast(ast_3b_3_paren, {"CMPT 305": "B", "STAT 151": "D"})["satisfied"] is False
    assert evaluate_ast(ast_3b_3_paren, {"CMPT 305": "B", "STAT 151": "B"})["satisfied"] is True

    # Must-Fix #4: active non-D letter grades never downgrade to CR across OR/AND/;/AT_LEAST_N
    for raw, fail_taken, pass_taken in [
        ("Minimum grade of B in CMPT 101 or CR in BCSC 397 or BCSC 313", {"BCSC 313": "D"}, {"BCSC 313": "B"}),
        ("Minimum of C- in BCSC 313 or CR in BCSC 397 or BCSC 205.", {"BCSC 205": "D"}, {"BCSC 205": "C-"}),
        (
            "Minimum of C- in BCSC 313 and CR in BCSC 397 and BCSC 205.",
            {"BCSC 313": "C-", "BCSC 397": "CR", "BCSC 205": "D"},
            {"BCSC 313": "C-", "BCSC 397": "CR", "BCSC 205": "C-"},
        ),
        (
            "Minimum grade of B in CMPT 101; credit in DESN 290; and CMPT 200",
            {"CMPT 101": "B", "DESN 290": "CR", "CMPT 200": "D"},
            {"CMPT 101": "B", "DESN 290": "CR", "CMPT 200": "B"},
        ),
        (
            "at least 2 of (minimum grade of B in CMPT 101 or CR in CMPT 103 or CMPT 200)",
            {"CMPT 103": "CR", "CMPT 200": "D"},
            {"CMPT 103": "CR", "CMPT 200": "B"},
        ),
        (
            "Two of B in CMPT 101, CR in CMPT 103, or CMPT 200",
            {"CMPT 103": "CR", "CMPT 200": "D"},
            {"CMPT 103": "CR", "CMPT 200": "B"},
        ),
    ]:
        ast = parse_prereq_to_ast(raw)
        assert evaluate_ast(ast, fail_taken)["satisfied"] is False
        assert evaluate_ast(ast, pass_taken)["satisfied"] is True

    ast_inner_cr = parse_prereq_to_ast(
        "CMPT 100 and minimum grade of B in CMPT 101 and CR in BCSC 397; CMPT 200"
    )
    assert evaluate_ast(
        ast_inner_cr, {"CMPT 100": "D", "CMPT 101": "B", "BCSC 397": "CR", "CMPT 200": "D"}
    )["satisfied"] is False
    assert evaluate_ast(
        ast_inner_cr, {"CMPT 100": "D", "CMPT 101": "B", "BCSC 397": "CR", "CMPT 200": "B"}
    )["satisfied"] is True

    # Should-Fix #2: duplicate COURSE_CHECK items in AT_LEAST_N fail closed and cannot double-count
    ast_dup = parse_prereq_to_ast("Two of CMPT 101, CMPT 101, or CMPT 103")
    assert ast_dup["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast_dup, {"CMPT 101": "A"})["satisfied"] is False

    hand_dup = at_least_n(2, course("CMPT 101"), course("CMPT 101"), course("CMPT 103"))
    assert evaluate_ast(hand_dup, {"CMPT 101": "A"})["satisfied"] is False
    assert evaluate_ast(hand_dup, {"CMPT 101": "A", "CMPT 103": "A"})["satisfied"] is True


def test_stacked_numeric_leading_grades_semi_one_of_and_and_level_credit_chains():
    # Must-Fix #5: stacked comparators, percent plus (, and bare numeric minimum/at least
    for raw in [
        "C- or better or equivalent in CMPT 101 or CMPT 103",
        "70% or higher or equivalent in CMPT 101 or CMPT 103",
        "70 percent plus (or higher) in CMPT 101 or CMPT 103",
        "Minimum of 70 in CMPT 101 or CMPT 103",
        "Minimum of 2.0 in CMPT 101 or CMPT 103",
        "At least 70 in CMPT 101 or CMPT 103",
    ]:
        ast = parse_prereq_to_ast(raw)
        assert ast["node_type"] == "MANUAL_APPROVAL"
        assert evaluate_ast(ast, {"CMPT 103": "D"})["satisfied"] is False

    # Must-Fix #6: uncomma'd "and" level chain must not fabricate CMPT 300
    ast_and_lvl = parse_prereq_to_ast("CMPT 200 or 300 and 400-level MATH course")
    assert "CMPT 300" not in json.dumps(ast_and_lvl)
    assert evaluate_ast(ast_and_lvl, {"CMPT 300": "A", "MATH 401": "A"})["satisfied"] is False

    # Should-Fix #3: semicolon "One of" with middle unparsed leading grade stays OR
    ast_semi_mid_unparsed = parse_prereq_to_ast(
        "One of the following: CMPT 101; 70% in CMPT 103; or CMPT 200."
    )
    assert ast_semi_mid_unparsed == logic(
        "OR", course("CMPT 101"), manual("70% in CMPT 103; or CMPT 200")
    )
    assert evaluate_ast(ast_semi_mid_unparsed, {"CMPT 101": "A"})["satisfied"] is True
    assert evaluate_ast(ast_semi_mid_unparsed, {"CMPT 200": "D"})["satisfied"] is False

    # Should-Fix #4: 3-digit credit count after course code is not prefixed with dept
    ast_credit_num = parse_prereq_to_ast("CMPT 200 and 105 credits")
    assert ast_credit_num == logic("AND", course("CMPT 200"), credit_check(105.0, []))
    assert "CMPT 105" not in json.dumps(ast_credit_num)


@pytest.mark.parametrize(
    "raw,adversarial_taken",
    [
        # PHYS 252
        (
            "A minimum grade of C- in PHYS 126 or PHYS 146, and in EASC 101, and one of MATH 114, MATH 120, or MATH 125.",
            {"PHYS 126": "A+"},
        ),
        # ENGL 496
        (
            "A minimum grade of C- in ENGL 267, 391, 392, 393, or 394 and in 9  credits of 200- or 300-level ENGL courses.",
            {"ENGL 267": "A+"},
        ),
        # ACCT 430
        (
            "MSYS 200 and minimum grade of C- in ACCT 222 or ACCT 322.",
            {"ACCT 322": "A+"},
        ),
        # BCSC 308
        (
            "A minimum grades of C- in BCSC 200 and in BCSC 307 or BCSC 301.",
            {"BCSC 301": "A+"},
        ),
        # SOCI 496
        (
            "A minimum grade of C- in SOCI 315 or 215 and consent of the department.",
            {"SOCI 315": "A+"},
        ),
        # PSYC 212
        (
            "Minimum grades of C- in PSYC 104, PSYC 105, and in STAT 151 or STAT 161 or equivalent, STAT 161 is strongly recommended.",
            {"STAT 161": "A+"},
        ),
        # MATH 335
        (
            "Minimum grades of C- in either MATH 120 or 125 and either MATH 214 and CMPT 101 OR MATH 114 and CMPT 200.",
            {"MATH 114": "A+", "CMPT 200": "A+"},
        ),
        # ECON 389
        (
            "A minimum grade of C- in the following: 1) ECON 281 or ECON 282, 2) ECON 289 or both MATH 114 and MATH 120, and 3) STAT 151 or STAT 161.",
            {"STAT 161": "A+"},
        ),
        # PHYS 020 (previously skipped AMBIGUOUS_PRECEDENCE via _has_parseable_rule)
        (
            "SCIE 010 or equivalent and MATH 010C or equivalent.",
            {"SCIE 010": "A+"},
        ),
        # PHYS 030
        (
            "PHYS 020 or equivalent AND (MATH 020-1 or MATH 020-2 or equivalent).",
            {"PHYS 020": "A+"},
        ),
        # SCIE 201
        (
            "Minimum of C- in STAT 151 or STAT 161 and any 100-level science course.",
            {"STAT 151": "A+"},
        ),
        # BICM 450
        (
            "A minimum grade of C- in BICM 320, BICM 330, or BICM 340, plus a minimum grade of C- in one additional course from the following list: BICM 310, BICM 320, BICM 330, BIOL 300, BIOL 313, GENE 369, GENE 370.",
            {"BICM 320": "A+"},
        ),
        # Mutated CMPT 272 (bypasses by_raw override)
        (
            "A minimum grade of C- in CMPT 102 or CMPT 104 or CMPT 201 and a minimum grade of C- in MATH 115 and C- in MATH 121 or MATH 126.",
            {"CMPT 102": "A+"},
        ),
    ],
)
def test_mixed_and_or_corpus_false_satisfies_fail_closed(raw, adversarial_taken):
    warnings = []
    ast = parse_prereq_to_ast(raw, warnings_out=warnings)
    assert ast["node_type"] == "MANUAL_APPROVAL"
    assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in warnings)
    assert evaluate_ast(ast, adversarial_taken)["satisfied"] is False


@pytest.mark.parametrize(
    "raw,single_course",
    [
        # NURS 384
        ("NURS 380, NURS 381, NURS 382, NURS 383 OR Program Approval.", "NURS 380"),
        # HLST 400
        ("Minimum grade of C- in HLST 354, HLST 320 OR consent of the department.", "HLST 354"),
        # CLAS 353
        (
            "A minimum grade of C- in CLAS 208, CLAS 209, CLAS 210, CLAS 250, CLAS 252, CLAS 255, CLAS 280, or consent of the department.",
            "CLAS 208",
        ),
        # ECCS 380
        (
            "ECCS 270, ECCS 275, Minimum grade of C in INTD 105, ECCS 265 or with consent of the department.",
            "ECCS 265",
        ),
        # SUST 301
        ("One of SUST 201, SUST 302, or consent of the instructor.", "SUST 201"),
    ],
)
def test_serial_or_ignores_non_course_tails(raw, single_course):
    ast = parse_prereq_to_ast(raw)
    assert len(collect_manual_texts(ast)) >= 1
    assert evaluate_ast(ast, {single_course: "A+"})["satisfied"] is False


def test_serial_or_preserves_valid_course_and_grade_tails():
    # BCSC 343 ("or in ENGL 105")
    assert parse_prereq_to_ast(
        "Minimum grades of C- in BCSC 100 and in one of ENGL 103, ENGL 104, or in ENGL 105."
    ) == logic(
        "AND",
        course("BCSC 100", "C-"),
        logic("OR", course("ENGL 103", "C-"), course("ENGL 104", "C-"), course("ENGL 105", "C-")),
    )
    # BCSC 426 ("or CR in BCSC 397")
    ast_426 = parse_prereq_to_ast(
        "Minimum of C- in two of the following; BCSC 205, BCSC 312, BCSC 320, BCSC 322, BCSC 323, BCSC 324, BCSC 415, BCSC 423, BCSC 425, ENGL 102, ENGL 288, BCSC 313 or CR in BCSC 397."
    )
    assert ast_426["node_type"] == "AT_LEAST_N"
    assert ast_426["count"] == 2
    assert len(ast_426["children"]) == 13
    # EASC 334
    assert parse_prereq_to_ast("A minimum grade of C- in EASC 221, EASC 225, or ANTH 206.") == logic(
        "OR", course("EASC 221", "C-"), course("EASC 225", "C-"), course("ANTH 206", "C-")
    )
    # CLAS 315
    assert parse_prereq_to_ast(
        "A minimum grade of C- in CLAS 209, CLAS 210 or CLAS 271; or a minimum grade of C- in CLAS 280 and permission of instructor."
    ) == logic(
        "OR",
        course("CLAS 209", "C-"),
        course("CLAS 210", "C-"),
        course("CLAS 271", "C-"),
        logic("AND", course("CLAS 280", "C-"), manual("permission of instructor.")),
    )


@pytest.mark.parametrize(
    "raw,adversarial_taken",
    [
        # BIOL 315
        (
            "Minimum grades of C- in two 200-level or higher Biological Sciences courses (BICM, BIOL, BOTN, GENE, or ZOOL), of which one must be BIOL 207 or BIOL 208.",
            {"BIOL 208": "A+"},
        ),
        # HIST 476
        (
            "Minimum grades of C- in 9 credits of 200- or 300-level HIST, including at least 3 credits from HIST 204, HIST 205, HIST 304, or HIST 308.",
            {"HIST 205": "A+"},
        ),
        # HIST 411
        (
            "Minimum grades of C- in 9 credits of 200- or 300-level HIST, including at least 3 credits from HIST 206, HIST 211, or HIST 311.",
            {"HIST 211": "A+"},
        ),
        # Mutated CMPT 310 prose ending in a course code followed by bare OR branch
        (
            "A minimum grade of C- in CMPT 200, or a current student in the Cybersecurity Studies Minor who completed CYCS 200 or CYCS 201.",
            {"CYCS 201": "A+"},
        ),
    ],
)
def test_or_splitting_prose_ending_in_course_code_fails_closed(raw, adversarial_taken):
    ast = parse_prereq_to_ast(raw)
    assert ast["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast, adversarial_taken)["satisfied"] is False


def test_or_prose_course_code_guard_preserves_valid_branches():
    # CMPT 310: MANUAL branch is last child (not followed by a bare course branch)
    ast_310 = parse_prereq_to_ast(
        "A minimum grade of C- in CMPT 200, or a current student in the Cybersecurity Studies Minor with a minimum grade of C- in CYCS 200."
    )
    assert evaluate_ast(ast_310, {"CMPT 200": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_310, {"CYCS 200": "A+"})["satisfied"] is False

    # Mutated CMPT 310 with embedded "minimum grade of C- in CYCS 200 or CYCS 201":
    # _protect_unparsed_grade_clauses wraps the trailing prose clause safely.
    ast_310_mut = parse_prereq_to_ast(
        "A minimum grade of C- in CMPT 200, or a current student in the Cybersecurity Studies Minor with a minimum grade of C- in CYCS 200 or CYCS 201."
    )
    assert evaluate_ast(ast_310_mut, {"CMPT 200": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_310_mut, {"CYCS 201": "A+"})["satisfied"] is False

    # SPAN 360: mixed-case Span 230 does not end in an uppercase course code
    ast_360 = parse_prereq_to_ast("A minimum grade of C- in Span 230 or any 300-level SPAN course.")
    assert evaluate_ast(ast_360, {"SPAN 301": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_360, {"SPAN 230": "A+"})["satisfied"] is False

    # Explicit leading grade scope on next branch preserves valid OR alternative
    ast_graded_rhs = parse_prereq_to_ast(
        "Minimum grade of 70% in CMPT 101 or a minimum grade of C- in CMPT 103"
    )
    assert ast_graded_rhs == logic(
        "OR",
        manual("Minimum grade of 70% in CMPT 101"),
        course("CMPT 103", "C-"),
    )
    assert evaluate_ast(ast_graded_rhs, {"CMPT 103": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_graded_rhs, {"CMPT 103": "D"})["satisfied"] is False


def test_disjoint_course_allocation_prevents_double_counting():
    # P0964 (26 ENGL courses): ENGL 102 cannot double-count for 3 credits of ENGL
    ast_engl = parse_prereq_to_ast(
        "Minimum grades of C- in ENGL 102 and in three credits of university ENGL, "
        "not including ENGL 108, ENGL 111, ENGL 199, or ENGL 211."
    )
    assert evaluate_ast(ast_engl, {"ENGL 102": "A"})["satisfied"] is False
    assert evaluate_ast(ast_engl, {"ENGL 102": "A", "ENGL 108": "A"})["satisfied"] is False
    assert evaluate_ast(ast_engl, {"ENGL 102": "C-", "ENGL 103": "C-"})["satisfied"] is True

    # Strict & lenient IP on P0964
    res_strict_ip = evaluate_ast(
        ast_engl, {"ENGL 102": "A", "ENGL 103": "IP"}, allow_in_progress=False
    )
    assert res_strict_ip["satisfied"] is False
    assert res_strict_ip["in_progress"] == ["ENGL 103"]
    res_lenient_ip = evaluate_ast(
        ast_engl, {"ENGL 102": "A", "ENGL 103": "IP"}, allow_in_progress=True
    )
    assert res_lenient_ip["satisfied"] is True
    assert res_lenient_ip["in_progress"] == ["ENGL 103"]

    # P0486 (BCSC 205): ENGL 102 cannot double-count for 3 credits of ENGL
    ast_bcsc = parse_prereq_to_ast(
        "ENGL 102 and either 3 credits of ENGL (not including ENGL 108, ENGL 111, or ENGL 211) "
        "or any 100-200 level BCSC course."
    )
    assert evaluate_ast(ast_bcsc, {"ENGL 102": "A"})["satisfied"] is False
    assert evaluate_ast(ast_bcsc, {"ENGL 102": "D", "ENGL 103": "D"})["satisfied"] is True
    assert evaluate_ast(ast_bcsc, {"ENGL 102": "D", "BCSC 100": "D"})["satisfied"] is True

    # P0271 (ENGL 488): ENGL 288 cannot double-count for both OR branch and 9 credits of ENGL
    ast_488 = parse_prereq_to_ast(
        "A minimum grade of C- in one of ENGL 288 or BCSC 205 and in 9 credits of 200- or 300-level ENGL courses."
    )
    assert evaluate_ast(
        ast_488, {"ENGL 288": "C-", "ENGL 205": "C-", "ENGL 206": "C-"}
    )["satisfied"] is False
    # Backtracking: picks BCSC 205 so ENGL 288 counts toward the 9 ENGL credits
    assert evaluate_ast(
        ast_488, {"ENGL 288": "A", "BCSC 205": "A", "ENGL 205": "A", "ENGL 206": "A"}
    )["satisfied"] is True
    # Prefers completed assignment over IP when both exist
    res_488_pref = evaluate_ast(
        ast_488,
        {"ENGL 288": "A", "BCSC 205": "A", "ENGL 205": "A", "ENGL 206": "A", "ENGL 207": "IP"},
        allow_in_progress=True,
    )
    assert res_488_pref["satisfied"] is True
    assert res_488_pref["in_progress"] == []

    # Template 044 duplicate-dept mutation: two 200-level CHEM courses require 2 distinct courses
    ast_dup_lvl = parse_prereq_to_ast(
        "Minimum grades of C- in a 200-level CHEM course and a 200-level CHEM course."
    )
    assert evaluate_ast(ast_dup_lvl, {"CHEM 201": "C-"})["satisfied"] is False
    assert evaluate_ast(ast_dup_lvl, {"CHEM 201": "C-", "CHEM 202": "C-"})["satisfied"] is True

    # Overlapping LEVEL_CHECK backtracking: CHEM/BIOL + CHEM
    ast_overlap_lvl = logic(
        "AND",
        level_check(["CHEM", "BIOL"], 200, 299, 1, "C-"),
        level_check(["CHEM"], 200, 299, 1, "C-"),
    )
    assert evaluate_ast(ast_overlap_lvl, {"CHEM 201": "C-"})["satisfied"] is False
    assert evaluate_ast(ast_overlap_lvl, {"CHEM 201": "C-", "BIOL 201": "C-"})["satisfied"] is True

    # Unscoped total credit check still counts all earned courses (including CMPT 200)
    ast_unscoped_cr = parse_prereq_to_ast("CMPT 200 and 6 credits.")
    assert evaluate_ast(ast_unscoped_cr, {"CMPT 200": "D", "ENGL 102": "D"})["satisfied"] is True
    assert evaluate_ast(ast_unscoped_cr, {"CMPT 200": "D"})["satisfied"] is False

    # AT_LEAST_N with overlapping scoped wildcard must allocate distinct courses
    ast_aln_wc = at_least_n(
        2,
        course("CHEM 201", "C-"),
        level_check(["CHEM"], 200, 299, 1, "C-"),
        course("BIOL 201", "C-"),
    )
    assert evaluate_ast(ast_aln_wc, {"CHEM 201": "A"})["satisfied"] is False
    assert evaluate_ast(ast_aln_wc, {"CHEM 201": "C-", "CHEM 202": "C-"})["satisfied"] is True
    assert evaluate_ast(ast_aln_wc, {"CHEM 201": "C-", "BIOL 201": "C-"})["satisfied"] is True
