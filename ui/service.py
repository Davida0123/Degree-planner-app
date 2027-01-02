"""Pure service layer backing the minimal local degree planner UI."""

from __future__ import annotations

import copy
from typing import Any

from degree import AVAILABLE_CS_STREAMS, CorpusCatalog, DegreePlanner, load_corpus_catalog
from degree.catalog import normalize_course_code, normalize_transcript
from degree.planner import VALID_SCOPES

DEMO_TRANSCRIPT: dict[str, str] = {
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

STREAM_LABELS: dict[str, str] = {
    "general": "General Computer Science",
    "systems_security": "Systems & Information Security",
    "databases_viz": "Databases & Interactive Visualization",
    "gaming": "Gaming",
}

VALID_GRADES_ORDERED: tuple[str, ...] = (
    "A+",
    "A",
    "A-",
    "B+",
    "B",
    "B-",
    "C+",
    "C",
    "C-",
    "D+",
    "D",
    "F",
    "CR",
    "TR",
    "IP",
    "W",
    "NC",
    "NCR",
    "AU",
    "AW",
    "IN",
)

DEFAULT_STREAM = "general"
DEFAULT_SCOPE = "major"
UI_SCOPES: tuple[str, ...] = ("major", "degree", "all")


def _validate_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean, got {type(value).__name__}.")
    return value


def _validate_transcript_payload(raw_transcript: Any) -> dict[str, str]:
    if raw_transcript is None:
        return {}
    if not isinstance(raw_transcript, dict):
        raise ValueError("transcript must be an object mapping course codes to grades.")
    for raw_code, raw_grade in raw_transcript.items():
        if not isinstance(raw_code, str):
            raise ValueError("All transcript course codes must be strings.")
        if not isinstance(raw_grade, str):
            raise ValueError(f"Grade for {raw_code!r} must be a string.")
        if not normalize_course_code(raw_code):
            raise ValueError("Transcript course code must not be empty.")
    return normalize_transcript(raw_transcript)


def _serialize_course_result(item: dict[str, Any], *, include_ast: bool = False) -> dict[str, Any]:
    out = copy.deepcopy(item)
    if not include_ast:
        out.pop("ast", None)
    return out


def _build_transcript_entries(
    normalized_transcript: dict[str, str],
    report: dict[str, Any],
    planner: DegreePlanner,
) -> list[dict[str, Any]]:
    taken = report["taken"]
    sets_by_category: tuple[tuple[str, set[str]], ...] = (
        ("invalid_course", set(taken["invalid_courses"])),
        ("preparatory", set(taken["preparatory"])),
        ("unknown", set(taken["unknown_courses"])),
        ("invalid_grade", set(taken["invalid_grades"])),
        ("not_earned", set(taken["not_earned"])),
        ("excluded_duplicate", set(taken["excluded_duplicates"])),
        ("in_progress", set(taken["in_progress"])),
        ("completed", set(taken["completed"])),
    )
    entries: list[dict[str, Any]] = []
    for code in sorted(normalized_transcript):
        grade = normalized_transcript[code]
        category = "unknown"
        for cat_name, cat_set in sets_by_category:
            if code in cat_set:
                category = cat_name
                break
        credits = (
            planner.catalog.get_credits(code)
            if category in {"completed", "in_progress"}
            else 0.0
        )
        entries.append(
            {
                "course_code": code,
                "grade": grade,
                "category": category,
                "credits": credits,
            }
        )
    return entries


class PlannerUIService:
    """Cached facade exposing DegreePlanner operations for the local web UI."""

    def __init__(self, *, catalog: CorpusCatalog | None = None) -> None:
        self.catalog = catalog if catalog is not None else load_corpus_catalog()
        self._planners: dict[str, DegreePlanner] = {
            stream: DegreePlanner(stream=stream, catalog=self.catalog)
            for stream in AVAILABLE_CS_STREAMS
        }
        self._catalog_courses: list[str] = sorted(self.catalog.known_courses)

    def _get_planner(self, stream: Any) -> tuple[str, DegreePlanner]:
        if stream is None:
            stream_key = DEFAULT_STREAM
        elif isinstance(stream, str):
            stream_key = stream.strip().lower()
        else:
            raise ValueError(f"stream must be a string, got {type(stream).__name__}.")
        planner = self._planners.get(stream_key)
        if planner is None:
            raise ValueError(
                f"Unknown stream: {stream!r}. Expected one of {AVAILABLE_CS_STREAMS}."
            )
        return stream_key, planner

    def _validate_scope(self, next_scope: Any) -> str:
        if next_scope is None:
            return DEFAULT_SCOPE
        if not isinstance(next_scope, str):
            raise ValueError(
                f"next_scope must be a string, got {type(next_scope).__name__}."
            )
        scope_key = next_scope.strip().lower()
        if scope_key not in VALID_SCOPES:
            raise ValueError(
                f"Unknown next_scope: {next_scope!r}. Expected one of {VALID_SCOPES}."
            )
        return scope_key

    def get_meta(self) -> dict[str, Any]:
        """Return UI configuration, streams, grades, demo transcript, and catalog index."""
        na_count = 0
        for code in self._catalog_courses:
            raw = self.catalog.get_raw_prereq(code)
            if raw is None or not raw.strip() or raw.strip().lower() == "n/a":
                na_count += 1
        total_courses = len(self._catalog_courses)
        return {
            "streams": [
                {"id": stream, "label": STREAM_LABELS[stream]}
                for stream in AVAILABLE_CS_STREAMS
            ],
            "scopes": list(UI_SCOPES),
            "default_stream": DEFAULT_STREAM,
            "default_scope": DEFAULT_SCOPE,
            "grades": list(VALID_GRADES_ORDERED),
            "demo_transcript": dict(DEMO_TRANSCRIPT),
            "catalog_courses": list(self._catalog_courses),
            "catalog_stats": {
                "total_courses": total_courses,
                "na_courses": na_count,
                "non_na_courses": total_courses - na_count,
            },
        }

    def evaluate(self, payload: Any) -> dict[str, Any]:
        """Evaluate degree progress and next-course buckets for a UI request payload."""
        if not isinstance(payload, dict):
            raise ValueError("Request payload must be a JSON object.")

        stream_key, planner = self._get_planner(payload.get("stream"))
        next_scope = self._validate_scope(payload.get("next_scope"))
        allow_ip = (
            _validate_bool(payload["allow_in_progress"], "allow_in_progress")
            if "allow_in_progress" in payload
            else False
        )
        include_ip_credits = (
            _validate_bool(
                payload["include_in_progress_credits"],
                "include_in_progress_credits",
            )
            if "include_in_progress_credits" in payload
            else False
        )
        transcript = _validate_transcript_payload(payload.get("transcript"))

        report = planner.evaluate(
            transcript,
            allow_in_progress=allow_ip,
            include_in_progress_credits=include_ip_credits,
            next_scope=next_scope,
        )

        next_raw = report["next_courses"]
        serialized_next = {
            "eligible": [_serialize_course_result(item) for item in next_raw["eligible"]],
            "check_manually": [
                _serialize_course_result(item) for item in next_raw["check_manually"]
            ],
            "ineligible": [
                _serialize_course_result(item) for item in next_raw["ineligible"]
            ],
            "excluded_completed": list(next_raw["excluded_completed"]),
            "excluded_in_progress": list(next_raw["excluded_in_progress"]),
            "counts": dict(next_raw["counts"]),
        }

        out = {
            k: copy.deepcopy(v)
            for k, v in report.items()
            if k != "next_courses"
        }
        out["next_courses"] = serialized_next
        out["normalized_transcript"] = dict(transcript)
        out["transcript_entries"] = _build_transcript_entries(
            transcript, report, planner
        )
        out["requirement_titles"] = {
            req["id"]: req["title"] for req in report["requirements"]
        }
        out["options"] = {
            "stream": stream_key,
            "next_scope": next_scope,
            "allow_in_progress": allow_ip,
            "include_in_progress_credits": include_ip_credits,
        }
        return out

    def can_take(self, payload: Any) -> dict[str, Any]:
        """Check eligibility for a single course code against a transcript payload."""
        if not isinstance(payload, dict):
            raise ValueError("Request payload must be a JSON object.")

        raw_code = payload.get("course_code")
        if not isinstance(raw_code, str) or not normalize_course_code(raw_code):
            raise ValueError("course_code must be a non-empty string.")
        course_code = normalize_course_code(raw_code)

        _, planner = self._get_planner(payload.get("stream"))
        allow_ip = (
            _validate_bool(payload["allow_in_progress"], "allow_in_progress")
            if "allow_in_progress" in payload
            else False
        )
        transcript = _validate_transcript_payload(payload.get("transcript"))

        result = planner.can_take(
            course_code,
            transcript,
            allow_in_progress=allow_ip,
        )
        return _serialize_course_result(result)
