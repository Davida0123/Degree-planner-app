"""MacEwan University BSc Computer Science (120-credit) degree specifications."""

from __future__ import annotations

from degree.catalog import normalize_course_code, parse_course_code
from degree.model import DegreeSpec, RequirementRule

AVAILABLE_CS_STREAMS: tuple[str, ...] = (
    "general",
    "systems_security",
    "databases_viz",
    "gaming",
)

# PSYC has dual Arts/Science status depending on course, so it is conservatively
# excluded from automatic Science credits (counts toward Social Sciences breadth).
SCIENCE_DEPARTMENTS: frozenset[str] = frozenset(
    {
        "ASTR",
        "BICM",
        "BIOL",
        "BOTN",
        "CHEM",
        "CMPT",
        "DATA",
        "EASC",
        "ENVS",
        "GENE",
        "MATH",
        "PHYS",
        "SCIE",
        "STAT",
        "ZOOL",
    }
)

SOCIAL_SCIENCE_DEPARTMENTS: frozenset[str] = frozenset(
    {"ANTH", "ECON", "GEND", "LING", "POLS", "PSYC", "SOCI", "URBW"}
)

HUMANITIES_DEPARTMENTS: frozenset[str] = frozenset(
    {
        "CLAS",
        "COMP",
        "HIST",
        "HUMN",
        "PHIL",
        "CHIN",
        "FREN",
        "GERM",
        "GREK",
        "JAPN",
        "LATN",
        "NEHI",
        "SPAN",
    }
)

# Verified 2026-2027 MacEwan lab-bearing courses (Schedule lab hours > 0)
# embedded so clean checkouts fail closed without local MacEwan_courses.json.
VERIFIED_LAB_BIOL_EASC: frozenset[str] = frozenset(
    {
        "BIOL 107", "BIOL 108", "BIOL 205", "BIOL 207", "BIOL 208",
        "BIOL 211", "BIOL 212", "BIOL 245", "BIOL 300", "BIOL 310",
        "BIOL 312", "BIOL 313", "BIOL 314", "BIOL 316", "BIOL 337",
        "BIOL 341", "BIOL 342", "BIOL 345", "BIOL 361", "BIOL 365",
        "BIOL 371", "BIOL 410", "BIOL 421", "BIOL 422", "BIOL 445",
        "EASC 101", "EASC 102", "EASC 219", "EASC 221", "EASC 225",
        "EASC 226", "EASC 230", "EASC 240", "EASC 271", "EASC 320",
        "EASC 321", "EASC 322", "EASC 323", "EASC 324", "EASC 326",
        "EASC 330", "EASC 334",
    }
)

VERIFIED_LAB_CHEM_PHYS: frozenset[str] = frozenset(
    {
        "CHEM 101", "CHEM 102", "CHEM 211", "CHEM 232", "CHEM 242",
        "CHEM 261", "CHEM 263", "CHEM 311", "CHEM 320", "CHEM 322",
        "CHEM 333", "CHEM 342", "CHEM 353", "CHEM 362", "CHEM 372",
        "CHEM 380", "CHEM 391", "CHEM 441", "CHEM 442", "CHEM 472",
        "CHEM 474", "CHEM 496",
        "PHYS 124", "PHYS 126", "PHYS 144", "PHYS 146", "PHYS 206",
        "PHYS 208", "PHYS 224", "PHYS 226", "PHYS 332", "PHYS 390",
    }
)

MUTUAL_EXCLUSION_PAIRS: tuple[tuple[str, str], ...] = (
    ("CMPT 340", "MATH 335"),
    ("STAT 151", "STAT 161"),
    ("CMPT 250", "DESN 240"),
    ("CMPT 250", "DESN 242"),
    ("CHEM 101", "CHME 103"),
    ("CHEM 102", "CHME 105"),
)

INDEPENDENT_STUDY_CMPT: frozenset[str] = frozenset({"CMPT 398", "CMPT 496", "CMPT 498"})


def _required_course_rule(
    rule_id: str,
    group: str,
    course_code: str,
    title: str | None = None,
) -> RequirementRule:
    return RequirementRule(
        id=rule_id,
        group=group,
        title=title or course_code,
        required_credits=3.0,
        allowed_courses=frozenset({course_code}),
    )


def _stream_rules(stream: str) -> tuple[RequirementRule, ...]:
    if stream == "general":
        return (
            RequirementRule(
                id="stream_general_200_choice",
                group="major_stream",
                title="General stream: 6 credits from CMPT 204/229/250/280/291",
                required_credits=6.0,
                allowed_courses=frozenset(
                    {"CMPT 204", "CMPT 229", "CMPT 250", "CMPT 280", "CMPT 291"}
                ),
            ),
        )
    if stream == "systems_security":
        codes = (
            "CMPT 229",
            "CMPT 280",
            "CMPT 360",
            "CMPT 361",
            "CMPT 380",
            "CMPT 464",
            "CMPT 480",
        )
        return tuple(
            _required_course_rule(
                f"stream_syssec_{c.lower().replace(' ', '_')}",
                "major_stream",
                c,
                f"Systems & Security stream: {c}",
            )
            for c in codes
        )
    if stream == "databases_viz":
        codes = (
            "CMPT 250",
            "CMPT 272",
            "CMPT 291",
            "CMPT 391",
            "CMPT 450",
            "CMPT 491",
        )
        return tuple(
            _required_course_rule(
                f"stream_dbviz_{c.lower().replace(' ', '_')}",
                "major_stream",
                c,
                f"Databases & Interactive Visualization stream: {c}",
            )
            for c in codes
        )
    if stream == "gaming":
        codes = ("CMPT 230", "CMPT 330", "CMPT 370", "CMPT 430")
        return tuple(
            _required_course_rule(
                f"stream_gaming_{c.lower().replace(' ', '_')}",
                "major_stream",
                c,
                f"Gaming stream: {c}",
            )
            for c in codes
        )
    raise ValueError(
        f"Unknown CS stream: {stream!r}. Expected one of {AVAILABLE_CS_STREAMS}."
    )


def get_bsc_cs_degree(
    stream: str = "general",
    *,
    lab_courses: frozenset[str] | None = None,
) -> DegreeSpec:
    """Return the 120-credit MacEwan BSc Computer Science DegreeSpec for `stream`."""
    stream_key = stream.strip().lower()
    stream_reqs = _stream_rules(stream_key)

    if lab_courses is not None:
        bio_easc_set: set[str] = set()
        chem_phys_set: set[str] = set()
        for raw_code in lab_courses:
            norm = normalize_course_code(raw_code)
            parsed = parse_course_code(norm)
            if not parsed or parsed[2]:
                continue
            if parsed[0] in {"BIOL", "EASC"}:
                bio_easc_set.add(norm)
            elif parsed[0] in {"CHEM", "PHYS"}:
                chem_phys_set.add(norm)
        bio_easc_labs = frozenset(bio_easc_set)
        chem_phys_labs = frozenset(chem_phys_set)
    else:
        bio_easc_labs = VERIFIED_LAB_BIOL_EASC
        chem_phys_labs = VERIFIED_LAB_CHEM_PHYS

    stream_titles = {
        "general": "General Computer Science",
        "systems_security": "Systems and Information Security",
        "databases_viz": "Databases and Interactive Visualization",
        "gaming": "Gaming",
    }

    rules: tuple[RequirementRule, ...] = (
        # 1. Major core (15 credits)
        _required_course_rule("major_core_cmpt_103", "major_core", "CMPT 103", "Major core: CMPT 103"),
        _required_course_rule("major_core_cmpt_200", "major_core", "CMPT 200", "Major core: CMPT 200"),
        _required_course_rule("major_core_cmpt_201", "major_core", "CMPT 201", "Major core: CMPT 201"),
        _required_course_rule("major_core_cmpt_395", "major_core", "CMPT 395", "Major core: CMPT 395"),
        _required_course_rule("major_core_cmpt_496", "major_core", "CMPT 496", "Major core: CMPT 496"),
        # 2. Supporting math/stats (9 credits)
        _required_course_rule("supporting_math_114", "supporting", "MATH 114", "Supporting: MATH 114"),
        RequirementRule(
            id="supporting_linear_algebra",
            group="supporting",
            title="Supporting: MATH 120 or MATH 125",
            required_credits=3.0,
            allowed_courses=frozenset({"MATH 120", "MATH 125"}),
        ),
        _required_course_rule("supporting_stat_151", "supporting", "STAT 151", "Supporting: STAT 151"),
        # 3. Stream requirements
        *stream_reqs,
        # 4. Major depth requirements
        RequirementRule(
            id="major_total_cmpt",
            group="major_depth",
            title="Minimum 42 CMPT credits (excluding CMPT 104; max 9 independent study)",
            required_credits=42.0,
            departments=frozenset({"CMPT"}),
            excluded_courses=frozenset({"CMPT 104"}),
            capped_course_subset=INDEPENDENT_STUDY_CMPT,
            capped_subset_max_credits=9.0,
        ),
        RequirementRule(
            id="major_senior_cmpt",
            group="major_depth",
            title="Minimum 36 senior-level (200+) CMPT credits (max 9 independent study)",
            required_credits=36.0,
            departments=frozenset({"CMPT"}),
            min_level=200,
            capped_course_subset=INDEPENDENT_STUDY_CMPT,
            capped_subset_max_credits=9.0,
        ),
        RequirementRule(
            id="major_upper_cmpt",
            group="major_depth",
            title="Minimum 15 credits at 300/400-level CMPT",
            required_credits=15.0,
            departments=frozenset({"CMPT"}),
            min_level=300,
        ),
        RequirementRule(
            id="major_400_cmpt",
            group="major_depth",
            title="Minimum 6 credits at 400-level CMPT",
            required_credits=6.0,
            departments=frozenset({"CMPT"}),
            min_level=400,
        ),
        # 5. BSc Breadth requirements (36 credits)
        _required_course_rule("breadth_english_102", "breadth", "ENGL 102", "Breadth: ENGL 102"),
        RequirementRule(
            id="breadth_english_additional",
            group="breadth",
            title="Breadth: 3 additional ENGL credits (excl. ENGL 102/108/111/211)",
            required_credits=3.0,
            departments=frozenset({"ENGL"}),
            excluded_courses=frozenset({"ENGL 102", "ENGL 108", "ENGL 111", "ENGL 211"}),
        ),
        RequirementRule(
            id="breadth_bio_easc",
            group="breadth",
            title="Breadth: 6 credits in lab-based BIOL or EASC",
            required_credits=6.0,
            departments=frozenset({"BIOL", "EASC"}),
            allowed_courses=bio_easc_labs,
        ),
        RequirementRule(
            id="breadth_chem_phys",
            group="breadth",
            title="Breadth: 6 credits in lab-based CHEM or PHYS",
            required_credits=6.0,
            departments=frozenset({"CHEM", "PHYS"}),
            allowed_courses=chem_phys_labs,
        ),
        RequirementRule(
            id="breadth_math_core",
            group="breadth",
            title="Breadth: 3 credits from MATH 114, MATH 120, or MATH 125",
            required_credits=3.0,
            allowed_courses=frozenset({"MATH 114", "MATH 120", "MATH 125"}),
        ),
        RequirementRule(
            id="breadth_math_additional",
            group="breadth",
            title="Breadth: 3 additional CMPT/MATH/STAT credits (excl. CMPT 104, MATH 160/170)",
            required_credits=3.0,
            departments=frozenset({"CMPT", "MATH", "STAT"}),
            excluded_courses=frozenset({"CMPT 104", "MATH 160", "MATH 170"}),
            disjoint_from_rule_id="breadth_math_core",
        ),
        RequirementRule(
            id="breadth_social_science",
            group="breadth",
            title="Breadth: 6 credits in Social Sciences",
            required_credits=6.0,
            departments=SOCIAL_SCIENCE_DEPARTMENTS,
        ),
        RequirementRule(
            id="breadth_humanities",
            group="breadth",
            title="Breadth: 6 credits in Humanities",
            required_credits=6.0,
            departments=HUMANITIES_DEPARTMENTS,
        ),
    )

    return DegreeSpec(
        program_id=f"macewan-bsc-cs-{stream_key}",
        name=f"BSc Computer Science ({stream_titles[stream_key]})",
        stream=stream_key,
        target_credits=120.0,
        max_junior_credits=48.0,
        major_departments=frozenset({"CMPT"}),
        major_excluded_courses=frozenset({"CMPT 104"}),
        max_major_credits=60.0,
        min_science_credits=72.0,
        science_departments=SCIENCE_DEPARTMENTS,
        science_excluded_courses=frozenset({"CMPT 104", "MATH 160", "MATH 170"}),
        max_transfer_credits=60.0,
        min_overall_gpa=2.0,
        min_major_gpa=2.0,
        mutual_exclusion_pairs=MUTUAL_EXCLUSION_PAIRS,
        rules=rules,
    )
