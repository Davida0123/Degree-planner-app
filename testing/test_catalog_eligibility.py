"""Tests for degree.catalog corpus-backed AST index and eligibility engine."""

from __future__ import annotations

import pytest

from degree.catalog import (
    DISPLAY_STATUS_MAP,
    STATUS_CHECK_MANUALLY,
    STATUS_ELIGIBLE,
    STATUS_INELIGIBLE,
    STATUS_UNKNOWN,
    CorpusCatalog,
    collect_manual_texts,
    is_preparatory_course,
    load_corpus_catalog,
    normalize_course_code,
    normalize_grade,
    normalize_transcript,
    parse_course_code,
)
from ingest.corpus_audit import DEFAULT_CORPUS_PATH, load_corpus
from ingest.prereq_parser import evaluate_ast


def _has_manual(node: dict | None) -> bool:
    if not node:
        return False
    if node.get("node_type") == "MANUAL_APPROVAL":
        return True
    return any(_has_manual(child) for child in node.get("children", []))


class TestNormalizationAndHelpers:
    def test_normalize_course_code_and_grade(self):
        assert normalize_course_code("  cmpt   200 ") == "CMPT 200"
        assert normalize_grade(" c\u2013 ") == "C-"
        assert normalize_grade("B\u2212") == "B-"

    def test_parse_course_code_and_preparatory(self):
        assert parse_course_code("CMPT 200") == ("CMPT", 200, False)
        assert parse_course_code("MATH 030-1") == ("MATH", 30, True)
        assert parse_course_code("BIOL 030") == ("BIOL", 30, True)
        assert parse_course_code("HLST 0106") == ("HLST", 106, True)
        assert parse_course_code("ANTH 499A") == ("ANTH", 499, False)
        assert parse_course_code("NOT A CODE") is None
        assert is_preparatory_course("MATH 030-1") is True
        assert is_preparatory_course("CMPT 101") is False

    def test_normalize_transcript_collapses_identical_duplicates(self):
        taken = {"cmpt 101": "a", "CMPT  101": "A"}
        assert normalize_transcript(taken) == {"CMPT 101": "A"}

    def test_normalize_transcript_rejects_conflicting_duplicates(self):
        with pytest.raises(ValueError, match="Conflicting grades"):
            normalize_transcript({"cmpt 101": "A", "CMPT  101": "B"})


class TestCorpusLoadingAndCaching:
    def test_loads_frozen_corpus_without_local_catalog(self):
        catalog = load_corpus_catalog()
        assert len(catalog.known_courses) == 2195
        assert catalog.get_raw_prereq("CMPT 101") == "N/A"
        assert catalog.get_ast("CMPT 101") == {"node_type": "NONE"}
        assert catalog.get_credits("BIOL 030") == 0.0
        assert catalog.get_credits("ANTH 396") == 6.0
        assert catalog.get_credits("CMPT 200") == 3.0

    def test_cached_catalog_returns_deep_copied_asts(self):
        cat_a = load_corpus_catalog()
        cat_b = load_corpus_catalog()
        assert cat_a is cat_b

        ast = cat_a.get_ast("CMPT 200")
        assert ast is not None
        ast["min_grade"] = "A+"
        ast_fresh = cat_b.get_ast("CMPT 200")
        assert ast_fresh is not None
        assert ast_fresh["min_grade"] == "C-"

        res = cat_a.can_take("CMPT 200", {"CMPT 103": "C-"})
        res["ast"]["min_grade"] = "A+"
        assert cat_b.get_ast("CMPT 200")["min_grade"] == "C-"

    def test_from_catalog_extracts_credits_and_lab_flags(self):
        custom = {
            "BIOL 107": {
                "Prerequisites": "N/A",
                "Credits": "3",
                "Schedule": "(3-3-0)",
            },
            "BIOL 101": {
                "Prerequisites": "N/A",
                "Credits": "3",
                "Schedule": "(3-0-0)",
            },
            "ANTH 396": {
                "Prerequisites": "N/A",
                "Credits": "6",
                "Schedule": "(0-6-0)",
            },
            "BIOL 030": {
                "Prerequisites": "N/A",
                "Credits": "5",
                "Schedule": "(5-0-0)",
            },
        }
        cat = CorpusCatalog.from_catalog(custom)
        assert cat.get_credits("BIOL 107") == 3.0
        assert cat.get_credits("ANTH 396") == 6.0
        assert cat.get_credits("BIOL 030") == 0.0
        assert cat.lab_courses == frozenset({"BIOL 107", "ANTH 396"})

    def test_from_catalog_rejects_duplicate_normalized_keys_and_bad_credits(self):
        with pytest.raises(ValueError, match="Duplicate course code"):
            CorpusCatalog.from_catalog(
                {
                    "cmpt 101": {"Prerequisites": "N/A"},
                    "CMPT  101": {"Prerequisites": "N/A"},
                }
            )

        zero_cat = CorpusCatalog.from_catalog(
            {
                "CMPT 101": {"Prerequisites": "N/A", "Credits": "0", "Schedule": "(1-0-0)"},
                "BIOL 030": {"Prerequisites": "N/A", "Credits": "5", "Schedule": "(5-3-0)"},
            }
        )
        assert zero_cat.get_credits("CMPT 101") == 0.0
        assert zero_cat.course_credits == {"CMPT 101": 0.0, "BIOL 030": 5.0}
        # 000-level preparatory course with lab hours must NOT enter lab_courses
        assert zero_cat.lab_courses == frozenset()
        assert zero_cat.get_credits("NOT A CODE") == 0.0

        for bad_cr in ("-3", "nan", "inf", True):
            with pytest.raises(ValueError, match="Credits must be"):
                CorpusCatalog.from_catalog(
                    {"CMPT 101": {"Prerequisites": "N/A", "Credits": bad_cr}}
                )

        with pytest.raises(ValueError, match="default_credits"):
            zero_cat.get_credits("MATH 114", default_credits=-1.0)


class TestCanTakeManualAndFailClosed:
    def test_unknown_course_fails_closed(self):
        cat = load_corpus_catalog()
        res = cat.can_take("FAKE 999", {"CMPT 101": "A"})
        assert res["status"] == STATUS_UNKNOWN
        assert res["display_status"] == DISPLAY_STATUS_MAP[STATUS_UNKNOWN]
        assert res["eligible"] is False
        assert res["check_manually"] is True
        assert res["known_in_catalog"] is False
        assert res["manual_only_blocker"] is False
        assert res["ast"] is None
        assert res["raw_prerequisites"] is None

    def test_pure_manual_approval_never_eligible(self):
        cat = load_corpus_catalog()
        all_ap = {c: "A+" for c in cat.known_courses if c not in {"CMPT 399", "CMPT 499"}}
        for code in ("CMPT 399", "CMPT 499"):
            res = cat.can_take(code, all_ap)
            assert res["status"] == STATUS_CHECK_MANUALLY
            assert res["display_status"] == "check manually"
            assert res["eligible"] is False
            assert res["check_manually"] is True
            assert res["manual_only_blocker"] is True
            assert res["manual_requirements"] == ["Consent of the department."]

    def test_and_with_manual_approval_surfaces_check_manually(self):
        cat = load_corpus_catalog()
        # Without CMPT 395
        res_missing = cat.can_take("CMPT 496", {"CMPT 201": "A"})
        assert res_missing["status"] == STATUS_CHECK_MANUALLY
        assert res_missing["display_status"] == "check manually"
        assert res_missing["eligible"] is False
        assert res_missing["check_manually"] is True
        assert res_missing["manual_only_blocker"] is False
        assert any("CMPT 395" in m for m in res_missing["missing"])
        assert "consent of the department." in res_missing["manual_requirements"]

        # With CMPT 395 satisfied: still NEVER eligible!
        res_met = cat.can_take("CMPT 496", {"CMPT 395": "A-"})
        assert res_met["status"] == STATUS_CHECK_MANUALLY
        assert res_met["display_status"] == "check manually"
        assert res_met["eligible"] is False
        assert res_met["check_manually"] is True
        assert res_met["manual_only_blocker"] is True
        assert "consent of the department." in res_met["manual_requirements"]

        # Same check for CMPT 497
        res_497 = cat.can_take("CMPT 497", {"CMPT 395": "A"})
        assert res_497["status"] == STATUS_CHECK_MANUALLY
        assert res_497["eligible"] is False
        assert res_497["manual_only_blocker"] is True

    def test_partial_manual_parser_and_courses_fail_closed(self):
        cat = load_corpus_catalog()
        for code in ("HIST 308", "PSYC 301"):
            res = cat.can_take(code, {})
            assert res["status"] == STATUS_CHECK_MANUALLY
            assert res["display_status"] == "check manually"
            assert res["eligible"] is False
            assert res["check_manually"] is True
            assert len(res["manual_requirements"]) >= 1

    def test_or_with_manual_approval_allows_satisfied_structured_branch(self):
        cat = load_corpus_catalog()
        # Without structured branch -> check manually
        assert cat.can_take("CMPT 103", {})["status"] == STATUS_CHECK_MANUALLY
        assert cat.can_take("CMPT 103", {})["eligible"] is False
        assert cat.can_take("CMPT 103", {})["manual_only_blocker"] is True

        assert cat.can_take("CMPT 310", {})["status"] == STATUS_CHECK_MANUALLY
        assert cat.can_take("CMPT 310", {})["eligible"] is False
        assert cat.can_take("CMPT 310", {})["manual_only_blocker"] is True

        # With structured branch -> eligible
        res_103 = cat.can_take("CMPT 103", {"CMPT 101": "C-"})
        assert res_103["status"] == STATUS_ELIGIBLE
        assert res_103["eligible"] is True
        assert res_103["check_manually"] is False
        assert res_103["manual_requirements"] == []

        res_310 = cat.can_take("CMPT 310", {"CMPT 200": "C-"})
        assert res_310["status"] == STATUS_ELIGIBLE
        assert res_310["eligible"] is True
        assert res_310["check_manually"] is False
        assert res_310["manual_requirements"] == []

    def test_direct_init_normalizes_keys_and_lab_courses(self):
        cat = CorpusCatalog(
            raw_prereqs={"cmpt  101": "N/A"},
            asts={"cmpt  101": {"node_type": "NONE"}},
            lab_courses=frozenset({"biol  107", "BIOL 030", "BAD CODE"}),
        )
        assert cat.known_courses == frozenset({"CMPT 101"})
        assert cat.lab_courses == frozenset({"BIOL 107"})
        assert cat.get_ast("CMPT 101") == {"node_type": "NONE"}

        with pytest.raises(ValueError, match="Duplicate course code"):
            CorpusCatalog(
                raw_prereqs={"cmpt 101": "N/A", "CMPT  101": "N/A"},
                asts={"CMPT 101": {"node_type": "NONE"}},
            )
        with pytest.raises(ValueError, match="Duplicate course code in asts"):
            CorpusCatalog(
                raw_prereqs={"CMPT 101": "N/A"},
                asts={
                    "cmpt 101": {"node_type": "NONE"},
                    "CMPT  101": {"node_type": "NONE"},
                },
            )

    def test_synthetic_disjoint_allocation_manual_fallback(self):
        ast = {
            "node_type": "AND",
            "children": [
                {
                    "node_type": "OR",
                    "children": [
                        {"node_type": "COURSE_CHECK", "course_code": "CMPT 101", "min_grade": "D"},
                        {"node_type": "MANUAL_APPROVAL", "raw_text": "dept consent"},
                    ],
                },
                {
                    "node_type": "LEVEL_CHECK",
                    "departments": ["CMPT"],
                    "min_level": 100,
                    "max_level": 199,
                    "count": 1,
                    "min_grade": "D",
                    "exclude": [],
                },
            ],
        }
        cat = CorpusCatalog(
            raw_prereqs={"CMPT 101": "N/A", "TEST 200": "synthetic"},
            asts={"CMPT 101": {"node_type": "NONE"}, "TEST 200": ast},
        )
        res = cat.can_take("TEST 200", {"CMPT 101": "A"})
        assert res["status"] == STATUS_CHECK_MANUALLY
        assert res["eligible"] is False
        assert res["manual_only_blocker"] is True
        assert res["manual_requirements"] == ["dept consent"]

    def test_strict_catalog_excludes_unknown_explicit_codes_from_sibling_wildcards(self):
        and_ast = {
            "node_type": "AND",
            "children": [
                {"node_type": "COURSE_CHECK", "course_code": "FAKE 101", "min_grade": "A"},
                {
                    "node_type": "LEVEL_CHECK",
                    "departments": ["FAKE"],
                    "min_level": 100,
                    "max_level": 199,
                    "count": 1,
                    "min_grade": "D",
                    "exclude": [],
                },
            ],
        }
        or_ast = {
            "node_type": "OR",
            "children": list(and_ast["children"]),
        }
        cat = CorpusCatalog(
            raw_prereqs={"TEST 201": "and", "TEST 202": "or"},
            asts={"TEST 201": and_ast, "TEST 202": or_ast},
        )
        res_and = cat.can_take("TEST 201", {"FAKE 101": "C"}, strict_catalog=True)
        assert res_and["eligible"] is False
        assert "FAKE 101" in res_and["missing"]
        assert any("100-level FAKE" in m for m in res_and["missing"])

        res_or = cat.can_take("TEST 202", {"FAKE 101": "C"}, strict_catalog=True)
        assert res_or["eligible"] is False
        assert res_or["status"] == STATUS_INELIGIBLE

    def test_preparatory_ip_courses_excluded_from_credit_check_in_progress(self):
        cat = load_corpus_catalog()
        other_27 = {
            "CMPT 101": "A", "CMPT 103": "A", "MATH 114": "A",
            "MATH 120": "A", "STAT 151": "A", "ENGL 102": "A",
            "ENGL 103": "A", "PHIL 100": "A", "HIST 100": "A",
        }
        res_allow = cat.can_take(
            "AGAD 203",
            {**other_27, "BIOL 030": "IP", "CMPT 200": "IP"},
            allow_in_progress=True,
        )
        assert res_allow["eligible"] is True
        assert res_allow["in_progress"] == ["CMPT 200"]

        res_strict = cat.can_take("AGAD 203", {"BIOL 030": "IP"}, allow_in_progress=False)
        assert res_strict["status"] == STATUS_INELIGIBLE
        assert res_strict["in_progress"] == []

        # Explicitly referenced preparatory IP course still surfaces normally
        res_prep = cat.can_take("BIOL 030", {"BIOL 020": "IP"}, allow_in_progress=False)
        assert res_prep["in_progress"] == ["BIOL 020"]

    def test_empty_or_none_raw_text_manual_approval_fails_closed(self):
        for bad_raw in ("", "   ", None):
            custom = CorpusCatalog(
                raw_prereqs={"TEST 499": ""},
                asts={"TEST 499": {"node_type": "MANUAL_APPROVAL", "raw_text": bad_raw}},
            )
            res = custom.can_take("TEST 499", {})
            assert res["status"] == STATUS_CHECK_MANUALLY
            assert res["display_status"] == "check manually"
            assert res["eligible"] is False
            assert res["check_manually"] is True
            assert res["manual_only_blocker"] is True
            assert res["manual_requirements"] == ["Manual approval required"]

    def test_satisfied_or_manual_child_does_not_mask_missing_and_sibling(self):
        cat = load_corpus_catalog()
        # EASC 323: AND(EASC 101, EASC 102, OR(CHEM 102, manual, manual))
        easc_missing = cat.can_take("EASC 323", {"CHEM 102": "A"})
        assert easc_missing["status"] == STATUS_INELIGIBLE
        assert easc_missing["eligible"] is False
        assert easc_missing["manual_requirements"] == []

        easc_manual = cat.can_take("EASC 323", {"EASC 101": "A", "EASC 102": "A"})
        assert easc_manual["status"] == STATUS_CHECK_MANUALLY
        assert easc_manual["eligible"] is False
        assert easc_manual["manual_only_blocker"] is True
        assert easc_manual["manual_requirements"]

        # POLS 490: AND(POLS 200..264, OR(POLS 244, POLS 265, manual))
        pols_missing = cat.can_take("POLS 490", {"POLS 244": "A"})
        assert pols_missing["status"] == STATUS_INELIGIBLE
        assert pols_missing["manual_requirements"] == []

    def test_course_cannot_self_satisfy_own_prerequisites(self):
        cat = load_corpus_catalog()
        # Explicit repros: CMPT 230 and AGAD 229
        ip_self = cat.can_take("CMPT 230", {"CMPT 230": "IP"}, allow_in_progress=True)
        assert ip_self["eligible"] is False
        assert ip_self["status"] == STATUS_INELIGIBLE

        done_self = cat.can_take("CMPT 230", {"CMPT 230": "C-"})
        assert done_self["eligible"] is False
        assert done_self["status"] == STATUS_INELIGIBLE
        assert done_self["already_completed"] is True

        # AGAD 229 requires 30 credits + consent; 27 other credits + AGAD 229 IP must stay < 30
        other_27 = {f"CMPT {101}": "A", "CMPT 103": "A", "MATH 114": "A", "MATH 120": "A", "STAT 151": "A", "ENGL 102": "A", "ENGL 103": "A", "PHIL 100": "A", "HIST 100": "A"}
        agad_self = cat.can_take(
            "AGAD 229",
            {**other_27, "AGAD 229": "IP"},
            allow_in_progress=True,
        )
        assert agad_self["eligible"] is False
        assert agad_self["status"] == STATUS_CHECK_MANUALLY
        assert agad_self["manual_only_blocker"] is False

        # Corpus-wide gate: no non-NONE course may ever self-satisfy under A+ or IP
        for code in sorted(cat.known_courses):
            ast = cat.get_ast(code)
            if not ast or ast.get("node_type") == "NONE":
                continue
            res_ap = cat.can_take(code, {code: "A+"}, allow_in_progress=False)
            assert res_ap["eligible"] is False, f"{code} self-satisfied with A+"
            res_ip = cat.can_take(code, {code: "IP"}, allow_in_progress=True)
            assert res_ip["eligible"] is False, f"{code} self-satisfied with IP"

    def test_corpus_wide_manual_approval_safety_gate(self):
        cat = load_corpus_catalog()
        manual_courses = [
            code
            for code in sorted(cat.known_courses)
            if _has_manual(cat.get_ast(code))
        ]
        assert len(manual_courses) == 403

        all_ap_base = {code: "A+" for code in cat.known_courses}
        for code in manual_courses:
            ast = cat.get_ast(code)
            assert ast is not None
            manual_texts = collect_manual_texts(ast)
            assert manual_texts, f"Expected non-empty manual text for {code}"

            for label, transcript in (("empty", {}), ("all_ap", {k: v for k, v in all_ap_base.items() if k != code})):
                eval_res = evaluate_ast(ast, transcript)
                res = cat.can_take(code, transcript)

                if not eval_res["satisfied"]:
                    assert res["eligible"] is False, f"{code} ({label}) falsely eligible"
                    assert res["status"] == STATUS_CHECK_MANUALLY, f"{code} ({label}) wrong status {res['status']}"
                    assert res["display_status"] == "check manually"
                    assert res["manual_requirements"] == manual_texts
                else:
                    assert res["status"] == STATUS_ELIGIBLE

                # Pure MANUAL_APPROVAL or AND(..., MANUAL_APPROVAL) must NEVER be eligible
                if ast.get("node_type") == "MANUAL_APPROVAL":
                    assert res["eligible"] is False, f"Pure manual {code} ({label}) was eligible"
                    assert res["status"] == STATUS_CHECK_MANUALLY
                elif ast.get("node_type") == "AND" and any(
                    c.get("node_type") == "MANUAL_APPROVAL" for c in ast.get("children", [])
                ):
                    assert res["eligible"] is False, f"AND+manual {code} ({label}) was eligible"
                    assert res["status"] == STATUS_CHECK_MANUALLY


class TestGradesStrictCatalogAndPreparatory:
    def test_grade_boundaries_and_non_letter_grades(self):
        cat = load_corpus_catalog()
        assert cat.can_take("CMPT 200", {"CMPT 103": "D"})["status"] == STATUS_INELIGIBLE
        assert cat.can_take("CMPT 200", {"CMPT 103": "C-"})["status"] == STATUS_ELIGIBLE
        assert cat.can_take("CMPT 200", {"CMPT 103": "C\u2013"})["status"] == STATUS_ELIGIBLE

        # CR/TR satisfy C- but fail C (CMPT 464 requires C in CMPT 201 and C- in CMPT 395)
        assert cat.can_take("CMPT 200", {"CMPT 103": "CR"})["eligible"] is True
        assert cat.can_take("CMPT 200", {"CMPT 103": "TR"})["eligible"] is True
        assert cat.can_take("CMPT 464", {"CMPT 395": "CR", "CMPT 201": "CR"})["eligible"] is False
        assert cat.can_take("CMPT 464", {"CMPT 395": "CR", "CMPT 201": "TR"})["eligible"] is False
        assert cat.can_take("CMPT 464", {"CMPT 395": "CR", "CMPT 201": "C"})["eligible"] is True

        for bad_grade in ("F", "W", "NC", "NCR", "AU", "AW", "IN", "D-", "PASS"):
            res = cat.can_take("CMPT 200", {"CMPT 103": bad_grade})
            assert res["eligible"] is False, f"{bad_grade} should not satisfy CMPT 200"
            assert res["status"] == STATUS_INELIGIBLE

    def test_in_progress_strict_vs_conditional(self):
        cat = load_corpus_catalog()
        strict = cat.can_take("CMPT 200", {"CMPT 103": "IP"}, allow_in_progress=False)
        assert strict["eligible"] is False
        assert strict["status"] == STATUS_INELIGIBLE
        assert strict["conditional"] is False
        assert strict["in_progress"] == ["CMPT 103"]

        cond = cat.can_take("CMPT 200", {"CMPT 103": "IP"}, allow_in_progress=True)
        assert cond["eligible"] is True
        assert cond["status"] == STATUS_ELIGIBLE
        assert cond["conditional"] is True
        assert cond["in_progress"] == ["CMPT 103"]

    def test_strict_catalog_blocks_unknown_wildcards_but_allows_legacy_course_checks(self):
        cat = load_corpus_catalog()
        # Unknown 200-level course must NOT satisfy CMPT 311's LEVEL_CHECK
        assert cat.can_take("CMPT 311", {"FAKE 201": "A"}, strict_catalog=True)["eligible"] is False
        # Real 200-level course satisfies CMPT 311
        assert cat.can_take("CMPT 311", {"CMPT 200": "C-"}, strict_catalog=True)["eligible"] is True
        # Legacy ENCP 100 in CMPT 103's explicit COURSE_CHECK still satisfies it
        assert cat.can_take("CMPT 103", {"ENCP 100": "B"}, strict_catalog=True)["eligible"] is True
        # Unknown course must NOT count toward CREDIT_CHECK (e.g. AGAD 229 requires 30 credits)
        fake_30 = {f"FAKE {101 + i}": "A" for i in range(10)}
        assert cat.can_take("AGAD 229", fake_30, strict_catalog=True)["manual_only_blocker"] is False
        # Preparatory 000-level course earns 0.0 credits in CREDIT_CHECK
        prep_courses = {c: "A" for c in sorted(cat.known_courses) if is_preparatory_course(c)}
        assert len(prep_courses) >= 10
        assert cat.can_take("AGAD 229", prep_courses, strict_catalog=True)["manual_only_blocker"] is False
        # Preparatory course still satisfies its explicit COURSE_CHECK (BIOL 030 requires BIOL 020)
        assert cat.can_take("BIOL 030", {"BIOL 020": "C"}, strict_catalog=True)["eligible"] is True


class TestEligibleNext:
    def test_eligible_next_partitions_and_excludes_completed_ip_and_prep(self):
        cat = load_corpus_catalog()
        taken = {
            "CMPT 101": "A",
            "CMPT 103": "A-",
            "CMPT 200": "IP",
            "CMPT 250": "W",  # Withdrawn: must remain eligible for retake
        }
        result = cat.eligible_next(taken, departments={"CMPT"})

        elig_codes = [r["course_code"] for r in result["eligible"]]
        manual_codes = [r["course_code"] for r in result["check_manually"]]
        inelig_codes = [r["course_code"] for r in result["ineligible"]]

        # Completed and IP excluded
        assert "CMPT 101" in result["excluded_completed"]
        assert "CMPT 103" in result["excluded_completed"]
        assert "CMPT 200" in result["excluded_in_progress"]
        for bucket in (elig_codes, manual_codes, inelig_codes):
            assert "CMPT 101" not in bucket
            assert "CMPT 103" not in bucket
            assert "CMPT 200" not in bucket

        # Failed/withdrawn remains evaluable (CMPT 250 is eligible via CMPT 101)
        assert "CMPT 250" in elig_codes
        assert "CMPT 399" in manual_codes
        assert "CMPT 496" in manual_codes
        assert "CMPT 399" not in elig_codes
        assert "CMPT 496" not in elig_codes

        # Disjoint and sorted
        assert elig_codes == sorted(elig_codes)
        assert manual_codes == sorted(manual_codes)
        assert inelig_codes == sorted(inelig_codes)
        assert set(elig_codes).isdisjoint(manual_codes)
        assert set(elig_codes).isdisjoint(inelig_codes)
        assert set(manual_codes).isdisjoint(inelig_codes)

        # Counts match list lengths and status matches can_take 1-to-1
        assert result["counts"] == {
            "eligible": len(elig_codes),
            "check_manually": len(manual_codes),
            "ineligible": len(inelig_codes),
            "total_evaluated": len(elig_codes) + len(manual_codes) + len(inelig_codes),
        }
        for row in result["eligible"]:
            assert row["status"] == cat.can_take(row["course_code"], taken)["status"] == STATUS_ELIGIBLE
        for row in result["check_manually"]:
            assert row["status"] == cat.can_take(row["course_code"], taken)["status"]

        # Preparatory courses excluded by default across whole catalog
        all_next = cat.eligible_next({})
        all_codes = {
            r["course_code"]
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in all_next[bucket]
        }
        assert not any(is_preparatory_course(code) for code in all_codes)
        # Ensure corpus path constant matches fixture
        assert load_corpus(DEFAULT_CORPUS_PATH)["stats"]["total_courses"] == 2195

    def test_eligible_next_honors_departments_with_explicit_candidates(self):
        cat = load_corpus_catalog()
        res = cat.eligible_next(
            {},
            candidates=["CMPT 101", "ENGL 102", "MATH 030-1"],
            departments=["CMPT"],
        )
        codes = [
            r["course_code"]
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in res[bucket]
        ]
        assert codes == ["CMPT 101"]
