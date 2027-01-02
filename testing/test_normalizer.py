import pytest

from ingest.prereq_parser import normalize_prereq_str

NORMALIZER_CASES = [
    # Shorthand & Slashes
    ("CMPT 101, 103, or 200", "CMPT 101 or CMPT 103 or CMPT 200"),
    ("MATH 114 / 115 or 120 / 125", "(MATH 114 or MATH 115) or (MATH 120 or MATH 125)"),
    ("STAT 151, 161, 252", "STAT 151 and STAT 161 and STAT 252"),
    # Grade Constraints
    (
        "A minimum grade of C- in CMPT 101 or ENCP 100",
        "A minimum grade of C- in CMPT 101 or ENCP 100",
    ),
    (
        "Minimum grade of C in CMPT 201, CMPT 204, and MATH 114",
        "Minimum grade of C in CMPT 201 and CMPT 204 and MATH 114",
    ),
    (
        "CMPT 103 with a minimum grade of B and CMPT 200 with a minimum grade of C-",
        "CMPT 103 with a minimum grade of B and CMPT 200 with a minimum grade of C-",
    ),
    # Quantifiers & Disjunctions
    (
        "One of CMPT 101, CMPT 103, or CMPT 114",
        "(CMPT 101 or CMPT 103 or CMPT 114)",
    ),
    (
        "One of CMPT 101 or 103, and one of MATH 114 or 120",
        "(CMPT 101 or CMPT 103) and (MATH 114 or MATH 120)",
    ),
    (
        "Either CMPT 200 or CMPT 201, and STAT 151",
        "(CMPT 200 or CMPT 201) and STAT 151",
    ),
    # Compound & Delimiters
    (
        "CMPT 201, CMPT 204; MATH 114 or MATH 125; and STAT 151",
        "CMPT 201 and CMPT 204; MATH 114 or MATH 125; and STAT 151",
    ),
    (
        "CMPT 101 and CMPT 103 or CMPT 114 and CMPT 115",
        "CMPT 101 and CMPT 103 or CMPT 114 and CMPT 115",
    ),
    # Non-Standard & Mixed
    ("Consent of department.", "Consent of department."),
    (
        "A minimum grade of C- in CMPT 101 or ENCP 100 or three credits of intermediate CSE including CSE 2120.",
        "A minimum grade of C- in CMPT 101 or ENCP 100 or three credits of intermediate CSE including CSE 2120.",
    ),
    (
        "Admission to the Computing Science Major, and CMPT 200.",
        "Admission to the Computing Science Major and CMPT 200.",
    ),
    # Empty / N/A
    ("", "N/A"),
    ("   ", "N/A"),
    ("n/a", "N/A"),
    ("N/A", "N/A"),
    # and/or and quantifier comma boundary
    ("CMPT 101 and/or CMPT 103", "CMPT 101 or CMPT 103"),
    (
        "One of CMPT 101 or CMPT 103, STAT 151, and MATH 114.",
        "(CMPT 101 or CMPT 103) and STAT 151 and MATH 114.",
    ),
    (
        "One of the following courses: CMPT 101, CMPT 103, or CMPT 200.",
        "(CMPT 101 or CMPT 103 or CMPT 200).",
    ),
    (
        "One of the following: CMPT 101; CMPT 103; or CMPT 200.",
        "(CMPT 101; CMPT 103; or CMPT 200).",
    ),
]


@pytest.mark.parametrize("raw,expected", NORMALIZER_CASES)
def test_normalize_prereq_str(raw, expected):
    assert normalize_prereq_str(raw) == expected
