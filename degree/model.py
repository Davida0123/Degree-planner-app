"""Data-driven degree requirements model and fail-closed evaluator."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field

from degree.catalog import (
    EARNED_GRADES,
    KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS,
    VALID_TRANSCRIPT_GRADES,
    is_preparatory_course,
    normalize_course_code,
    normalize_transcript,
    parse_course_code,
)
from ingest.prereq_parser import (
    FAILING_NON_LETTER_GRADES,
    IN_PROGRESS_GRADES,
    grade_satisfies,
)

GRADE_GPA_POINTS: dict[str, float] = {
    "A+": 4.0,
    "A": 4.0,
    "A-": 3.7,
    "B+": 3.3,
    "B": 3.0,
    "B-": 2.7,
    "C+": 2.3,
    "C": 2.0,
    "C-": 1.7,
    "D+": 1.3,
    "D": 1.0,
    "F": 0.0,
}


@dataclass(frozen=True)
class RequirementRule:
    """Immutable specification of a single degree requirement block."""

    id: str
    group: str
    title: str
    required_credits: float
    departments: frozenset[str] = field(default_factory=frozenset)
    allowed_courses: frozenset[str] = field(default_factory=frozenset)
    excluded_courses: frozenset[str] = field(default_factory=frozenset)
    min_level: int = 100
    max_level: int = 999
    min_grade: str = "D"
    capped_course_subset: frozenset[str] = field(default_factory=frozenset)
    capped_subset_max_credits: float | None = None
    disjoint_from_rule_id: str | None = None
    is_specific: bool = True


@dataclass(frozen=True)
class DegreeSpec:
    """Immutable specification of a complete degree program."""

    program_id: str
    name: str
    stream: str
    target_credits: float = 120.0
    max_junior_credits: float = 48.0
    major_departments: frozenset[str] = field(default_factory=lambda: frozenset({"CMPT"}))
    major_excluded_courses: frozenset[str] = field(default_factory=lambda: frozenset({"CMPT 104"}))
    max_major_credits: float = 60.0
    min_science_credits: float = 72.0
    science_departments: frozenset[str] = field(default_factory=frozenset)
    science_excluded_courses: frozenset[str] = field(default_factory=frozenset)
    max_transfer_credits: float = 60.0
    min_overall_gpa: float = 2.0
    min_major_gpa: float = 2.0
    mutual_exclusion_pairs: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    rules: tuple[RequirementRule, ...] = field(default_factory=tuple)


def rule_matches_course(rule: RequirementRule, course_code: str) -> bool:
    """Return True if `course_code` satisfies the structural filter of `rule`."""
    code = normalize_course_code(course_code)
    parsed = parse_course_code(code)
    if not parsed or parsed[2]:
        return False
    dept, level_num, _ = parsed

    if code in rule.excluded_courses:
        return False
    if rule.allowed_courses and code not in rule.allowed_courses:
        return False
    if rule.departments and dept not in rule.departments:
        return False
    if not (rule.min_level <= level_num <= rule.max_level):
        return False
    return True


def _prefix_sums_desc(values: list[float]) -> list[float]:
    sums = [0.0]
    running = 0.0
    for val in sorted(values, reverse=True):
        running += val
        sums.append(running)
    return sums


def _greedy_take_single_cap(values: list[float], cap: float) -> float:
    used = 0.0
    for val in sorted(values, reverse=True):
        if used + val <= cap + 1e-9:
            used += val
    return used


def _compute_capped_credits(
    courses: list[tuple[float, bool, bool, bool]],
    *,
    max_junior: float,
    max_major: float,
    max_transfer: float,
) -> float:
    """Compute exact discrete maximum applicable credits under junior, major, and transfer caps."""
    buckets: dict[tuple[bool, bool, bool], list[float]] = {
        (False, False, False): [],
        (True, False, False): [],
        (False, True, False): [],
        (False, False, True): [],
        (True, True, False): [],
        (True, False, True): [],
        (False, True, True): [],
        (True, True, True): [],
    }
    for credits, is_j, is_m, is_t in courses:
        buckets[(is_j, is_m, is_t)].append(credits)

    base = sum(buckets[(False, False, False)])

    use_j = _greedy_take_single_cap(buckets[(True, False, False)], max_junior)
    use_m = _greedy_take_single_cap(buckets[(False, True, False)], max_major)
    use_t = _greedy_take_single_cap(buckets[(False, False, True)], max_transfer)
    base += use_j + use_m + use_t

    r_j = max(0.0, max_junior - use_j)
    r_m = max(0.0, max_major - use_m)
    r_t = max(0.0, max_transfer - use_t)

    p_jm = _prefix_sums_desc(buckets[(True, True, False)])
    p_jt = _prefix_sums_desc(buckets[(True, False, True)])
    p_mt = _prefix_sums_desc(buckets[(False, True, True)])
    p_jmt = _prefix_sums_desc(buckets[(True, True, True)])

    best_multi = 0.0
    for s_jm in p_jm:
        if s_jm > r_j + 1e-9 or s_jm > r_m + 1e-9:
            break
        for s_jt in p_jt:
            if s_jm + s_jt > r_j + 1e-9 or s_jt > r_t + 1e-9:
                break
            for s_mt in p_mt:
                if s_jm + s_mt > r_m + 1e-9 or s_jt + s_mt > r_t + 1e-9:
                    break
                rem_jmt = min(r_j - s_jm - s_jt, r_m - s_jm - s_mt, r_t - s_jt - s_mt)
                if rem_jmt < -1e-9:
                    continue
                rem_jmt = max(0.0, rem_jmt)
                idx = bisect_right(p_jmt, rem_jmt + 1e-9) - 1
                score = s_jm + s_jt + s_mt + p_jmt[idx]
                if score > best_multi:
                    best_multi = score

    return round(base + best_multi, 6)


def _credit_for_course(
    code: str,
    course_credits: dict[str, float] | None,
    default_credits: float,
) -> float:
    if is_preparatory_course(code):
        return 0.0
    if course_credits and code in course_credits:
        return float(course_credits[code])
    if code in KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS:
        return KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS[code]
    return float(default_credits)


def _is_major_course(spec: DegreeSpec, code: str) -> bool:
    parsed = parse_course_code(code)
    if not parsed or parsed[2]:
        return False
    return parsed[0] in spec.major_departments and code not in spec.major_excluded_courses


def _is_science_course(spec: DegreeSpec, code: str) -> bool:
    parsed = parse_course_code(code)
    if not parsed or parsed[2]:
        return False
    return parsed[0] in spec.science_departments and code not in spec.science_excluded_courses


def _is_junior_course(code: str) -> bool:
    parsed = parse_course_code(code)
    return bool(parsed and not parsed[2] and 100 <= parsed[1] < 200)


def _compute_gpa(
    courses: dict[str, str],
    credits_map: dict[str, float],
) -> tuple[float | None, float]:
    points = 0.0
    graded_credits = 0.0
    for code, grade in courses.items():
        if grade not in GRADE_GPA_POINTS:
            continue
        cr = credits_map.get(code, 0.0)
        if cr <= 0:
            continue
        points += GRADE_GPA_POINTS[grade] * cr
        graded_credits += cr
    if graded_credits <= 0:
        return None, 0.0
    return round(points / graded_credits, 4), round(graded_credits, 6)


def _evaluate_rule(
    rule: RequirementRule,
    active_courses: dict[str, str],
    credits_map: dict[str, float],
    *,
    allow_ip: bool,
    excluded_by_disjoint: set[str],
) -> tuple[dict, list[str]]:
    matched: list[str] = []
    in_progress_matched: list[str] = []

    for code in sorted(active_courses):
        if code in excluded_by_disjoint:
            continue
        if not rule_matches_course(rule, code):
            continue
        grade = active_courses[code]
        ok, used_ip, _ = grade_satisfies(
            grade, rule.min_grade, allow_in_progress=allow_ip
        )
        if ok:
            matched.append(code)
            if used_ip:
                in_progress_matched.append(code)

    raw_matched_credits = sum(credits_map.get(code, 0.0) for code in matched)
    capped_subset_excess = 0.0
    if rule.capped_course_subset and rule.capped_subset_max_credits is not None:
        subset_cr = sum(
            credits_map.get(code, 0.0)
            for code in matched
            if code in rule.capped_course_subset
        )
        normal_cr = raw_matched_credits - subset_cr
        allowed_subset = min(subset_cr, float(rule.capped_subset_max_credits))
        capped_subset_excess = round(subset_cr - allowed_subset, 6)
        earned_credits = round(normal_cr + allowed_subset, 6)
    else:
        earned_credits = round(raw_matched_credits, 6)

    # Allocate minimal prefix of matched courses (completed first) for disjoint follow-on rules.
    ordered_for_alloc = sorted(
        matched, key=lambda c: (c in in_progress_matched, c)
    )
    allocated: list[str] = []
    alloc_sum = 0.0
    for code in ordered_for_alloc:
        if alloc_sum >= rule.required_credits:
            break
        allocated.append(code)
        alloc_sum += credits_map.get(code, 0.0)

    remaining_credits = round(max(0.0, rule.required_credits - earned_credits), 6)
    satisfied = earned_credits + 1e-9 >= rule.required_credits

    missing_courses: list[str] = []
    if not satisfied and rule.allowed_courses:
        missing_courses = sorted(c for c in rule.allowed_courses if c not in matched)

    row = {
        "id": rule.id,
        "group": rule.group,
        "title": rule.title,
        "required_credits": float(rule.required_credits),
        "earned_credits": earned_credits,
        "remaining_credits": remaining_credits,
        "satisfied": satisfied,
        "matched_courses": matched,
        "allocated_courses": allocated,
        "in_progress_courses": in_progress_matched,
        "missing_courses": missing_courses,
        "capped_subset_excess": capped_subset_excess,
        "is_specific": rule.is_specific,
    }
    return row, allocated


def evaluate_degree(
    spec: DegreeSpec,
    taken: dict[str, str] | None,
    *,
    known_courses: set[str] | frozenset[str] | None = None,
    course_credits: dict[str, float] | None = None,
    default_credits: float = 3.0,
    include_in_progress: bool = False,
    allow_unknown_courses: bool = False,
) -> dict:
    """Evaluate student transcript progress against a DegreeSpec (fail-closed)."""
    taken_norm = normalize_transcript(taken)
    credits_override = (
        {normalize_course_code(k): float(v) for k, v in course_credits.items()}
        if course_credits
        else {}
    )
    known_norm = (
        {normalize_course_code(c) for c in known_courses}
        if known_courses is not None
        else None
    )

    completed_raw: dict[str, str] = {}
    in_progress_map: dict[str, str] = {}
    not_earned: list[str] = []
    preparatory: list[str] = []
    invalid_grades: list[str] = []
    unknown_courses: list[str] = []
    gpa_attempts: dict[str, str] = {}
    warnings: list[str] = []

    for code, grade in sorted(taken_norm.items()):
        if is_preparatory_course(code):
            preparatory.append(code)
            continue
        if known_norm is not None and not allow_unknown_courses and code not in known_norm:
            unknown_courses.append(code)
            continue
        if grade not in VALID_TRANSCRIPT_GRADES:
            invalid_grades.append(code)
            continue
        if grade in GRADE_GPA_POINTS:
            gpa_attempts[code] = grade
        if grade in IN_PROGRESS_GRADES:
            in_progress_map[code] = grade
            continue
        if grade in FAILING_NON_LETTER_GRADES or grade == "F":
            not_earned.append(code)
            continue
        if grade in EARNED_GRADES:
            completed_raw[code] = grade

    # Active pool for credit/requirement counting
    active_raw: dict[str, str] = dict(completed_raw)
    if include_in_progress:
        active_raw.update(in_progress_map)

    # Enforce mutual exclusion pairs (primary course retained when both present)
    excluded_duplicates: list[str] = []
    active_courses = dict(active_raw)
    for raw_primary, raw_secondary in spec.mutual_exclusion_pairs:
        primary = normalize_course_code(raw_primary)
        secondary = normalize_course_code(raw_secondary)
        if primary in active_courses and secondary in active_courses:
            active_courses.pop(secondary)
            excluded_duplicates.append(secondary)
            warnings.append(
                f"Mutual exclusion: {secondary} excluded because credit was already counted for {primary}."
            )
    excluded_duplicates.sort()
    for dup in excluded_duplicates:
        gpa_attempts.pop(dup, None)

    completed = sorted(c for c in active_courses if c in completed_raw)
    in_progress = sorted(in_progress_map.keys())

    all_active_codes = set(active_courses) | set(gpa_attempts) | set(in_progress_map)
    credits_map = {
        code: _credit_for_course(code, credits_override, default_credits)
        for code in all_active_codes
    }

    cap_tuples: list[tuple[float, bool, bool, bool]] = []
    sci_cap_tuples: list[tuple[float, bool, bool, bool]] = []
    raw_earned = 0.0
    junior_earned = 0.0
    major_earned = 0.0
    major_senior_earned = 0.0
    transfer_earned = 0.0
    science_raw = 0.0

    for code, grade in active_courses.items():
        cr = credits_map.get(code, 0.0)
        is_j = _is_junior_course(code)
        is_m = _is_major_course(spec, code)
        is_t = grade == "TR"
        is_s = _is_science_course(spec, code)
        raw_earned += cr
        if is_j:
            junior_earned += cr
        if is_m:
            major_earned += cr
            if not is_j:
                major_senior_earned += cr
        if is_t:
            transfer_earned += cr
        if is_s:
            science_raw += cr
            sci_cap_tuples.append((cr, is_j, is_m, is_t))
        cap_tuples.append((cr, is_j, is_m, is_t))

    applicable_credits = _compute_capped_credits(
        cap_tuples,
        max_junior=spec.max_junior_credits,
        max_major=spec.max_major_credits,
        max_transfer=spec.max_transfer_credits,
    )
    science_earned = _compute_capped_credits(
        sci_cap_tuples,
        max_junior=spec.max_junior_credits,
        max_major=spec.max_major_credits,
        max_transfer=spec.max_transfer_credits,
    )
    capped_excess = round(max(0.0, raw_earned - applicable_credits), 6)
    remaining_total = round(max(0.0, spec.target_credits - applicable_credits), 6)
    in_progress_credits = round(
        sum(credits_map.get(c, 0.0) for c in in_progress_map), 6
    )

    if preparatory:
        warnings.append(
            f"Preparatory (000-level) courses earn 0 degree credits: {', '.join(preparatory)}."
        )
    if unknown_courses:
        warnings.append(
            f"Unknown courses ignored under strict catalog mode: {', '.join(unknown_courses)}."
        )
    if invalid_grades:
        warnings.append(
            f"Unrecognized grades failed closed (0 credits): {', '.join(invalid_grades)}."
        )
    if capped_excess > 0:
        warnings.append(
            f"{capped_excess:g} credit(s) exceed degree caps (100-level {spec.max_junior_credits:g}, "
            f"major {spec.max_major_credits:g}, transfer {spec.max_transfer_credits:g})."
        )

    # Evaluate GPA
    overall_gpa, overall_graded_cr = _compute_gpa(gpa_attempts, credits_map)
    major_gpa_attempts = {
        c: g for c, g in gpa_attempts.items() if _is_major_course(spec, c)
    }
    major_gpa, major_graded_cr = _compute_gpa(major_gpa_attempts, credits_map)
    overall_gpa_ok = overall_gpa is not None and overall_gpa >= spec.min_overall_gpa
    major_gpa_ok = major_gpa is not None and major_gpa >= spec.min_major_gpa

    # Evaluate declarative rules in order (supporting disjoint_from_rule_id)
    requirements: list[dict] = []
    allocated_by_id: dict[str, set[str]] = {}
    for rule in spec.rules:
        excluded_disjoint: set[str] = set()
        if rule.disjoint_from_rule_id is not None:
            if rule.disjoint_from_rule_id not in allocated_by_id:
                raise ValueError(
                    f"Rule {rule.id!r} references unknown or later disjoint rule "
                    f"{rule.disjoint_from_rule_id!r}."
                )
            excluded_disjoint = allocated_by_id[rule.disjoint_from_rule_id]
        row, allocated = _evaluate_rule(
            rule,
            active_courses,
            credits_map,
            allow_ip=include_in_progress,
            excluded_by_disjoint=excluded_disjoint,
        )
        allocated_by_id[rule.id] = set(allocated)
        requirements.append(row)

    # Append 4 degree-level regulation rules
    requirements.extend(
        [
            {
                "id": "science_credits",
                "group": "degree_totals",
                "title": f"Minimum {spec.min_science_credits:g} credits in Science disciplines",
                "required_credits": float(spec.min_science_credits),
                "earned_credits": science_earned,
                "remaining_credits": round(max(0.0, spec.min_science_credits - science_earned), 6),
                "satisfied": science_earned + 1e-9 >= spec.min_science_credits,
                "matched_courses": sorted(
                    c for c in active_courses if _is_science_course(spec, c)
                ),
                "allocated_courses": [],
                "in_progress_courses": sorted(
                    c for c in in_progress_map if include_in_progress and _is_science_course(spec, c)
                ),
                "missing_courses": [],
                "capped_subset_excess": round(max(0.0, science_raw - science_earned), 6),
                "is_specific": True,
            },
            {
                "id": "total_degree_credits",
                "group": "degree_totals",
                "title": f"Total applicable degree credits ({spec.target_credits:g})",
                "required_credits": float(spec.target_credits),
                "earned_credits": applicable_credits,
                "remaining_credits": remaining_total,
                "satisfied": applicable_credits + 1e-9 >= spec.target_credits,
                "matched_courses": sorted(active_courses.keys()),
                "allocated_courses": [],
                "in_progress_courses": sorted(
                    in_progress_map.keys() if include_in_progress else []
                ),
                "missing_courses": [],
                "capped_subset_excess": capped_excess,
                "is_specific": False,
            },
            {
                "id": "overall_gpa",
                "group": "degree_totals",
                "title": f"Minimum overall graduation GPA ({spec.min_overall_gpa:.1f})",
                "required_credits": 0.0,
                "earned_credits": 0.0,
                "remaining_credits": 0.0,
                "satisfied": overall_gpa_ok,
                "matched_courses": [],
                "allocated_courses": [],
                "in_progress_courses": [],
                "missing_courses": [],
                "capped_subset_excess": 0.0,
                "gpa": overall_gpa,
                "required_gpa": spec.min_overall_gpa,
                "graded_credits": overall_graded_cr,
                "is_specific": False,
            },
            {
                "id": "major_gpa",
                "group": "degree_totals",
                "title": f"Minimum major GPA ({spec.min_major_gpa:.1f})",
                "required_credits": 0.0,
                "earned_credits": 0.0,
                "remaining_credits": 0.0,
                "satisfied": major_gpa_ok,
                "matched_courses": [],
                "allocated_courses": [],
                "in_progress_courses": [],
                "missing_courses": [],
                "capped_subset_excess": 0.0,
                "gpa": major_gpa,
                "required_gpa": spec.min_major_gpa,
                "graded_credits": major_graded_cr,
                "is_specific": False,
            },
        ]
    )

    satisfied_list = [r for r in requirements if r["satisfied"]]
    remaining_list = [r for r in requirements if not r["satisfied"]]

    return {
        "program": {
            "program_id": spec.program_id,
            "name": spec.name,
            "stream": spec.stream,
            "target_credits": spec.target_credits,
        },
        "degree_complete": len(remaining_list) == 0,
        "credits": {
            "raw_earned": round(raw_earned, 6),
            "applicable": applicable_credits,
            "remaining": remaining_total,
            "capped_excess": capped_excess,
            "junior_earned": round(junior_earned, 6),
            "junior_cap": spec.max_junior_credits,
            "junior_remaining_cap": round(max(0.0, spec.max_junior_credits - junior_earned), 6),
            "major_earned": round(major_earned, 6),
            "major_cap": spec.max_major_credits,
            "major_remaining_cap": round(max(0.0, spec.max_major_credits - major_earned), 6),
            "major_senior_earned": round(major_senior_earned, 6),
            "transfer_earned": round(transfer_earned, 6),
            "transfer_cap": spec.max_transfer_credits,
            "transfer_remaining_cap": round(max(0.0, spec.max_transfer_credits - transfer_earned), 6),
            "science_earned": science_earned,
            "science_required": spec.min_science_credits,
            "in_progress": in_progress_credits,
        },
        "gpa": {
            "overall": overall_gpa,
            "overall_graded_credits": overall_graded_cr,
            "overall_required": spec.min_overall_gpa,
            "overall_satisfied": overall_gpa_ok,
            "major": major_gpa,
            "major_graded_credits": major_graded_cr,
            "major_required": spec.min_major_gpa,
            "major_satisfied": major_gpa_ok,
        },
        "taken": {
            "completed": completed,
            "in_progress": in_progress,
            "not_earned": sorted(not_earned),
            "preparatory": sorted(preparatory),
            "invalid_grades": sorted(invalid_grades),
            "unknown_courses": sorted(unknown_courses),
            "excluded_duplicates": excluded_duplicates,
        },
        "requirements": requirements,
        "satisfied": satisfied_list,
        "remaining": remaining_list,
        "warnings": warnings,
    }
