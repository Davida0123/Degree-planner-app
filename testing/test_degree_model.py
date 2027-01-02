"""Tests for degree.model and degree.programs (MacEwan 120-credit BSc CS)."""

from __future__ import annotations

import pytest

from degree.catalog import load_corpus_catalog
from degree.model import evaluate_degree
from degree.programs import (
    AVAILABLE_CS_STREAMS,
    VERIFIED_LAB_BIOL_EASC,
    VERIFIED_LAB_CHEM_PHYS,
    get_bsc_cs_degree,
)


def _graduation_transcript() -> dict[str, str]:
    """40-course (120-credit) MacEwan BSc CS General Stream graduating transcript."""
    return {
        # CMPT: 16 courses (48 cr; 15 senior, 6 at 300/400, 2 at 400)
        "CMPT 103": "A-",
        "CMPT 200": "B+",
        "CMPT 201": "B+",
        "CMPT 204": "B",
        "CMPT 220": "A-",
        "CMPT 229": "B+",
        "CMPT 250": "A",
        "CMPT 272": "B",
        "CMPT 280": "A-",
        "CMPT 291": "A",
        "CMPT 305": "B+",
        "CMPT 360": "B",
        "CMPT 361": "B+",
        "CMPT 395": "A-",
        "CMPT 491": "A-",
        "CMPT 496": "A",
        # Supporting + Science: 10 courses (30 cr; 7 junior)
        "MATH 114": "B",
        "MATH 120": "B+",
        "MATH 200": "B",
        "MATH 214": "B-",
        "STAT 151": "A-",
        "STAT 265": "B",
        "BIOL 107": "B-",
        "EASC 101": "B",
        "CHEM 101": "C+",
        "PHYS 124": "B-",
        # Breadth non-science: 6 courses (18 cr; 6 junior)
        "ENGL 102": "B+",
        "ENGL 103": "B",
        "PSYC 104": "A-",
        "PSYC 105": "B+",
        "PHIL 100": "B+",
        "HIST 100": "B",
        # Senior electives: 8 courses (24 cr)
        "PHIL 200": "B",
        "PHIL 201": "B+",
        "HIST 204": "B",
        "HIST 205": "A-",
        "SOCI 201": "B+",
        "ECON 212": "B",
        "ANTH 206": "B+",
        "POLS 200": "B",
    }


def _by_id(report: dict) -> dict[str, dict]:
    return {r["id"]: r for r in report["requirements"]}


class TestTranscriptClassification:
    def test_earned_not_earned_invalid_preparatory_unknown_and_ip(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        taken = {
            "CMPT 103": "C-",
            "CMPT 200": "CR",
            "CMPT 201": "TR",
            "CMPT 204": "F",
            "CMPT 220": "W",
            "CMPT 229": "NC",
            "CMPT 230": "NCR",
            "CMPT 250": "AU",
            "CMPT 272": "AW",
            "CMPT 280": "IN",
            "CMPT 291": "IP",
            "MATH 114": "D-",
            "MATH 120": "PASS",
            "STAT 151": "",
            "MATH 030-1": "A",
            "BIOL 030": "B",
            "ENGL 030-1": "A",
            "FAKE 101": "A",
        }
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        t = report["taken"]
        assert set(t["completed"]) == {"CMPT 103", "CMPT 200", "CMPT 201"}
        assert set(t["not_earned"]) == {
            "CMPT 204",
            "CMPT 220",
            "CMPT 229",
            "CMPT 230",
            "CMPT 250",
            "CMPT 272",
            "CMPT 280",
        }
        assert set(t["in_progress"]) == {"CMPT 291"}
        assert set(t["invalid_grades"]) == {"MATH 114", "MATH 120", "STAT 151"}
        assert set(t["preparatory"]) == {"MATH 030-1", "BIOL 030", "ENGL 030-1"}
        assert set(t["unknown_courses"]) == {"FAKE 101"}
        assert report["credits"]["applicable"] == 9.0
        assert report["credits"]["in_progress"] == 3.0

        # Conditional in-progress credits
        cond = evaluate_degree(
            spec,
            taken,
            known_courses=cat.known_courses,
            include_in_progress=True,
        )
        assert cond["credits"]["applicable"] == 12.0

        # Opt-in allow_unknown_courses permits FAKE 101
        allowed = evaluate_degree(
            spec,
            taken,
            known_courses=cat.known_courses,
            allow_unknown_courses=True,
        )
        assert "FAKE 101" not in allowed["taken"]["unknown_courses"]
        assert allowed["credits"]["applicable"] == 12.0

    def test_malformed_course_codes_fail_closed_even_without_known_courses(self):
        spec = get_bsc_cs_degree("general")
        malformed = {"": "A", "NOT A COURSE": "A", "12345": "A"}
        for kwargs in ({}, {"known_courses": {"CMPT 101"}, "allow_unknown_courses": True}):
            report = evaluate_degree(spec, malformed, **kwargs)
            assert report["taken"]["completed"] == []
            assert report["taken"]["invalid_courses"] == ["", "12345", "NOT A COURSE"]
            assert report["credits"]["applicable"] == 0.0
            assert report["gpa"]["overall"] is None
            assert any("Malformed course codes" in w for w in report["warnings"])


class TestMutualExclusions:
    def test_mutual_exclusion_pairs_count_only_primary_course(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        taken = {
            "CMPT 340": "B",
            "MATH 335": "A",
            "STAT 151": "B+",
            "STAT 161": "A",
            "CMPT 250": "B",
            "DESN 240": "A",
            "DESN 242": "A",
            "CHEM 101": "B",
            "CHME 103": "A",
            "CHEM 102": "B",
            "CHME 105": "A",
        }
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        completed = set(report["taken"]["completed"])
        excluded = set(report["taken"]["excluded_duplicates"])
        assert completed == {"CMPT 340", "STAT 151", "CMPT 250", "CHEM 101", "CHEM 102"}
        assert excluded == {"MATH 335", "STAT 161", "DESN 240", "DESN 242", "CHME 103", "CHME 105"}
        assert report["credits"]["applicable"] == 15.0

    def test_desn_240_and_242_both_count_without_cmpt_250(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        taken = {"DESN 240": "B", "DESN 242": "B+"}
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        assert set(report["taken"]["completed"]) == {"DESN 240", "DESN 242"}
        assert report["taken"]["excluded_duplicates"] == []
        assert report["credits"]["applicable"] == 6.0

    def test_mutual_exclusions_preserve_completed_over_ip_and_clean_ip_reporting(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")

        # IP primary must NOT drop completed secondary or its GPA
        for inc_ip in (True, False):
            rep = evaluate_degree(
                spec,
                {"CMPT 340": "IP", "MATH 335": "A"},
                known_courses=cat.known_courses,
                include_in_progress=inc_ip,
            )
            assert rep["taken"]["completed"] == ["MATH 335"]
            assert rep["taken"]["excluded_duplicates"] == ["CMPT 340"]
            assert rep["taken"]["in_progress"] == []
            assert rep["credits"]["in_progress"] == 0.0
            assert rep["gpa"]["overall"] == pytest.approx(4.0)

        # Completed primary excludes IP secondary from IP credits and requirement IP lists
        rep_sec_ip = evaluate_degree(
            spec,
            {"STAT 151": "A", "STAT 161": "IP"},
            known_courses=cat.known_courses,
            include_in_progress=True,
        )
        assert rep_sec_ip["taken"]["completed"] == ["STAT 151"]
        assert rep_sec_ip["taken"]["excluded_duplicates"] == ["STAT 161"]
        assert rep_sec_ip["taken"]["in_progress"] == []
        assert rep_sec_ip["credits"]["in_progress"] == 0.0
        reqs = _by_id(rep_sec_ip)
        assert reqs["science_credits"]["in_progress_courses"] == []
        assert reqs["total_degree_credits"]["in_progress_courses"] == []

        # Both IP keeps primary, excludes secondary
        rep_both_ip = evaluate_degree(
            spec,
            {"CMPT 340": "IP", "MATH 335": "IP"},
            known_courses=cat.known_courses,
            include_in_progress=True,
        )
        assert rep_both_ip["taken"]["in_progress"] == ["CMPT 340"]
        assert rep_both_ip["taken"]["excluded_duplicates"] == ["MATH 335"]
        assert rep_both_ip["credits"]["in_progress"] == 3.0

        # IP CMPT 250 must not knock out completed DESN 240 + DESN 242
        rep_desn = evaluate_degree(
            spec,
            {"CMPT 250": "IP", "DESN 240": "A", "DESN 242": "A"},
            known_courses=cat.known_courses,
            include_in_progress=True,
        )
        assert set(rep_desn["taken"]["completed"]) == {"DESN 240", "DESN 242"}
        assert rep_desn["taken"]["excluded_duplicates"] == ["CMPT 250"]
        assert rep_desn["credits"]["applicable"] == 6.0

    def test_mutual_exclusion_star_preserves_non_conflicting_ip_course(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        taken_star = {"CMPT 250": "IP", "DESN 240": "IP", "DESN 242": "A"}

        rep_inc = evaluate_degree(
            spec,
            taken_star,
            known_courses=cat.known_courses,
            include_in_progress=True,
        )
        assert rep_inc["taken"]["completed"] == ["DESN 242"]
        assert rep_inc["taken"]["in_progress"] == ["DESN 240"]
        assert rep_inc["taken"]["excluded_duplicates"] == ["CMPT 250"]
        assert rep_inc["credits"]["applicable"] == 6.0
        assert rep_inc["credits"]["in_progress"] == 3.0
        mx_warnings = [w for w in rep_inc["warnings"] if w.startswith("Mutual exclusion:")]
        assert len(mx_warnings) == 1
        assert "CMPT 250" in mx_warnings[0]
        assert "DESN 242" in mx_warnings[0]

        rep_exc = evaluate_degree(
            spec,
            taken_star,
            known_courses=cat.known_courses,
            include_in_progress=False,
        )
        assert rep_exc["taken"]["completed"] == ["DESN 242"]
        assert rep_exc["taken"]["in_progress"] == ["DESN 240"]
        assert rep_exc["taken"]["excluded_duplicates"] == ["CMPT 250"]
        assert rep_exc["credits"]["applicable"] == 3.0
        assert rep_exc["credits"]["in_progress"] == 3.0

        # Completed CMPT 250 eliminates both DESN 240 (completed) and DESN 242 (IP)
        rep_primary = evaluate_degree(
            spec,
            {"CMPT 250": "A", "DESN 240": "A", "DESN 242": "IP"},
            known_courses=cat.known_courses,
            include_in_progress=True,
        )
        assert rep_primary["taken"]["completed"] == ["CMPT 250"]
        assert rep_primary["taken"]["in_progress"] == []
        assert rep_primary["taken"]["excluded_duplicates"] == ["DESN 240", "DESN 242"]
        assert rep_primary["credits"]["applicable"] == 3.0
        assert rep_primary["credits"]["in_progress"] == 0.0


class TestCreditCaps:
    def test_junior_100_level_cap_48(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        # 18 distinct 100-level courses (54 cr) + 22 senior courses (66 cr) = 120 raw, 114 applicable
        junior_18 = [
            "CMPT 103", "MATH 114", "MATH 120", "STAT 151",
            "BIOL 107", "EASC 101", "CHEM 101", "PHYS 124",
            "ENGL 102", "ENGL 103", "PSYC 104", "PSYC 105",
            "PHIL 100", "HIST 100", "SOCI 100", "ANTH 101",
            "ECON 101", "POLS 101",
        ]
        senior_22 = [
            "CMPT 200", "CMPT 201", "CMPT 204", "CMPT 220", "CMPT 229",
            "CMPT 250", "CMPT 272", "CMPT 280", "CMPT 291", "CMPT 305",
            "CMPT 360", "CMPT 361", "CMPT 395", "CMPT 491", "CMPT 496",
            "MATH 200", "MATH 214", "STAT 265", "PHIL 200", "HIST 204",
            "SOCI 201", "ECON 212",
        ]
        taken = {c: "B+" for c in junior_18 + senior_22}
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        assert report["credits"]["raw_earned"] == 120.0
        assert report["credits"]["applicable"] == 114.0
        assert report["credits"]["capped_excess"] == 6.0
        assert report["credits"]["remaining"] == 6.0
        assert report["degree_complete"] is False

    def test_major_cmpt_cap_60(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        cmpt_22 = [
            "CMPT 103", "CMPT 200", "CMPT 201", "CMPT 204", "CMPT 220",
            "CMPT 229", "CMPT 230", "CMPT 250", "CMPT 272", "CMPT 280",
            "CMPT 291", "CMPT 304", "CMPT 305", "CMPT 306", "CMPT 310",
            "CMPT 311", "CMPT 312", "CMPT 315", "CMPT 330", "CMPT 395",
            "CMPT 491", "CMPT 496",
        ]
        non_cmpt_18 = [
            "MATH 114", "MATH 120", "STAT 151", "BIOL 107", "EASC 101",
            "CHEM 101", "PHYS 124", "ENGL 102", "ENGL 103", "PSYC 104",
            "PSYC 105", "PHIL 100", "HIST 100", "PHIL 200", "HIST 204",
            "SOCI 201", "ECON 212", "ANTH 206",
        ]
        taken = {c: "B+" for c in cmpt_22 + non_cmpt_18}
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        assert report["credits"]["raw_earned"] == 120.0
        assert report["credits"]["applicable"] == 114.0
        assert report["credits"]["capped_excess"] == 6.0
        assert report["credits"]["remaining"] == 6.0
        assert report["degree_complete"] is False

    def test_overlapping_junior_and_major_caps_do_not_double_penalize(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        # 18 junior (including CMPT 101 + CMPT 103 = 6 cr in JM intersection) + 20 senior CMPT = 22 CMPT total
        # Uncapped: 18 junior (54 cr, +6 over 48), 22 CMPT (66 cr, +6 over 60), 0 TR.
        # Dropping CMPT 101 + CMPT 103 (6 cr from JM) satisfies BOTH caps simultaneously!
        # So optimal applicable = 18*3 + 20*3 - 6 = 108.0 (NOT 102.0!).
        junior_18 = [
            "CMPT 101", "CMPT 103", "MATH 114", "MATH 120", "STAT 151",
            "BIOL 107", "EASC 101", "CHEM 101", "PHYS 124", "ENGL 102",
            "ENGL 103", "PSYC 104", "PSYC 105", "PHIL 100", "HIST 100",
            "SOCI 100", "ANTH 101", "ECON 101",
        ]
        senior_cmpt_20 = [
            "CMPT 200", "CMPT 201", "CMPT 204", "CMPT 220", "CMPT 229",
            "CMPT 230", "CMPT 250", "CMPT 272", "CMPT 280", "CMPT 291",
            "CMPT 304", "CMPT 305", "CMPT 306", "CMPT 310", "CMPT 311",
            "CMPT 312", "CMPT 315", "CMPT 330", "CMPT 395", "CMPT 496",
        ]
        taken = {c: "B+" for c in junior_18 + senior_cmpt_20}
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        assert report["credits"]["raw_earned"] == 114.0
        assert report["credits"]["applicable"] == 108.0
        assert report["credits"]["capped_excess"] == 6.0

    def test_discrete_3_cap_solver_no_fractional_overcount(self):
        from degree.model import _compute_capped_credits

        # Three 3-credit courses in JM, JT, MT with caps (3, 3, 3):
        # fractional LP allows 1.5 + 1.5 + 1.5 = 4.5, discrete max MUST be 3.0!
        courses = [
            (3.0, True, True, False),
            (3.0, True, False, True),
            (3.0, False, True, True),
        ]
        assert (
            _compute_capped_credits(
                courses,
                max_junior=3.0,
                max_major=3.0,
                max_transfer=3.0,
            )
            == 3.0
        )

        # Caps (48, 60, 60) are never exceeded on discrete 3-credit courses
        all_jmt = [(3.0, True, True, True)] * 25
        assert (
            _compute_capped_credits(
                all_jmt,
                max_junior=48.0,
                max_major=60.0,
                max_transfer=60.0,
            )
            == 48.0
        )

    def test_non_uniform_weights_solved_exactly(self):
        from degree.model import _compute_capped_credits

        # 19 x 3.0 cr in T (r_t = 3.0) + [6.0, 3.0] in MT under (48, 60, 60) -> MUST be 60.0 (not 57.0)
        mt_courses = (
            [(3.0, False, False, True)] * 19
            + [(6.0, False, True, True), (3.0, False, True, True)]
        )
        assert (
            _compute_capped_credits(
                mt_courses,
                max_junior=48.0,
                max_major=60.0,
                max_transfer=60.0,
            )
            == 60.0
        )

        # [4.0, 3.0, 3.0] in JM under (6, 6, 6) -> MUST be 6.0 (not 4.0)
        jm_courses = [
            (4.0, True, True, False),
            (3.0, True, True, False),
            (3.0, True, True, False),
        ]
        assert (
            _compute_capped_credits(
                jm_courses,
                max_junior=6.0,
                max_major=6.0,
                max_transfer=6.0,
            )
            == 6.0
        )

    def test_joint_science_and_total_cap_feasibility(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        # Reviewer's 52-course corpus repro:
        # 12 senior CMPT (A, 36 cr) + 2 junior CMPT (TR, 6 cr) + 10 junior Science (TR, 30 cr)
        # + 14 junior non-Science (A, 42 cr) + 14 senior non-Science (TR, 42 cr).
        taken = {
            **{
                c: "A"
                for c in (
                    "CMPT 200", "CMPT 201", "CMPT 204", "CMPT 220", "CMPT 229", "CMPT 230",
                    "CMPT 250", "CMPT 272", "CMPT 280", "CMPT 291", "CMPT 304", "CMPT 305",
                )
            },
            **{"CMPT 101": "TR", "CMPT 103": "TR"},
            **{
                c: "TR"
                for c in (
                    "MATH 114", "MATH 120", "MATH 125", "MATH 115", "STAT 151",
                    "BIOL 107", "BIOL 108", "EASC 101", "CHEM 101", "PHYS 124",
                )
            },
            **{
                c: "A"
                for c in (
                    "ENGL 102", "ENGL 103", "PSYC 104", "PSYC 105", "PHIL 100", "PHIL 103",
                    "HIST 100", "HIST 101", "SOCI 100", "ANTH 101", "ECON 101", "ECON 102",
                    "POLS 101", "CLAS 101",
                )
            },
            **{
                c: "TR"
                for c in (
                    "PHIL 200", "PHIL 201", "PHIL 202", "HIST 204", "HIST 205", "HIST 206",
                    "SOCI 201", "SOCI 215", "ECON 212", "ECON 213", "ANTH 206", "ANTH 207",
                    "POLS 200", "CLAS 200",
                )
            },
        }
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        assert report["taken"]["unknown_courses"] == []
        assert report["credits"]["science_earned"] == 72.0
        assert report["credits"]["unconstrained_applicable"] == 126.0
        assert report["credits"]["joint_applicable"] == 108.0
        assert report["credits"]["applicable"] == 108.0
        assert report["credits"]["remaining"] == 12.0
        assert report["degree_complete"] is False
        assert any("Joint cap constraint" in w for w in report["warnings"])

    def test_transfer_credit_cap_60(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        taken = _graduation_transcript()
        codes = sorted(taken.keys())
        # Mark 21 courses (63 cr) as TR, leaving 19 MacEwan courses (57 cr)
        for code in codes[:21]:
            taken[code] = "TR"
        report = evaluate_degree(spec, taken, known_courses=cat.known_courses)
        assert report["credits"]["raw_earned"] == 120.0
        assert report["credits"]["transfer_earned"] == 63.0
        assert report["credits"]["applicable"] == 117.0
        assert report["credits"]["capped_excess"] == 3.0
        assert report["credits"]["remaining"] == 3.0
        assert report["degree_complete"] is False

    def test_independent_study_cap_9_toward_major_minimums(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        taken = {
            "CMPT 398": "A",
            "CMPT 496": "A",
            "CMPT 498": "A",
        }
        # Give each 4.0 cr -> 12.0 raw independent study credits, capped at 9.0 toward major minimums
        credits = {"CMPT 398": 4.0, "CMPT 496": 4.0, "CMPT 498": 4.0}
        report = evaluate_degree(
            spec,
            taken,
            known_courses=cat.known_courses,
            course_credits=credits,
        )
        reqs = _by_id(report)
        assert reqs["major_total_cmpt"]["earned_credits"] == 9.0
        assert reqs["major_senior_cmpt"]["earned_credits"] == 9.0


class TestBreadthAndDisjointness:
    def test_english_breadth_disjoint_and_exclusions(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")

        only_102 = _by_id(evaluate_degree(spec, {"ENGL 102": "B"}, known_courses=cat.known_courses))
        assert only_102["breadth_english_102"]["satisfied"] is True
        assert only_102["breadth_english_additional"]["earned_credits"] == 0.0
        assert only_102["breadth_english_additional"]["satisfied"] is False

        with_excluded = _by_id(
            evaluate_degree(
                spec,
                {"ENGL 102": "B", "ENGL 108": "A", "ENGL 111": "A", "ENGL 211": "A"},
                known_courses=cat.known_courses,
                allow_unknown_courses=True,
            )
        )
        assert with_excluded["breadth_english_additional"]["earned_credits"] == 0.0

        complete = _by_id(
            evaluate_degree(
                spec,
                {"ENGL 102": "B", "ENGL 103": "B+"},
                known_courses=cat.known_courses,
            )
        )
        assert complete["breadth_english_102"]["satisfied"] is True
        assert complete["breadth_english_additional"]["satisfied"] is True

    def test_science_lab_breadth_rejects_non_lab_and_accepts_verified_labs(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")

        non_labs = _by_id(
            evaluate_degree(
                spec,
                {
                    "BIOL 101": "A",
                    "BIOL 102": "A",
                    "BIOL 103": "A",
                    "EASC 206": "A",
                    "PHYS 200": "A",
                    "CHEM 364": "A",
                },
                known_courses=cat.known_courses,
            )
        )
        assert non_labs["breadth_bio_easc"]["earned_credits"] == 0.0
        assert non_labs["breadth_chem_phys"]["earned_credits"] == 0.0

        assert "BIOL 107" in VERIFIED_LAB_BIOL_EASC
        assert "EASC 101" in VERIFIED_LAB_BIOL_EASC
        assert "CHEM 101" in VERIFIED_LAB_CHEM_PHYS
        assert "PHYS 124" in VERIFIED_LAB_CHEM_PHYS

        labs = _by_id(
            evaluate_degree(
                spec,
                {
                    "BIOL 107": "B",
                    "EASC 101": "B",
                    "CHEM 101": "B",
                    "PHYS 124": "B",
                },
                known_courses=cat.known_courses,
            )
        )
        assert labs["breadth_bio_easc"]["earned_credits"] == 6.0
        assert labs["breadth_bio_easc"]["satisfied"] is True
        assert labs["breadth_chem_phys"]["earned_credits"] == 6.0
        assert labs["breadth_chem_phys"]["satisfied"] is True

    def test_empty_allowed_courses_and_lab_courses_fail_closed(self):
        from degree.model import RequirementRule, rule_matches_course

        cat = load_corpus_catalog()
        empty_rule = RequirementRule(
            id="empty",
            group="test",
            title="Empty allowlist",
            required_credits=3.0,
            allowed_courses=frozenset(),
        )
        assert rule_matches_course(empty_rule, "CMPT 200") is False

        spec_empty = get_bsc_cs_degree("general", lab_courses=frozenset())
        reqs = _by_id(
            evaluate_degree(
                spec_empty,
                {"CMPT 200": "A", "ENGL 102": "A", "PHIL 100": "A"},
                known_courses=cat.known_courses,
            )
        )
        assert reqs["breadth_bio_easc"]["earned_credits"] == 0.0
        assert reqs["breadth_bio_easc"]["satisfied"] is False
        assert reqs["breadth_chem_phys"]["earned_credits"] == 0.0
        assert reqs["breadth_chem_phys"]["satisfied"] is False

        # Unnormalized and 000-level prep codes in lab_courses are normalized / filtered out
        spec_dirty = get_bsc_cs_degree("general", lab_courses=frozenset({"biol  107", "BIOL 030"}))
        reqs_dirty = _by_id(
            evaluate_degree(spec_dirty, {"BIOL 107": "B"}, known_courses=cat.known_courses)
        )
        assert reqs_dirty["breadth_bio_easc"]["earned_credits"] == 3.0
        assert reqs_dirty["breadth_bio_easc"]["matched_courses"] == ["BIOL 107"]
        assert "BIOL 030" not in reqs_dirty["breadth_bio_easc"]["missing_courses"]

    def test_math_breadth_disjoint_and_exclusions(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")

        only_114 = _by_id(evaluate_degree(spec, {"MATH 114": "B"}, known_courses=cat.known_courses))
        assert only_114["breadth_math_core"]["satisfied"] is True
        assert only_114["breadth_math_additional"]["earned_credits"] == 0.0

        with_excl = _by_id(
            evaluate_degree(
                spec,
                {"MATH 114": "B", "CMPT 104": "A", "MATH 160": "A"},
                known_courses=cat.known_courses,
            )
        )
        assert with_excl["breadth_math_additional"]["earned_credits"] == 0.0

        valid = _by_id(
            evaluate_degree(
                spec,
                {"MATH 114": "B", "CMPT 103": "B"},
                known_courses=cat.known_courses,
            )
        )
        assert valid["breadth_math_core"]["satisfied"] is True
        assert valid["breadth_math_additional"]["satisfied"] is True

        no_core = _by_id(
            evaluate_degree(
                spec,
                {"CMPT 103": "B", "STAT 151": "B"},
                known_courses=cat.known_courses,
            )
        )
        assert no_core["breadth_math_core"]["satisfied"] is False
        assert no_core["breadth_math_additional"]["earned_credits"] == 6.0
        assert no_core["breadth_math_additional"]["remaining_credits"] == 0.0
        assert no_core["breadth_math_additional"]["allocated_courses"] == ["CMPT 103"]
        assert no_core["breadth_math_additional"]["satisfied"] is True

    def test_social_science_and_humanities_breadth(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        reqs = _by_id(
            evaluate_degree(
                spec,
                {"PSYC 104": "B", "ECON 101": "B", "PHIL 100": "B", "HIST 100": "B"},
                known_courses=cat.known_courses,
            )
        )
        assert reqs["breadth_social_science"]["satisfied"] is True
        assert reqs["breadth_humanities"]["satisfied"] is True

        wrong = _by_id(
            evaluate_degree(
                spec,
                {"CMPT 103": "A", "MATH 114": "A"},
                known_courses=cat.known_courses,
            )
        )
        assert wrong["breadth_social_science"]["earned_credits"] == 0.0
        assert wrong["breadth_humanities"]["earned_credits"] == 0.0


class TestScienceGpaGraduationAndStreams:
    def test_gpa_checks_and_psyc_conservative_exclusion(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")

        # All D (1.0 GPA) across 120 cr fails both GPA requirements
        all_d = {k: "D" for k in _graduation_transcript()}
        rep_d = evaluate_degree(spec, all_d, known_courses=cat.known_courses)
        assert rep_d["gpa"]["overall"] == pytest.approx(1.0)
        assert rep_d["gpa"]["major"] == pytest.approx(1.0)
        assert rep_d["gpa"]["overall_satisfied"] is False
        assert rep_d["gpa"]["major_satisfied"] is False
        assert rep_d["degree_complete"] is False

        # Low major GPA (C- = 1.7) with high overall GPA fails major_gpa only
        low_major = _graduation_transcript()
        for k in list(low_major):
            if k.startswith("CMPT "):
                low_major[k] = "C-"
            else:
                low_major[k] = "A"
        rep_lm = evaluate_degree(spec, low_major, known_courses=cat.known_courses)
        assert rep_lm["gpa"]["overall_satisfied"] is True
        assert rep_lm["gpa"]["major"] == pytest.approx(1.7)
        assert rep_lm["gpa"]["major_satisfied"] is False
        assert rep_lm["degree_complete"] is False

        # CR/TR only -> GPA is None -> fails closed
        cr_only = {k: "CR" for k in _graduation_transcript()}
        rep_cr = evaluate_degree(spec, cr_only, known_courses=cat.known_courses)
        assert rep_cr["gpa"]["overall"] is None
        assert rep_cr["gpa"]["major"] is None
        assert rep_cr["gpa"]["overall_satisfied"] is False
        assert rep_cr["gpa"]["major_satisfied"] is False
        assert rep_cr["degree_complete"] is False

        # PSYC conservatively excluded from automatic Science credits
        psyc_only = evaluate_degree(spec, {"PSYC 104": "A"}, known_courses=cat.known_courses)
        assert psyc_only["credits"]["science_earned"] == 0.0
        assert _by_id(psyc_only)["breadth_social_science"]["earned_credits"] == 3.0

        # CMPT 104 and MATH 160 excluded from automatic Science credits, still count toward degree total
        excl_sci = evaluate_degree(
            spec,
            {"CMPT 104": "A", "MATH 160": "A"},
            known_courses=cat.known_courses,
        )
        assert excl_sci["credits"]["science_earned"] == 0.0
        assert excl_sci["credits"]["applicable"] == 6.0

    def test_full_120_credit_graduation_fixture_completes(self):
        cat = load_corpus_catalog()
        spec = get_bsc_cs_degree("general")
        report = evaluate_degree(spec, _graduation_transcript(), known_courses=cat.known_courses)
        assert report["credits"]["applicable"] == 120.0
        assert report["credits"]["remaining"] == 0.0
        assert report["credits"]["capped_excess"] == 0.0
        assert report["credits"]["science_earned"] == 78.0
        assert report["remaining"] == []
        assert report["degree_complete"] is True

    def test_all_four_streams_load_with_distinct_requirements(self):
        assert set(AVAILABLE_CS_STREAMS) == {
            "general",
            "systems_security",
            "databases_viz",
            "gaming",
        }
        stream_rule_ids = {
            stream: {r.id for r in get_bsc_cs_degree(stream).rules if r.group == "major_stream"}
            for stream in AVAILABLE_CS_STREAMS
        }
        assert len({frozenset(ids) for ids in stream_rule_ids.values()}) == 4

        with pytest.raises(ValueError, match="Unknown CS stream"):
            get_bsc_cs_degree("quantum_magic")

    def test_degreespec_normalization_validation_row_schema_and_disjoint_missing(self):
        from degree.model import DegreeSpec, RequirementRule

        with pytest.raises(ValueError, match="max_junior_credits"):
            DegreeSpec(
                program_id="bad",
                name="Bad",
                stream="custom",
                max_junior_credits=-1.0,
            )

        spec = DegreeSpec(
            program_id="custom",
            name="Custom Normalized",
            stream="custom",
            major_departments=frozenset({"cmpt"}),
            major_excluded_courses=frozenset({"cmpt  104"}),
            science_departments=frozenset({"cmpt", "math"}),
            science_excluded_courses=frozenset({"cmpt  104"}),
            mutual_exclusion_pairs=(("cmpt  340", "math  335"),),
            rules=(
                RequirementRule(
                    id="r1",
                    group="g",
                    title="Pick MATH 114 or 120",
                    required_credits=3.0,
                    allowed_courses=frozenset({"MATH 114", "MATH 120"}),
                ),
                RequirementRule(
                    id="r2",
                    group="g",
                    title="Pick another from MATH 114 or 120",
                    required_credits=3.0,
                    allowed_courses=frozenset({"MATH 114", "MATH 120"}),
                    disjoint_from_rule_id="r1",
                ),
            ),
        )
        rep = evaluate_degree(
            spec,
            {"CMPT 104": "A", "CMPT 340": "A", "MATH 335": "A", "MATH 114": "A"},
        )
        assert rep["credits"]["major_earned"] == 3.0
        assert rep["credits"]["science_earned"] == 6.0
        assert rep["taken"]["excluded_duplicates"] == ["MATH 335"]
        reqs = _by_id(rep)
        assert reqs["r1"]["satisfied"] is True
        assert reqs["r2"]["satisfied"] is False
        assert reqs["r2"]["missing_courses"] == ["MATH 120"]
        for row in rep["requirements"]:
            assert "capped_subset_earned" in row
            assert "capped_subset_remaining" in row
