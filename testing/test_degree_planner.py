"""Tests for degree.planner facade and David-like transcript fixture."""

from __future__ import annotations

import pytest

from degree import (
    STATUS_CHECK_MANUALLY,
    STATUS_ELIGIBLE,
    STATUS_INELIGIBLE,
    DegreePlanner,
    evaluate_student_progress,
)

DAVID_LIKE_TRANSCRIPT: dict[str, str] = {
    # Completed (14 university courses = 42.0 credits)
    "CMPT 101": "A",
    "CMPT 103": "A-",
    "CMPT 200": "B+",
    "CMPT 201": "B+",
    "CMPT 272": "B",
    "CMPT 291": "A-",
    "MATH 114": "B",
    "MATH 120": "B+",
    "STAT 151": "A-",
    "ENGL 102": "B",
    "PHYS 124": "C+",
    "BIOL 107": "B-",
    "PSYC 104": "A-",
    "PHIL 100": "B+",
    # In progress, withdrawn, and 000-level preparatory
    "CMPT 229": "IP",
    "CHEM 101": "W",
    "MATH 030-1": "A",
}


class TestDavidLikeTranscript:
    def test_progress_and_remaining_requirements(self):
        planner = DegreePlanner(stream="general")
        report = planner.evaluate(DAVID_LIKE_TRANSCRIPT)

        assert report["program"]["stream"] == "general"
        assert report["degree_complete"] is False

        cr = report["credits"]
        assert cr["applicable"] == 42.0
        assert cr["remaining"] == 78.0
        assert cr["junior_earned"] == 30.0
        assert cr["major_earned"] == 18.0
        assert cr["major_senior_earned"] == 12.0
        assert cr["in_progress"] == 3.0

        taken = report["taken"]
        assert "CHEM 101" in taken["not_earned"]
        assert "CMPT 229" in taken["in_progress"]
        assert "MATH 030-1" in taken["preparatory"]

        satisfied_ids = {r["id"] for r in report["satisfied"]}
        assert satisfied_ids == {
            "major_core_cmpt_103",
            "major_core_cmpt_200",
            "major_core_cmpt_201",
            "supporting_math_114",
            "supporting_linear_algebra",
            "supporting_stat_151",
            "breadth_english_102",
            "breadth_math_core",
            "breadth_math_additional",
            "overall_gpa",
            "major_gpa",
        }

        remaining_ids = {r["id"] for r in report["remaining"]}
        assert remaining_ids == {
            "major_core_cmpt_395",
            "major_core_cmpt_496",
            "stream_general_200_choice",
            "major_total_cmpt",
            "major_senior_cmpt",
            "major_upper_cmpt",
            "major_400_cmpt",
            "breadth_english_additional",
            "breadth_bio_easc",
            "breadth_chem_phys",
            "breadth_social_science",
            "breadth_humanities",
            "science_credits",
            "total_degree_credits",
        }

        # Every remaining requirement includes candidate_courses list
        rem_by_id = {r["id"]: r for r in report["remaining"]}
        assert rem_by_id["major_core_cmpt_395"]["candidate_courses"] == ["CMPT 395"]
        assert "CHEM 101" in rem_by_id["breadth_chem_phys"]["candidate_courses"]
        assert "PHYS 124" not in rem_by_id["breadth_chem_phys"]["candidate_courses"]

    def test_eligible_next_major_and_manual_approval_separation(self):
        planner = DegreePlanner(stream="general")
        major_next = planner.eligible_next(DAVID_LIKE_TRANSCRIPT, scope="major")

        elig = {r["course_code"]: r for r in major_next["eligible"]}
        manual = {r["course_code"]: r for r in major_next["check_manually"]}
        inelig = {r["course_code"]: r for r in major_next["ineligible"]}

        expected_eligible = {
            "CMPT 204", "CMPT 220", "CMPT 230", "CMPT 250", "CMPT 280",
            "CMPT 305", "CMPT 306", "CMPT 310", "CMPT 311", "CMPT 312",
            "CMPT 340", "CMPT 355", "CMPT 360", "CMPT 361", "CMPT 370",
            "CMPT 381", "CMPT 391", "CMPT 395",
        }
        expected_manual = {"CMPT 399", "CMPT 496", "CMPT 497", "CMPT 499"}
        expected_ineligible = {
            "CMPT 304", "CMPT 315", "CMPT 330", "CMPT 351", "CMPT 380",
            "CMPT 430", "CMPT 450", "CMPT 455", "CMPT 464", "CMPT 470",
            "CMPT 480", "CMPT 491",
        }

        assert expected_eligible.issubset(elig.keys())
        assert expected_manual.issubset(manual.keys())
        assert expected_ineligible.issubset(inelig.keys())

        # MANUAL_APPROVAL courses never appear in eligible
        assert set(elig).isdisjoint(expected_manual)
        assert manual["CMPT 496"]["manual_only_blocker"] is False
        assert manual["CMPT 399"]["manual_only_blocker"] is True
        assert manual["CMPT 499"]["manual_only_blocker"] is True
        assert manual["CMPT 496"]["display_status"] == "check manually"

        # Completed and IP excluded
        for completed_or_ip in ("CMPT 101", "CMPT 103", "CMPT 200", "CMPT 201", "CMPT 272", "CMPT 291", "CMPT 229"):
            assert completed_or_ip not in elig
            assert completed_or_ip not in manual
            assert completed_or_ip not in inelig

        # Satisfies requirements annotations on CMPT 395
        assert set(elig["CMPT 395"]["satisfies_requirements"]) == {
            "major_core_cmpt_395",
            "major_total_cmpt",
            "major_senior_cmpt",
            "major_upper_cmpt",
            "science_credits",
            "total_degree_credits",
        }

        # STAT 161 is mutually exclusive with already-taken STAT 151
        deg_next = planner.eligible_next(DAVID_LIKE_TRANSCRIPT, scope="degree")
        deg_all = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in deg_next[bucket]
        }
        assert "STAT 161" not in deg_all
        assert "MATH 335" in deg_all  # CMPT 340 not taken yet

        # CMPT 104 excluded from major scope
        assert "CMPT 104" not in elig
        assert "CMPT 104" not in manual
        assert "CMPT 104" not in inelig

    def test_progression_after_completing_cmpt_395(self):
        planner = DegreePlanner(stream="general")
        progressed = dict(DAVID_LIKE_TRANSCRIPT)
        progressed["CMPT 395"] = "A-"

        r496 = planner.can_take("CMPT 496", progressed)
        assert r496["status"] == STATUS_CHECK_MANUALLY
        assert r496["display_status"] == "check manually"
        assert r496["eligible"] is False
        assert r496["manual_only_blocker"] is True

        assert planner.can_take("CMPT 464", progressed)["status"] == STATUS_ELIGIBLE
        assert planner.can_take("CMPT 491", progressed)["status"] == STATUS_ELIGIBLE

    def test_allow_in_progress_makes_464_conditional_but_496_stays_manual(self):
        planner = DegreePlanner(stream="general")
        with_ip = dict(DAVID_LIKE_TRANSCRIPT)
        with_ip["CMPT 395"] = "IP"

        assert planner.can_take("CMPT 464", with_ip, allow_in_progress=False)["status"] == STATUS_INELIGIBLE
        cond_464 = planner.can_take("CMPT 464", with_ip, allow_in_progress=True)
        assert cond_464["status"] == STATUS_ELIGIBLE
        assert cond_464["eligible"] is True
        assert cond_464["conditional"] is True
        assert cond_464["in_progress"] == ["CMPT 395"]

        cond_496 = planner.can_take("CMPT 496", with_ip, allow_in_progress=True)
        assert cond_496["status"] == STATUS_CHECK_MANUALLY
        assert cond_496["eligible"] is False
        assert cond_496["manual_only_blocker"] is True


class TestScopesCapAwarenessAndConvenience:
    def test_junior_cap_exhausted_filters_open_electives_but_keeps_specific_required_100(self):
        planner = DegreePlanner(stream="general")
        # 16 x 100-level courses (48.0 cr) excluding ENGL 102
        junior_16 = [
            "CMPT 101", "CMPT 103", "MATH 114", "MATH 120", "STAT 151",
            "BIOL 107", "BIOL 108", "EASC 101", "CHEM 101", "PHYS 124",
            "ENGL 103", "PSYC 104", "PSYC 105", "PHIL 100", "HIST 100",
            "SOCI 100",
        ]
        taken = {c: "B+" for c in junior_16}
        all_next = planner.eligible_next(taken, scope="all")
        by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in all_next[bucket]
        }
        # Open 100-level non-required elective (ANTH 101) cannot add total_degree_credits
        assert "total_degree_credits" not in by_code["ANTH 101"]["satisfies_requirements"]
        # Senior 200-level elective (ANTH 206) CAN add total_degree_credits
        assert "total_degree_credits" in by_code["ANTH 206"]["satisfies_requirements"]
        # Missing specifically required 100-level ENGL 102 still surfaces for breadth_english_102
        assert "breadth_english_102" in by_code["ENGL 102"]["satisfies_requirements"]

    def test_symmetric_mutual_exclusion_blocks_primary_candidates(self):
        planner = DegreePlanner(stream="general")
        taken = {"DESN 240": "B", "MATH 335": "B+"}
        report = planner.evaluate(taken)
        rem_by_id = {r["id"]: r for r in report["remaining"]}

        assert "CMPT 250" not in rem_by_id["stream_general_200_choice"]["candidate_courses"]
        assert "CMPT 250" not in rem_by_id["major_total_cmpt"]["candidate_courses"]
        assert "CMPT 340" not in rem_by_id["major_total_cmpt"]["candidate_courses"]

        major_next = planner.eligible_next(taken, scope="major")
        by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in major_next[bucket]
        }
        assert by_code["CMPT 250"]["satisfies_requirements"] == []
        assert by_code["CMPT 340"]["satisfies_requirements"] == []

    def test_schedule_catalog_without_labs_fails_closed(self):
        from degree.catalog import CorpusCatalog

        small_cat = CorpusCatalog.from_catalog(
            {
                "CMPT 200": {"Prerequisites": "N/A", "Credits": "3", "Schedule": "(3-0-0)"},
                "ENGL 102": {"Prerequisites": "N/A", "Credits": "3", "Schedule": "(3-0-0)"},
                "PHIL 100": {"Prerequisites": "N/A", "Credits": "3", "Schedule": "(3-0-0)"},
            }
        )
        report = DegreePlanner(catalog=small_cat).evaluate(
            {"CMPT 200": "A", "ENGL 102": "A", "PHIL 100": "A"}
        )
        reqs = {r["id"]: r for r in report["requirements"]}
        assert reqs["breadth_bio_easc"]["satisfied"] is False
        assert reqs["breadth_bio_easc"]["matched_courses"] == []
        assert reqs["breadth_chem_phys"]["satisfied"] is False
        assert reqs["breadth_chem_phys"]["matched_courses"] == []

    def test_planner_propagates_catalog_credits(self):
        from degree.catalog import CorpusCatalog

        cat = CorpusCatalog.from_catalog(
            {"CMPT 496": {"Prerequisites": "N/A", "Credits": "6", "Schedule": "(0-0-6)"}}
        )
        assert cat.get_credits("CMPT 496") == 6.0
        report = DegreePlanner(catalog=cat).evaluate({"CMPT 496": "A"})
        assert report["credits"]["applicable"] == 6.0

    def test_exact_cap_and_subset_cap_advancement(self):
        planner = DegreePlanner(stream="general")

        # S3a: 16 junior non-CMPT + CMPT 101 + 19 senior CMPT (raw major_earned=60,
        # but CMPT 101 is dropped by the junior cap so applicable=105 and CMPT 340
        # increases applicable to 108!)
        junior_non_cmpt_16 = [
            "MATH 114", "MATH 120", "STAT 151", "BIOL 107", "BIOL 108",
            "EASC 101", "CHEM 101", "PHYS 124", "ENGL 102", "ENGL 103",
            "PSYC 104", "PSYC 105", "PHIL 100", "PHIL 103", "HIST 100",
            "SOCI 100",
        ]
        senior_cmpt_19 = [
            "CMPT 200", "CMPT 201", "CMPT 204", "CMPT 220", "CMPT 229",
            "CMPT 230", "CMPT 250", "CMPT 272", "CMPT 280", "CMPT 291",
            "CMPT 304", "CMPT 305", "CMPT 306", "CMPT 310", "CMPT 311",
            "CMPT 312", "CMPT 315", "CMPT 330", "CMPT 395",
        ]
        taken_cap = {c: "A" for c in junior_non_cmpt_16 + ["CMPT 101"] + senior_cmpt_19}
        major_next = planner.eligible_next(taken_cap, scope="major")
        by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in major_next[bucket]
        }
        assert "total_degree_credits" in by_code["CMPT 340"]["satisfies_requirements"]

        # S3b: independent study subset cap exhausted (9.0 / 9.0) excludes CMPT 498 from
        # major_total_cmpt and major_senior_cmpt, while still keeping major_upper_cmpt / major_400_cmpt
        sub_taken = {"CMPT 398": "A", "CMPT 496": "A"}
        sub_credits = {"CMPT 398": 5.0, "CMPT 496": 4.0}
        sub_rep = planner.evaluate(sub_taken, course_credits=sub_credits, next_scope="major")
        rem_by_id = {r["id"]: r for r in sub_rep["remaining"]}
        assert "CMPT 498" not in rem_by_id["major_total_cmpt"]["candidate_courses"]
        assert "CMPT 498" not in rem_by_id["major_senior_cmpt"]["candidate_courses"]
        assert "CMPT 498" in rem_by_id["major_upper_cmpt"]["candidate_courses"]
        assert "CMPT 498" in rem_by_id["major_400_cmpt"]["candidate_courses"]

    def test_planner_excludes_zero_credit_already_counted_and_excluded_ip_candidates(self):
        from degree.catalog import CorpusCatalog
        from degree.model import DegreeSpec, RequirementRule

        # Repro A: mutually-exclusive IP pair must not leak excluded duplicate into candidate_courses
        planner = DegreePlanner(stream="general")
        rep_ip_pair = planner.evaluate(
            {"STAT 151": "IP", "STAT 161": "IP"},
            include_in_progress_credits=False,
        )
        for req in rep_ip_pair["remaining"]:
            assert "STAT 151" not in req["candidate_courses"]
            assert "STAT 161" not in req["candidate_courses"]

        # Repro B: 0-credit courses cannot advance positive-credit rules or candidate_courses
        zero_cat = CorpusCatalog.from_catalog(
            {"CMPT 299": {"Prerequisites": "N/A", "Credits": "0", "Schedule": "(1-0-0)"}}
        )
        zero_planner = DegreePlanner(catalog=zero_cat)
        zero_rep = zero_planner.evaluate({}, next_scope="major")
        for req in zero_rep["remaining"]:
            assert "CMPT 299" not in req["candidate_courses"]
        zero_next = zero_planner.eligible_next({}, scope="major")
        zero_by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in zero_next[bucket]
        }
        assert zero_by_code["CMPT 299"]["satisfies_requirements"] == []

        # Repro C: already-completed and already-counted IP courses must not double-count
        comp_next = planner.eligible_next({"CMPT 200": "A"}, scope="major", exclude_taken=False)
        comp_by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in comp_next[bucket]
        }
        assert comp_by_code["CMPT 200"]["satisfies_requirements"] == []

        ip_next = planner.eligible_next(
            {"CMPT 229": "IP"},
            scope="major",
            include_in_progress_credits=True,
            exclude_in_progress=False,
        )
        ip_by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in ip_next[bucket]
        }
        assert ip_by_code["CMPT 229"]["satisfies_requirements"] == []

        # Adjacent case: completed course with grade below a stricter min_grade rule
        # may still advance that specific rule via retake, never duplicate total/science credits.
        strict_spec = DegreeSpec(
            program_id="strict-grade",
            name="Strict Grade Spec",
            stream="custom",
            target_credits=6.0,
            min_science_credits=6.0,
            science_departments=frozenset({"CMPT"}),
            rules=(
                RequirementRule(
                    id="cmpt_200_c_minus",
                    group="major_core",
                    title="CMPT 200 (min C-)",
                    required_credits=3.0,
                    allowed_courses=frozenset({"CMPT 200"}),
                    min_grade="C-",
                ),
            ),
        )
        strict_planner = DegreePlanner(spec=strict_spec)
        retake_next = strict_planner.eligible_next(
            {"CMPT 200": "D"},
            scope="major",
            exclude_taken=False,
        )
        retake_by_code = {
            r["course_code"]: r
            for bucket in ("eligible", "check_manually", "ineligible")
            for r in retake_next[bucket]
        }
        assert retake_by_code["CMPT 200"]["satisfies_requirements"] == ["cmpt_200_c_minus"]

    def test_evaluate_calls_evaluate_degree_once(self, monkeypatch):
        import degree.planner as planner_mod

        calls = 0
        orig = planner_mod.evaluate_degree

        def _spy(*args, **kwargs):
            nonlocal calls
            calls += 1
            return orig(*args, **kwargs)

        monkeypatch.setattr(planner_mod, "evaluate_degree", _spy)
        DegreePlanner(stream="general").evaluate(DAVID_LIKE_TRANSCRIPT)
        assert calls == 1

    def test_scope_all_major_degree_and_invalid(self):
        planner = DegreePlanner(stream="general")
        all_next = planner.eligible_next({}, scope="all")
        assert all_next["counts"]["total_evaluated"] > 2000

        with pytest.raises(ValueError, match="Unknown scope"):
            planner.eligible_next({}, scope="bogus")

        # Convenience function matches planner output
        conv = evaluate_student_progress(DAVID_LIKE_TRANSCRIPT, stream="general")
        direct = planner.evaluate(DAVID_LIKE_TRANSCRIPT)
        assert conv["credits"] == direct["credits"]
        assert conv["program"] == direct["program"]
        assert [r["id"] for r in conv["remaining"]] == [r["id"] for r in direct["remaining"]]

    def test_readme_usage_example_runs_cleanly(self):
        snippet = """
from degree import DegreePlanner

transcript = {
    "CMPT 101": "A",
    "CMPT 103": "A-",
    "CMPT 200": "B+",
    "CMPT 201": "B+",
    "CMPT 272": "B",
    "CMPT 291": "A-",
    "MATH 114": "B",
    "MATH 120": "B+",
    "STAT 151": "A-",
    "ENGL 102": "B",
    "PHYS 124": "C+",
    "BIOL 107": "B-",
    "PSYC 104": "A-",
    "PHIL 100": "B+",
    "CMPT 229": "IP",
}

planner = DegreePlanner(stream="general")
report = planner.evaluate(transcript)
assert report["credits"]["applicable"] == 42.0
assert report["credits"]["remaining"] == 78.0
assert planner.can_take("CMPT 360", transcript)["display_status"] == "eligible"
assert planner.can_take("CMPT 496", transcript)["display_status"] == "check manually"
next_major = planner.eligible_next(transcript, scope="major")
assert any(r["course_code"] == "CMPT 395" for r in next_major["eligible"])
assert all(r["course_code"] != "CMPT 496" for r in next_major["eligible"])
assert any(r["course_code"] == "CMPT 496" for r in next_major["check_manually"])
"""
        namespace: dict = {}
        exec(snippet, namespace)
