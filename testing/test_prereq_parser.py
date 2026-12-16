import pytest

from ingest.prereq_parser import parse_prereq_to_ast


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
def test_empty_and_na_return_empty_and(raw):
    assert parse_prereq_to_ast(raw) == {"node_type": "AND", "children": []}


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
    assert parse_prereq_to_ast("CMPT 101 and CMPT 103 or CMPT 114 and CMPT 115") == logic(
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
