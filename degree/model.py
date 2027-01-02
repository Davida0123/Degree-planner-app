"""Data-driven degree requirements model and fail-closed evaluator."""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import math

from degree.catalog import (
    EARNED_GRADES,
    KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS,
    VALID_TRANSCRIPT_GRADES,
    _validate_credit_value,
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
    allowed_courses: frozenset[str] | None = None
    excluded_courses: frozenset[str] = field(default_factory=frozenset)
    min_level: int = 100
    max_level: int = 999
    min_grade: str = "D"
    capped_course_subset: frozenset[str] = field(default_factory=frozenset)
    capped_subset_max_credits: float | None = None
    disjoint_from_rule_id: str | None = None
    is_specific: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "departments",
            frozenset(d.strip().upper() for d in self.departments if d and d.strip()),
        )
        if self.allowed_courses is not None:
            object.__setattr__(
                self,
                "allowed_courses",
                frozenset(normalize_course_code(c) for c in self.allowed_courses),
            )
        object.__setattr__(
            self,
            "excluded_courses",
            frozenset(normalize_course_code(c) for c in self.excluded_courses),
        )
        object.__setattr__(
            self,
            "capped_course_subset",
            frozenset(normalize_course_code(c) for c in self.capped_course_subset),
        )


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

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "target_credits",
            _validate_credit_value(self.target_credits, "target_credits"),
        )
        object.__setattr__(
            self,
            "max_junior_credits",
            _validate_credit_value(self.max_junior_credits, "max_junior_credits"),
        )
        object.__setattr__(
            self,
            "max_major_credits",
            _validate_credit_value(self.max_major_credits, "max_major_credits"),
        )
        object.__setattr__(
            self,
            "min_science_credits",
            _validate_credit_value(self.min_science_credits, "min_science_credits"),
        )
        object.__setattr__(
            self,
            "max_transfer_credits",
            _validate_credit_value(self.max_transfer_credits, "max_transfer_credits"),
        )
        object.__setattr__(
            self,
            "min_overall_gpa",
            _validate_credit_value(self.min_overall_gpa, "min_overall_gpa"),
        )
        object.__setattr__(
            self,
            "min_major_gpa",
            _validate_credit_value(self.min_major_gpa, "min_major_gpa"),
        )
        object.__setattr__(
            self,
            "major_departments",
            frozenset(d.strip().upper() for d in self.major_departments if d and d.strip()),
        )
        object.__setattr__(
            self,
            "science_departments",
            frozenset(d.strip().upper() for d in self.science_departments if d and d.strip()),
        )
        object.__setattr__(
            self,
            "major_excluded_courses",
            frozenset(normalize_course_code(c) for c in self.major_excluded_courses),
        )
        object.__setattr__(
            self,
            "science_excluded_courses",
            frozenset(normalize_course_code(c) for c in self.science_excluded_courses),
        )
        object.__setattr__(
            self,
            "mutual_exclusion_pairs",
            tuple(
                (normalize_course_code(a), normalize_course_code(b))
                for a, b in self.mutual_exclusion_pairs
            ),
        )


def rule_matches_course(rule: RequirementRule, course_code: str) -> bool:
    """Return True if `course_code` satisfies the structural filter of `rule`."""
    code = normalize_course_code(course_code)
    parsed = parse_course_code(code)
    if not parsed or parsed[2]:
        return False
    dept, level_num, _ = parsed

    if code in rule.excluded_courses:
        return False
    if rule.allowed_courses is not None and code not in rule.allowed_courses:
        return False
    if rule.departments and dept not in rule.departments:
        return False
    if not (rule.min_level <= level_num <= rule.max_level):
        return False
    return True


def _merge_pareto(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    pairs.sort(key=lambda item: (-item[0], -item[1]))
    pruned: list[tuple[int, int]] = []
    best_total = -1
    for sci_val, tot_val in pairs:
        if tot_val > best_total:
            pruned.append((sci_val, tot_val))
            best_total = tot_val
    return pruned


def solve_degree_caps(
    courses: list[tuple[float, bool, bool, bool, bool]],
    *,
    max_junior: float,
    max_major: float,
    max_transfer: float,
    min_science: float = 0.0,
) -> tuple[float, float, float | None]:
    """
    Solve exact discrete cap optimization over (credits, is_j, is_m, is_t, is_s) tuples.
    Returns (max_total, max_science, max_total_with_min_science_or_None).
    """
    cap_j_f = _validate_credit_value(max_junior, "max_junior")
    cap_m_f = _validate_credit_value(max_major, "max_major")
    cap_t_f = _validate_credit_value(max_transfer, "max_transfer")
    req_s_f = _validate_credit_value(min_science, "min_science")

    norm_courses: list[tuple[float, bool, bool, bool, bool]] = []
    sum_total = 0.0
    sum_sci = 0.0
    sum_j = 0.0
    sum_m = 0.0
    sum_t = 0.0
    for cr, ij, im, it, is_s in courses:
        w = _validate_credit_value(cr, "course credit")
        if w <= 0.0:
            continue
        norm_courses.append((w, bool(ij), bool(im), bool(it), bool(is_s)))
        sum_total += w
        if is_s:
            sum_sci += w
        if ij:
            sum_j += w
        if im:
            sum_m += w
        if it:
            sum_t += w

    # O(N) fast path when no cap is exceeded.
    if (
        sum_j <= cap_j_f + 1e-9
        and sum_m <= cap_m_f + 1e-9
        and sum_t <= cap_t_f + 1e-9
    ):
        total_r = round(sum_total, 6)
        sci_r = round(sum_sci, 6)
        joint_r = total_r if sum_sci + 1e-9 >= req_s_f else None
        return total_r, sci_r, joint_r

    # Exact rational -> integer scaling (handles 1.5, 0.5, 3.0, 4.0, 6.0, etc. cleanly).
    all_fracs = [
        Fraction(str(round(x, 6)))
        for x in (cap_j_f, cap_m_f, cap_t_f, req_s_f)
    ] + [Fraction(str(round(c[0], 6))) for c in norm_courses]
    lcm_den = 1
    for frac in all_fracs:
        lcm_den = math.lcm(lcm_den, frac.denominator)
    ints = [int(frac * lcm_den) for frac in all_fracs]
    gcd_val = 0
    for val in ints:
        if val > 0:
            gcd_val = math.gcd(gcd_val, val)
    gcd_val = gcd_val or 1
    scale = Fraction(lcm_den, gcd_val)

    def _to_int(x: float) -> int:
        return int(Fraction(str(round(x, 6))) * scale)

    cap_j = _to_int(cap_j_f)
    cap_m = _to_int(cap_m_f)
    cap_t = _to_int(cap_t_f)
    req_s = _to_int(req_s_f)

    # Drop any cap dimension that cannot bind (reduces DP dimensionality dramatically).
    j_active = sum_j > cap_j_f + 1e-9
    m_active = sum_m > cap_m_f + 1e-9
    t_active = sum_t > cap_t_f + 1e-9

    base_total = 0
    base_sci = 0
    constrained: list[tuple[int, int, int, int, int]] = []
    for cr, ij, im, it, is_s in norm_courses:
        w = _to_int(cr)
        dj = w if (ij and j_active) else 0
        dm = w if (im and m_active) else 0
        dt = w if (it and t_active) else 0
        ds = w if is_s else 0
        if dj == 0 and dm == 0 and dt == 0:
            base_total += w
            base_sci += ds
        else:
            constrained.append((w, dj, dm, dt, ds))

    dp_total: dict[tuple[int, int, int], int] = {(0, 0, 0): 0}
    dp_sci: dict[tuple[int, int, int], int] = {(0, 0, 0): 0}

    for w, dj, dm, dt, ds in constrained:
        nxt_total = dict(dp_total)
        for (j, m, t), val in dp_total.items():
            nj, nm, nt = j + dj, m + dm, t + dt
            if nj <= cap_j and nm <= cap_m and nt <= cap_t:
                nv = val + w
                if nv > nxt_total.get((nj, nm, nt), -1):
                    nxt_total[(nj, nm, nt)] = nv
        dp_total = nxt_total

        if ds > 0:
            nxt_sci = dict(dp_sci)
            for (j, m, t), val in dp_sci.items():
                nj, nm, nt = j + dj, m + dm, t + dt
                if nj <= cap_j and nm <= cap_m and nt <= cap_t:
                    nv = val + ds
                    if nv > nxt_sci.get((nj, nm, nt), -1):
                        nxt_sci[(nj, nm, nt)] = nv
            dp_sci = nxt_sci

    max_total_i = base_total + max(dp_total.values())
    max_sci_i = base_sci + max(dp_sci.values())

    joint_best_i: int | None
    if max_sci_i < req_s:
        joint_best_i = None
    elif req_s <= base_sci:
        joint_best_i = max_total_i
    else:
        # Process science courses first (clamping at req_s collapses states early)
        ordered = sorted(
            constrained,
            key=lambda item: (0 if item[4] > 0 else 1, -item[0]),
        )
        suffix_sci = [0] * (len(ordered) + 1)
        for idx in range(len(ordered) - 1, -1, -1):
            suffix_sci[idx] = suffix_sci[idx + 1] + ordered[idx][4]

        dp_joint: dict[tuple[int, int, int], list[tuple[int, int]]] = {
            (0, 0, 0): [(min(base_sci, req_s), base_total)]
        }
        for idx, (w, dj, dm, dt, ds) in enumerate(ordered):
            rem_sci = suffix_sci[idx + 1]
            nxt_joint: dict[tuple[int, int, int], list[tuple[int, int]]] = {}

            for key, frontier in dp_joint.items():
                kept = [(s, tot) for s, tot in frontier if s + rem_sci >= req_s]
                if kept:
                    nxt_joint.setdefault(key, []).extend(kept)
                j, m, t = key
                nj, nm, nt = j + dj, m + dm, t + dt
                if nj <= cap_j and nm <= cap_m and nt <= cap_t:
                    taken_pts = [
                        (min(req_s, s + ds), tot + w)
                        for s, tot in frontier
                        if min(req_s, s + ds) + rem_sci >= req_s
                    ]
                    if taken_pts:
                        nxt_joint.setdefault((nj, nm, nt), []).extend(taken_pts)

            dp_joint = {k: _merge_pareto(v) for k, v in nxt_joint.items()}

        joint_best_i = None
        for frontier in dp_joint.values():
            for sci_val, tot_val in frontier:
                if sci_val >= req_s and (joint_best_i is None or tot_val > joint_best_i):
                    joint_best_i = tot_val

    def _to_float(val: int | None) -> float | None:
        if val is None:
            return None
        return round(float(Fraction(val) / scale), 6)

    max_total_f = _to_float(max_total_i)
    max_sci_f = _to_float(max_sci_i)
    assert max_total_f is not None and max_sci_f is not None
    return max_total_f, max_sci_f, _to_float(joint_best_i)


def _compute_capped_credits(
    courses: list[tuple[float, bool, bool, bool]],
    *,
    max_junior: float,
    max_major: float,
    max_transfer: float,
) -> float:
    """Compute exact discrete maximum applicable credits under junior, major, and transfer caps."""
    extended = [(cr, ij, im, it, False) for cr, ij, im, it in courses]
    return solve_degree_caps(
        extended,
        max_junior=max_junior,
        max_major=max_major,
        max_transfer=max_transfer,
        min_science=0.0,
    )[0]


def _credit_for_course(
    code: str,
    course_credits: dict[str, float] | None,
    default_credits: float,
) -> float:
    default_val = _validate_credit_value(default_credits, "default_credits")
    parsed = parse_course_code(code)
    if parsed is None or parsed[2]:
        return 0.0
    if course_credits and code in course_credits:
        return _validate_credit_value(course_credits[code], f"Credits for {code}")
    if code in KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS:
        return KNOWN_ARTS_SCIENCE_NON_THREE_CREDITS[code]
    return default_val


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
    capped_subset_earned: float | None = None
    capped_subset_remaining: float | None = None
    if rule.capped_course_subset and rule.capped_subset_max_credits is not None:
        subset_cr = sum(
            credits_map.get(code, 0.0)
            for code in matched
            if code in rule.capped_course_subset
        )
        max_sub = float(rule.capped_subset_max_credits)
        normal_cr = raw_matched_credits - subset_cr
        allowed_subset = min(subset_cr, max_sub)
        capped_subset_excess = round(subset_cr - allowed_subset, 6)
        capped_subset_earned = round(subset_cr, 6)
        capped_subset_remaining = round(max(0.0, max_sub - subset_cr), 6)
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
        if alloc_sum + 1e-9 >= rule.required_credits:
            break
        allocated.append(code)
        alloc_sum += credits_map.get(code, 0.0)

    remaining_credits = round(max(0.0, rule.required_credits - earned_credits), 6)
    satisfied = earned_credits + 1e-9 >= rule.required_credits

    missing_courses: list[str] = []
    if not satisfied and rule.allowed_courses is not None:
        missing_courses = sorted(
            c
            for c in rule.allowed_courses
            if rule_matches_course(rule, c)
            and c not in matched
            and c not in excluded_by_disjoint
        )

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
        "capped_subset_earned": capped_subset_earned,
        "capped_subset_remaining": capped_subset_remaining,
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
    default_val = _validate_credit_value(default_credits, "default_credits")
    taken_norm = normalize_transcript(taken)
    credits_override = (
        {
            normalize_course_code(k): _validate_credit_value(v, f"Credits for {k}")
            for k, v in course_credits.items()
        }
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
    invalid_courses: list[str] = []
    invalid_grades: list[str] = []
    unknown_courses: list[str] = []
    gpa_attempts: dict[str, str] = {}
    warnings: list[str] = []

    for code, grade in sorted(taken_norm.items()):
        parsed = parse_course_code(code)
        if parsed is None:
            invalid_courses.append(code)
            continue
        if parsed[2]:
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

    # Enforce mutual exclusion pairs in 3 priority passes so an IP course eliminated
    # by a completed partner can never first eliminate a non-conflicting IP course:
    # (1) completed vs completed, (2) completed vs IP, (3) IP vs IP.
    kept_completed = dict(completed_raw)
    kept_ip = dict(in_progress_map)
    excluded_duplicates_set: set[str] = set()

    for primary, secondary in spec.mutual_exclusion_pairs:
        if primary in kept_completed and secondary in kept_completed:
            kept_completed.pop(secondary)
            gpa_attempts.pop(secondary, None)
            excluded_duplicates_set.add(secondary)
            warnings.append(
                f"Mutual exclusion: {secondary} excluded because credit was already counted for {primary}."
            )

    for primary, secondary in spec.mutual_exclusion_pairs:
        if primary in kept_completed and secondary in kept_ip:
            kept_ip.pop(secondary)
            excluded_duplicates_set.add(secondary)
            warnings.append(
                f"Mutual exclusion: in-progress {secondary} excluded because completed {primary} is counted."
            )
        elif secondary in kept_completed and primary in kept_ip:
            kept_ip.pop(primary)
            excluded_duplicates_set.add(primary)
            warnings.append(
                f"Mutual exclusion: in-progress {primary} excluded because completed {secondary} is counted."
            )

    for primary, secondary in spec.mutual_exclusion_pairs:
        if primary in kept_ip and secondary in kept_ip:
            kept_ip.pop(secondary)
            excluded_duplicates_set.add(secondary)
            warnings.append(
                f"Mutual exclusion: in-progress {secondary} excluded because in-progress {primary} is counted."
            )

    excluded_duplicates = sorted(excluded_duplicates_set)
    active_courses: dict[str, str] = dict(kept_completed)
    if include_in_progress:
        active_courses.update(kept_ip)

    completed = sorted(kept_completed.keys())
    in_progress = sorted(kept_ip.keys())

    all_active_codes = set(active_courses) | set(gpa_attempts) | set(kept_ip)
    credits_map = {
        code: _credit_for_course(code, credits_override, default_val)
        for code in all_active_codes
    }

    cap_tuples: list[tuple[float, bool, bool, bool, bool]] = []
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
        cap_tuples.append((cr, is_j, is_m, is_t, is_s))

    unconstrained_applicable, science_earned, joint_applicable = solve_degree_caps(
        cap_tuples,
        max_junior=spec.max_junior_credits,
        max_major=spec.max_major_credits,
        max_transfer=spec.max_transfer_credits,
        min_science=spec.min_science_credits,
    )
    if science_earned + 1e-9 >= spec.min_science_credits:
        applicable_credits = joint_applicable if joint_applicable is not None else 0.0
        if applicable_credits + 1e-9 < unconstrained_applicable:
            gap = round(unconstrained_applicable - applicable_credits, 6)
            warnings.append(
                f"Joint cap constraint: {gap:g} credit(s) cannot simultaneously count with the "
                f"{spec.min_science_credits:g}-credit Science minimum under degree caps."
            )
    else:
        applicable_credits = unconstrained_applicable

    capped_excess = round(max(0.0, raw_earned - applicable_credits), 6)
    remaining_total = round(max(0.0, spec.target_credits - applicable_credits), 6)
    in_progress_credits = round(
        sum(credits_map.get(c, 0.0) for c in kept_ip), 6
    )

    if invalid_courses:
        warnings.append(
            f"Malformed course codes failed closed (0 credits): {', '.join(sorted(invalid_courses))}."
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
                    c for c in kept_ip if include_in_progress and _is_science_course(spec, c)
                ),
                "missing_courses": [],
                "capped_subset_excess": round(max(0.0, science_raw - science_earned), 6),
                "capped_subset_earned": None,
                "capped_subset_remaining": None,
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
                    kept_ip.keys() if include_in_progress else []
                ),
                "missing_courses": [],
                "capped_subset_excess": capped_excess,
                "capped_subset_earned": None,
                "capped_subset_remaining": None,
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
                "capped_subset_earned": None,
                "capped_subset_remaining": None,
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
                "capped_subset_earned": None,
                "capped_subset_remaining": None,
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
            "unconstrained_applicable": unconstrained_applicable,
            "joint_applicable": joint_applicable,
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
            "invalid_courses": sorted(invalid_courses),
            "invalid_grades": sorted(invalid_grades),
            "unknown_courses": sorted(unknown_courses),
            "excluded_duplicates": excluded_duplicates,
        },
        "requirements": requirements,
        "satisfied": satisfied_list,
        "remaining": remaining_list,
        "warnings": warnings,
    }
