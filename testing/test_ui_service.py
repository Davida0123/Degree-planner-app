"""Unit tests for ui.service (PlannerUIService, demo fixture, and validation)."""

from __future__ import annotations

import pytest

from degree import AVAILABLE_CS_STREAMS
from degree.catalog import VALID_TRANSCRIPT_GRADES
from testing.test_degree_planner import DAVID_LIKE_TRANSCRIPT
from ui.service import (
    DEMO_TRANSCRIPT,
    VALID_GRADES_ORDERED,
    PlannerUIService,
)


@pytest.fixture(scope="module")
def service() -> PlannerUIService:
    return PlannerUIService()


class TestConstantsAndMeta:
    def test_demo_transcript_matches_david_fixture(self):
        assert DEMO_TRANSCRIPT == DAVID_LIKE_TRANSCRIPT

    def test_valid_grades_ordered_matches_catalog(self):
        assert len(VALID_GRADES_ORDERED) == len(set(VALID_GRADES_ORDERED))
        assert set(VALID_GRADES_ORDERED) == set(VALID_TRANSCRIPT_GRADES)

    def test_get_meta_returns_expected_structure(self, service: PlannerUIService):
        meta = service.get_meta()

        stream_ids = [item["id"] for item in meta["streams"]]
        assert stream_ids == list(AVAILABLE_CS_STREAMS)
        assert all(item["label"] for item in meta["streams"])
        assert meta["scopes"] == ["major", "degree", "all"]
        assert meta["default_stream"] == "general"
        assert meta["default_scope"] == "major"
        assert list(meta["grades"]) == list(VALID_GRADES_ORDERED)
        assert meta["demo_transcript"] == DEMO_TRANSCRIPT
        assert meta["demo_transcript"] is not DEMO_TRANSCRIPT
        assert len(meta["catalog_courses"]) == 2195
        assert meta["catalog_courses"] == sorted(meta["catalog_courses"])
        assert meta["catalog_stats"]["total_courses"] == 2195


class TestEvaluate:
    def test_demo_transcript_general_major_counts_and_disjointness(
        self, service: PlannerUIService
    ):
        result = service.evaluate(
            {
                "transcript": DEMO_TRANSCRIPT,
                "stream": "general",
                "next_scope": "major",
            }
        )

        assert result["credits"]["applicable"] == 42.0
        assert result["credits"]["remaining"] == 78.0
        assert len(result["remaining"]) == 14
        assert len(result["satisfied"]) == 11

        next_courses = result["next_courses"]
        assert next_courses["counts"]["eligible"] == 20
        assert next_courses["counts"]["check_manually"] == 5
        assert next_courses["counts"]["ineligible"] == 12
        assert next_courses["counts"]["total_evaluated"] == 37

        elig_codes = {item["course_code"] for item in next_courses["eligible"]}
        manual_codes = {item["course_code"] for item in next_courses["check_manually"]}
        inelig_codes = {item["course_code"] for item in next_courses["ineligible"]}

        assert elig_codes.isdisjoint(manual_codes)
        assert elig_codes.isdisjoint(inelig_codes)
        assert manual_codes.isdisjoint(inelig_codes)

        expected_manual = {"CMPT 399", "CMPT 496", "CMPT 497", "CMPT 499", "MATH 125"}
        assert expected_manual == manual_codes
        assert elig_codes.isdisjoint(expected_manual)

        required_fields = {
            "course_code",
            "status",
            "display_status",
            "eligible",
            "check_manually",
            "manual_only_blocker",
            "missing",
            "manual_requirements",
            "in_progress",
            "conditional",
            "reason",
            "raw_prerequisites",
            "satisfies_requirements",
            "known_in_catalog",
        }
        for bucket in ("eligible", "check_manually", "ineligible"):
            for item in next_courses[bucket]:
                assert "ast" not in item
                assert required_fields.issubset(item.keys())

        req_titles = result["requirement_titles"]
        assert set(req_titles.keys()) == {r["id"] for r in result["requirements"]}
        for req in result["requirements"]:
            assert req_titles[req["id"]] == req["title"]

        assert result["options"] == {
            "stream": "general",
            "next_scope": "major",
            "allow_in_progress": False,
            "include_in_progress_credits": False,
        }

    def test_transcript_entries_partition_invariant(self, service: PlannerUIService):
        mixed = {
            "CMPT 101": "A",
            "CMPT 229": "IP",
            "CHEM 101": "W",
            "MATH 030-1": "A",
            "FAKE 999": "B",
            "BADCODE": "A",
            "ENGL 102": "ZZ",
            "STAT 151": "A",
            "STAT 161": "B",
        }
        result = service.evaluate({"transcript": mixed})

        norm = result["normalized_transcript"]
        entries = result["transcript_entries"]
        entry_codes = [e["course_code"] for e in entries]
        assert len(entry_codes) == len(set(entry_codes))
        assert set(entry_codes) == set(norm.keys())

        by_code = {e["course_code"]: e for e in entries}
        assert by_code["CMPT 101"]["category"] == "completed"
        assert by_code["CMPT 101"]["credits"] == 3.0
        assert by_code["CMPT 229"]["category"] == "in_progress"
        assert by_code["CMPT 229"]["credits"] == 3.0
        assert by_code["CHEM 101"]["category"] == "not_earned"
        assert by_code["CHEM 101"]["credits"] == 0.0
        assert by_code["MATH 030-1"]["category"] == "preparatory"
        assert by_code["MATH 030-1"]["credits"] == 0.0
        assert by_code["FAKE 999"]["category"] == "unknown"
        assert by_code["FAKE 999"]["credits"] == 0.0
        assert by_code["BADCODE"]["category"] == "invalid_course"
        assert by_code["BADCODE"]["credits"] == 0.0
        assert by_code["ENGL 102"]["category"] == "invalid_grade"
        assert by_code["ENGL 102"]["credits"] == 0.0
        assert by_code["STAT 151"]["category"] == "completed"
        assert by_code["STAT 151"]["credits"] == 3.0
        assert by_code["STAT 161"]["category"] == "excluded_duplicate"
        assert by_code["STAT 161"]["credits"] == 0.0

    @pytest.mark.parametrize(
        "stream", ["systems_security", "databases_viz", "gaming"]
    )
    def test_stream_switching(self, service: PlannerUIService, stream: str):
        result = service.evaluate({"transcript": DEMO_TRANSCRIPT, "stream": stream})
        assert result["program"]["stream"] == stream
        assert result["options"]["stream"] == stream
        assert result["credits"]["applicable"] == 42.0

    @pytest.mark.parametrize("scope", ["degree", "all"])
    def test_scope_switching(self, service: PlannerUIService, scope: str):
        result = service.evaluate(
            {"transcript": DEMO_TRANSCRIPT, "next_scope": scope}
        )
        assert result["options"]["next_scope"] == scope
        assert result["next_courses"]["counts"]["total_evaluated"] > 100

    def test_allow_in_progress_conditional_and_manual_remains_manual(
        self, service: PlannerUIService
    ):
        tx = dict(DEMO_TRANSCRIPT)
        tx["CMPT 395"] = "IP"

        strict = service.evaluate(
            {"transcript": tx, "next_scope": "major", "allow_in_progress": False}
        )
        strict_inelig = {c["course_code"] for c in strict["next_courses"]["ineligible"]}
        assert "CMPT 464" in strict_inelig

        lenient = service.evaluate(
            {"transcript": tx, "next_scope": "major", "allow_in_progress": True}
        )
        lenient_elig = {c["course_code"]: c for c in lenient["next_courses"]["eligible"]}
        lenient_manual = {
            c["course_code"]: c for c in lenient["next_courses"]["check_manually"]
        }
        assert "CMPT 464" in lenient_elig
        assert lenient_elig["CMPT 464"]["conditional"] is True
        assert lenient_elig["CMPT 464"]["in_progress"] == ["CMPT 395"]

        assert "CMPT 496" not in lenient_elig
        assert "CMPT 496" in lenient_manual
        assert lenient_manual["CMPT 496"]["manual_only_blocker"] is True

    def test_include_in_progress_credits(self, service: PlannerUIService):
        result = service.evaluate(
            {
                "transcript": DEMO_TRANSCRIPT,
                "include_in_progress_credits": True,
            }
        )
        assert result["credits"]["applicable"] == 45.0
        assert result["credits"]["remaining"] == 75.0
        assert result["options"]["include_in_progress_credits"] is True


    def test_evaluate_does_not_deepcopy_full_report_next_courses(
        self, service: PlannerUIService, monkeypatch: pytest.MonkeyPatch
    ):
        import copy
        import ui.service as service_mod

        orig_deepcopy = copy.deepcopy
        copied_full_reports = 0

        def _spy(obj, *args, **kwargs):
            nonlocal copied_full_reports
            if isinstance(obj, dict) and "next_courses" in obj:
                copied_full_reports += 1
            return orig_deepcopy(obj, *args, **kwargs)

        monkeypatch.setattr(service_mod.copy, "deepcopy", _spy)
        first = service.evaluate({"transcript": DEMO_TRANSCRIPT, "next_scope": "major"})
        assert copied_full_reports == 0

        # Mutating returned payload must not affect future calls
        first["credits"]["applicable"] = 999.0
        first["next_courses"]["eligible"][0]["course_code"] = "MUTATED"
        second = service.evaluate({"transcript": DEMO_TRANSCRIPT, "next_scope": "major"})
        assert second["credits"]["applicable"] == 42.0
        assert second["next_courses"]["eligible"][0]["course_code"] != "MUTATED"


class TestCanTake:
    def test_can_take_statuses(self, service: PlannerUIService):
        elig = service.can_take(
            {"course_code": "CMPT 360", "transcript": DEMO_TRANSCRIPT}
        )
        assert elig["status"] == "eligible"
        assert elig["eligible"] is True
        assert elig["check_manually"] is False
        assert "ast" not in elig

        manual = service.can_take(
            {"course_code": "CMPT 496", "transcript": DEMO_TRANSCRIPT}
        )
        assert manual["status"] == "check_manually"
        assert manual["eligible"] is False
        assert manual["check_manually"] is True
        assert manual["display_status"] == "check manually"

        inelig = service.can_take(
            {"course_code": "CMPT 491", "transcript": DEMO_TRANSCRIPT}
        )
        assert inelig["status"] == "ineligible"
        assert inelig["eligible"] is False
        assert inelig["check_manually"] is False

        unknown = service.can_take(
            {"course_code": "FAKE 999", "transcript": DEMO_TRANSCRIPT}
        )
        assert unknown["status"] == "unknown"
        assert unknown["check_manually"] is True
        assert unknown["eligible"] is False
        assert unknown["display_status"] == "check manually (unknown course)"


class TestValidationErrors:
    @pytest.mark.parametrize(
        "payload",
        [
            {"transcript": DEMO_TRANSCRIPT, "stream": "nonexistent"},
            {"transcript": DEMO_TRANSCRIPT, "next_scope": "bogus"},
            {"transcript": ["CMPT 101"]},
            {"transcript": {123: "A"}},
            {"transcript": {"CMPT 101": 90}},
            {"transcript": {"   ": "A"}},
            {"transcript": {"CMPT 101": "A", "cmpt  101": "B"}},
            {"transcript": DEMO_TRANSCRIPT, "allow_in_progress": 1},
            {"transcript": DEMO_TRANSCRIPT, "allow_in_progress": "true"},
            {"transcript": DEMO_TRANSCRIPT, "include_in_progress_credits": 1},
            {"transcript": DEMO_TRANSCRIPT, "include_in_progress_credits": "true"},
            "not-a-dict",
        ],
    )
    def test_evaluate_validation_errors(self, service: PlannerUIService, payload):
        with pytest.raises(ValueError):
            service.evaluate(payload)

    @pytest.mark.parametrize(
        "payload",
        [
            {"course_code": "", "transcript": {}},
            {"course_code": "   ", "transcript": {}},
            {"course_code": 101, "transcript": {}},
            {"transcript": {}},
            {"course_code": "CMPT 360", "transcript": {}, "stream": "bad"},
            {"course_code": "CMPT 360", "transcript": {}, "allow_in_progress": "yes"},
            {"course_code": "CMPT 360", "transcript": {"CMPT 101": "A", "cmpt 101": "B"}},
        ],
    )
    def test_can_take_validation_errors(self, service: PlannerUIService, payload):
        with pytest.raises(ValueError):
            service.can_take(payload)
