import re

COURSE_CODE_RE = re.compile(r"\b([A-Za-z]{3,4})\s+(\d{3})(?![A-Za-z0-9])")
GRADE_TOKEN_PATTERN = r"(?:CR|[A-D][+-]?)"
GRADE_TAG_RE = re.compile(r"__GRADE_(CR|[A-D][+-]?)__")

# Case-insensitive keywords, case-sensitive grade letter [A-D][+-]? or CR so lowercase "a" is never a grade.
LEADING_GRADE_FULL_RE = re.compile(
    r"^(?:[Aa]\s+)?"
    r"(?:[Mm][Ii][Nn][Ii][Mm][Uu][Mm]\s+[Gg][Rr][Aa][Dd][Ee][Ss]?\s+[Oo][Ff]"
    r"|[Gg][Rr][Aa][Dd][Ee][Ss]?\s+[Oo][Ff]\s+[Aa][Tt]\s+[Ll][Ee][Aa][Ss][Tt]"
    r"|[Aa][Tt]\s+[Ll][Ee][Aa][Ss][Tt](?:\s+[Aa])?"
    r"|[Mm][Ii][Nn][Ii][Mm][Uu][Mm]\s+[Oo][Ff]"
    r"|[Mm][Ii][Nn][Ii][Mm][Uu][Mm])\s+"
    r"(CR|[A-D][+-]?)\s+(?:[Ii][Nn]|[Ff][Oo][Rr])\s+"
)
LEADING_GRADE_SHORT_RE = re.compile(
    r"^(?:[Aa]\s+)?(CR|[A-D][+-]?)\s+(?:[Ii][Nn]|[Ff][Oo][Rr])\s+"
)
LEADING_CREDIT_IN_RE = re.compile(
    r"^(?:[Aa]\s+)?[Cc][Rr][Ee][Dd][Ii][Tt]\s+[Ii][Nn]\s+"
)
TRAILING_GRADE_RE = re.compile(
    r"\b([A-Za-z]{3,4}\s+\d{3})\b\s+"
    r"(?:[Ww][Ii][Tt][Hh]\s+(?:[Aa]\s+)?(?:[Mm][Ii][Nn][Ii][Mm][Uu][Mm]\s+)?[Gg][Rr][Aa][Dd][Ee]\s+[Oo][Ff]\s+"
    r"|[Ww][Ii][Tt][Hh]\s+(?:[Aa]\s+)?)"
    r"(CR|[A-D][+-]?)"
    r"(?:\s+[Oo][Rr]\s+(?:[Bb][Ee][Tt][Tt][Ee][Rr]|[Hh][Ii][Gg][Hh][Ee][Rr]))?"
    r"(?=\s|$|[),;.])"
)
EDITORIAL_NOTE_RE = re.compile(r"\s*\(\s*Note\s*:[^)]*\)", re.IGNORECASE)
QUANTIFIER_RE = re.compile(
    r"\b(?:one\s+of|any\s+of|either\s+of|either)\b\s*", re.IGNORECASE
)


def _has_course_code(text: str) -> bool:
    return bool(COURSE_CODE_RE.search(text))


def _strip_grade_tags(text: str) -> str:
    return GRADE_TAG_RE.sub("", text).strip()


def _tag_trailing_grades(text: str) -> str:
    def _replace(match: re.Match) -> str:
        course = re.sub(r"\s+", " ", match.group(1)).upper()
        grade = match.group(2).upper()
        return f"{course}__GRADE_{grade}__"

    return TRAILING_GRADE_RE.sub(_replace, text)


def _strip_leading_grade_scope(text: str) -> tuple[str | None, str]:
    match = LEADING_GRADE_FULL_RE.match(text)
    if match:
        return match.group(1).upper(), text[match.end():].strip()

    short_match = LEADING_GRADE_SHORT_RE.match(text)
    if short_match:
        return short_match.group(1).upper(), text[short_match.end():].strip()

    credit_match = LEADING_CREDIT_IN_RE.match(text)
    if credit_match:
        return "CR", text[credit_match.end():].strip()

    return None, text


def _strip_outer_parens(text: str) -> str:
    cleaned = text.strip()
    while len(cleaned) >= 2 and cleaned.startswith("(") and cleaned.endswith(")"):
        depth = 0
        encloses_all = True
        for idx, ch in enumerate(cleaned):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < len(cleaned) - 1:
                    encloses_all = False
                    break
        if encloses_all and depth == 0:
            cleaned = cleaned[1:-1].strip()
        else:
            break
    return cleaned


def _group_quantifiers(text: str) -> str:
    """Wrap 'one of' / 'either' disjunctions in parentheses to preserve precedence."""
    out = []
    i = 0
    while i < len(text):
        match = QUANTIFIER_RE.match(text, i)
        if not match:
            out.append(text[i])
            i += 1
            continue

        j = match.end()
        rel_depth = 0
        span_end = len(text)
        while j < len(text):
            ch = text[j]
            if ch == "(":
                rel_depth += 1
                j += 1
            elif ch == ")":
                if rel_depth == 0:
                    span_end = j
                    break
                rel_depth -= 1
                j += 1
            elif rel_depth == 0:
                if ch == ";":
                    span_end = j
                    break
                and_match = re.match(r"\band\b", text[j:], re.IGNORECASE)
                if and_match and (j == 0 or not text[j - 1].isalnum()):
                    span_end = j
                    break
                j += 1
            else:
                j += 1

        raw_span = text[match.end():span_end]
        trailing_ws_len = len(raw_span) - len(raw_span.rstrip())
        trailing_ws = raw_span[len(raw_span) - trailing_ws_len:] if trailing_ws_len else ""
        trimmed_span = raw_span.strip()

        trailing_period = ""
        if trimmed_span.endswith("."):
            trimmed_span = trimmed_span[:-1].rstrip()
            trailing_period = "."

        inner = _group_quantifiers(trimmed_span)
        has_top_or = len(split_at_top_level(inner, r"\bor\b")) > 1
        if has_top_or and (_has_course_code(inner) or "(" in inner):
            inner_unwrapped = _strip_outer_parens(inner)
            out.append(f"({inner_unwrapped}){trailing_period}{trailing_ws}")
            i = span_end
        else:
            out.append(text[i:match.end()])
            i = match.end()

    return "".join(out)


def normalize_prereq_str(raw_txt: str) -> str:
    """
    Preprocessor that normalizes passed prerequisite string to enhance reading and sorting of data.
    """
    if raw_txt is None:
        return "N/A"

    text = raw_txt.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    text = re.sub(r"\s+", " ", text).strip()
    if not text or text.lower() == "n/a":
        return "N/A"

    # 1. Forward-fill omitted department prefixes (e.g., "CMPT 101, 103, or 200", "MATH 114 / 115")
    dept_chain_pattern = (
        r"\b([A-Za-z]{3,4})\s+(\d{3})(?![A-Za-z0-9])"
        r"((?:\s*(?:,\s*(?:and|or)\b|,|/|\band\b|\bor\b)\s*\b\d{3}(?![A-Za-z0-9]))+)"
    )

    def expand_chain(match: re.Match) -> str:
        dept = match.group(1).upper()
        first_num = match.group(2)
        rest = match.group(3)
        expanded_rest = re.sub(r"\b(\d{3})(?![A-Za-z0-9])", rf"{dept} \1", rest)
        return f"{dept} {first_num}{expanded_rest}"

    text = re.sub(dept_chain_pattern, expand_chain, text, flags=re.IGNORECASE)

    # 2. Standardize slashes between course codes into grouped OR expressions
    slash_chain_pattern = r"\b([A-Za-z]{3,4}\s+\d{3})\b(?:\s*/\s*\b([A-Za-z]{3,4}\s+\d{3})\b)+"

    def expand_slashes(match: re.Match) -> str:
        courses = [
            re.sub(r"\s+", " ", c.strip()).upper()
            for c in match.group(0).split("/")
        ]
        return "(" + " or ".join(courses) + ")"

    text = re.sub(slash_chain_pattern, expand_slashes, text)

    # 3. Standardize Oxford commas and clean punctuation
    text = re.sub(r"\s*,\s*or\b", " or", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*,\s*and\b", " and", text, flags=re.IGNORECASE)

    # 4. Handle serial OR lists: "CMPT 101, CMPT 103 or CMPT 200" -> "CMPT 101 or CMPT 103 or CMPT 200"
    serial_or_pattern = (
        r"(\b[A-Za-z]{3,4}\s+\d{3}\b)\s*,\s*(?=\b[A-Za-z]{3,4}\s+\d{3}\b\s+or\b)"
    )
    while re.search(serial_or_pattern, text, flags=re.IGNORECASE):
        text = re.sub(serial_or_pattern, r"\1 or ", text, flags=re.IGNORECASE)

    # 5. Preserve quantifier grouping ("one of", "any of", "either of", "either")
    text = _group_quantifiers(text)
    text = re.sub(
        r"\bboth\s+(?=[A-Za-z]{3,4}\s+\d{3}\b|\()",
        "",
        text,
        flags=re.IGNORECASE,
    )

    # 6. Convert remaining standard commas between courses/groups to 'and' (Implicit AND)
    text = re.sub(
        r"(\b[A-Za-z]{3,4}\s+\d{3}\b|\))\s*,\s*(?=\b[A-Za-z]{3,4}\s+\d{3}\b|\()",
        r"\1 and ",
        text,
    )

    # 7. Clean up extra spaces
    text = re.sub(r"\s+", " ", text).strip()

    return text


def extract_grade_requirements(text: str, default_grade: str = "D") -> str:
    """
    Extracts explicit grade requirements from text and normalizes courses
    into a standardized format: COURSE_CODE__GRADE_MIN_GRADE__.
    """
    cleaned_text = text.strip()
    if not _has_course_code(cleaned_text):
        return cleaned_text

    # 1. Check for a Leading Grade Scope
    scope_grade, cleaned_text = _strip_leading_grade_scope(cleaned_text)
    active_scope_grade = scope_grade or default_grade.upper()

    # 2. Tag Trailing Inline Grades (e.g., "CMPT 103 with a minimum grade of B")
    cleaned_text = _tag_trailing_grades(cleaned_text)

    # 3. Tag Remaining Untagged Courses with the Active Scope Grade
    def tag_remaining(match: re.Match) -> str:
        course = re.sub(r"\s+", " ", match.group(1)).upper()
        return f"{course}__GRADE_{active_scope_grade}__"

    cleaned_text = re.sub(
        r"\b([A-Za-z]{3,4}\s+\d{3})(?![A-Za-z0-9])(?!__GRADE_)",
        tag_remaining,
        cleaned_text,
    )
    return cleaned_text.strip()


def make_course_node(token: str) -> dict:
    """
    Turns "CourseCode__GRADE_?__" into a COURSE_CHECK AST node,
    or falls back to a MANUAL_APPROVAL node.
    """
    stripped = token.strip()
    candidate = stripped[:-1].strip() if stripped.endswith(".") else stripped
    match = re.fullmatch(r"([A-Za-z]{3,4}\s+\d{3})__GRADE_(CR|[A-D][+-]?)__", candidate)
    if match:
        return {
            "node_type": "COURSE_CHECK",
            "course_code": re.sub(r"\s+", " ", match.group(1)).upper(),
            "min_grade": match.group(2).upper(),
        }
    return {
        "node_type": "MANUAL_APPROVAL",
        "raw_text": _strip_grade_tags(stripped),
    }


def split_at_top_level(text: str, delimiter_regex: str) -> list[str]:
    """
    Splits an expression by a passed logical delimiter (like AND, OR, or ;) only when that
    operator is outside of all parentheses.
    """
    parts = []
    current = []
    depth = 0
    i = 0
    pattern = re.compile(delimiter_regex, re.IGNORECASE)

    while i < len(text):
        char = text[i]

        if char == "(":
            depth += 1
            current.append(char)
            i += 1
        elif char == ")":
            depth = max(0, depth - 1)
            current.append(char)
            i += 1
        elif depth == 0:
            # Match at index i against the full string so word boundaries (\b) see the preceding character.
            match = pattern.match(text, i)
            if match and match.end() > i:
                parts.append("".join(current).strip())
                current = []
                i = match.end()
            else:
                current.append(char)
                i += 1
        else:
            current.append(char)
            i += 1

    if current:
        parts.append("".join(current).strip())

    return [p for p in parts if p]


def _make_logic_node(op: str, children: list[dict]) -> dict:
    flattened: list[dict] = []
    for child in children:
        if child.get("node_type") == op:
            flattened.extend(child.get("children", []))
        else:
            flattened.append(child)
    if len(flattened) == 1:
        return flattened[0]
    return {"node_type": op, "children": flattened}


def _clean_dangling_connectors(expr: str) -> str:
    cleaned = re.sub(
        r"^(?:in|for)\s+(?=\(|[A-Za-z]{3,4}\s+\d{3}(?![A-Za-z0-9]))",
        "",
        expr.strip(),
        flags=re.IGNORECASE,
    )
    return cleaned.strip()


def _unwrap_expr(expr: str) -> str:
    cleaned = expr.strip()
    if cleaned.endswith(").") and _has_course_code(cleaned):
        cleaned = cleaned[:-1].strip()
    return _strip_outer_parens(cleaned)


def _parse_expr(expr: str, inherited_grade: str = "D") -> dict:
    expr = _unwrap_expr(expr)
    if not _has_course_code(expr):
        return make_course_node(expr)

    # 1. Handle top-level semicolons before splitting on 'or'/'and'.
    semi_parts = split_at_top_level(expr, r";")
    if len(semi_parts) > 1:
        later_parts = semi_parts[1:]
        has_semi_or = any(re.match(r"^\s*or\b", p, re.IGNORECASE) for p in later_parts)
        has_semi_and = any(re.match(r"^\s*and\b", p, re.IGNORECASE) for p in later_parts)

        if has_semi_or and has_semi_and:
            or_branches = split_at_top_level(expr, r";\s*or\b")
            if len(or_branches) > 1:
                return _make_logic_node(
                    "OR", [_parse_expr(branch, inherited_grade) for branch in or_branches]
                )

        if has_semi_or and not has_semi_and:
            cleaned_branches = [
                re.sub(r"^\s*or\b\s*", "", part, flags=re.IGNORECASE)
                for part in semi_parts
            ]
            return _make_logic_node(
                "OR", [_parse_expr(branch, inherited_grade) for branch in cleaned_branches]
            )

        scope_grade, stripped_first = _strip_leading_grade_scope(semi_parts[0])
        current_grade = scope_grade or inherited_grade
        clauses = [stripped_first] + [
            re.sub(r"^\s*and\b\s*", "", part, flags=re.IGNORECASE)
            for part in later_parts
        ]
        return _make_logic_node(
            "AND", [_parse_expr(clause, current_grade) for clause in clauses]
        )

    # 2. Extract leading grade scope and unwrap any newly exposed outer parentheses.
    scope_grade, expr = _strip_leading_grade_scope(expr)
    current_grade = scope_grade or inherited_grade
    expr = _clean_dangling_connectors(expr)
    expr = _unwrap_expr(expr)

    if not _has_course_code(expr):
        return make_course_node(expr)

    # 3. Lowest precedence binary operator: OR
    or_parts = split_at_top_level(expr, r"\bor\b")
    if len(or_parts) > 1:
        return _make_logic_node(
            "OR", [_parse_expr(part, current_grade) for part in or_parts]
        )

    # 4. Higher precedence binary operator: AND
    and_parts = split_at_top_level(expr, r"\band\b")
    if len(and_parts) > 1:
        return _make_logic_node(
            "AND", [_parse_expr(part, current_grade) for part in and_parts]
        )

    # 5. Leaf node: single COURSE_CHECK or fallback MANUAL_APPROVAL
    leaf_candidate = expr[:-1].strip() if expr.endswith(".") else expr.strip()
    tagged = extract_grade_requirements(leaf_candidate, default_grade=current_grade)
    node = make_course_node(tagged)
    if node["node_type"] == "COURSE_CHECK":
        return node

    return make_course_node(expr)


def parse_prereq_to_ast(raw: str) -> dict:
    """
    Parses a raw MacEwan prerequisite string into a nested logical AST.
    Node types: AND, OR, COURSE_CHECK (course_code, min_grade), MANUAL_APPROVAL (raw_text).
    """
    if raw is None or not isinstance(raw, str):
        return {"node_type": "NONE"}

    normalized = normalize_prereq_str(raw)
    if normalized == "N/A":
        return {"node_type": "NONE"}

    without_notes = EDITORIAL_NOTE_RE.sub("", normalized)
    without_notes = re.sub(r"\s+", " ", without_notes).strip()
    if _has_course_code(without_notes):
        cleaned = without_notes
    else:
        cleaned = normalized

    # Tag trailing inline grades before splitting on 'or' so "B or better" stays intact.
    cleaned = _tag_trailing_grades(cleaned)
    return _parse_expr(cleaned, inherited_grade="D")



GRADE_ORDER = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F"]
GRADE_RANK = {
    grade: rank for rank, grade in enumerate(reversed(GRADE_ORDER), start=1)
}
FAILING_NON_LETTER_GRADES = {"NC", "NCR", "W", "AU", "AW", "IN"}
IN_PROGRESS_GRADES = {"IP"}


def grade_satisfies(
    actual_grade: str,
    min_grade: str,
    allow_in_progress: bool = False,
) -> tuple[bool, bool, str]:
    """
    Checks whether `actual_grade` satisfies `min_grade`.
    Returns (satisfied, used_in_progress, detail).
    """
    actual = str(actual_grade).strip().upper()
    req = str(min_grade).strip().upper()

    if req != "CR" and req not in GRADE_RANK:
        raise ValueError(f"Unknown minimum grade: {req!r}")

    if actual in FAILING_NON_LETTER_GRADES:
        return False, False, f"grade {actual} does not earn prerequisite credit"

    if actual in IN_PROGRESS_GRADES:
        if allow_in_progress:
            return True, True, "currently in progress (IP; conditional)"
        return False, True, f"currently in progress (IP; requires {req})"

    if req == "CR":
        if actual in {"CR", "TR"}:
            return True, False, f"{actual} satisfies CR"
        actual_rank = GRADE_RANK.get(actual)
        if actual_rank is not None and actual_rank >= GRADE_RANK["D"]:
            return True, False, f"{actual} >= D satisfies CR"
        return False, False, f"grade {actual} does not satisfy CR"

    required_rank = GRADE_RANK[req]
    if actual in {"CR", "TR"}:
        if required_rank <= GRADE_RANK["C-"]:
            return True, False, f"{actual} satisfies {req}"
        return False, False, f"{actual} cannot verify minimum grade {req} (> C-)"

    actual_rank = GRADE_RANK.get(actual)
    if actual_rank is not None and actual_rank >= required_rank:
        return True, False, f"{actual} >= {req}"
    return False, False, f"grade {actual}, requires at least {req}"


def _normalize_taken(taken: dict[str, str] | None) -> dict[str, str]:
    if not taken:
        return {}
    normalized: dict[str, str] = {}
    for code, grade in taken.items():
        clean_code = re.sub(r"\s+", " ", str(code).strip()).upper()
        clean_grade = str(grade).strip().upper()
        normalized[clean_code] = clean_grade
    return normalized


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _evaluate_node(
    node: dict | None,
    taken_norm: dict[str, str],
    allow_in_progress: bool = False,
    course_credits: dict[str, float] | None = None,
    default_credits: float = 3.0,
) -> dict:
    if not node or node.get("node_type") == "NONE":
        return {
            "satisfied": True,
            "missing": [],
            "reason": "No prerequisites required.",
            "in_progress": [],
        }

    node_type = node.get("node_type")

    if node_type == "COURSE_CHECK":
        course_code = re.sub(r"\s+", " ", node["course_code"].strip()).upper()
        min_grade = node.get("min_grade", "D").strip().upper()
        if min_grade != "CR" and min_grade not in GRADE_RANK:
            raise ValueError(f"Unknown minimum grade: {min_grade!r}")

        actual_grade = taken_norm.get(course_code)
        if actual_grade is None:
            return {
                "satisfied": False,
                "missing": [course_code],
                "reason": f"Missing {course_code} (minimum grade {min_grade}).",
                "in_progress": [],
            }

        ok, used_ip, detail = grade_satisfies(
            actual_grade, min_grade, allow_in_progress=allow_in_progress
        )
        ip_list = [course_code] if used_ip else []
        if not ok:
            return {
                "satisfied": False,
                "missing": [course_code],
                "reason": f"{course_code} ({detail}).",
                "in_progress": ip_list,
            }

        return {
            "satisfied": True,
            "missing": [],
            "reason": f"{course_code} satisfied ({detail}).",
            "in_progress": ip_list,
        }

    if node_type == "MANUAL_APPROVAL":
        raw_text = node["raw_text"]
        return {
            "satisfied": False,
            "missing": [raw_text],
            "reason": f"Requires manual approval: {raw_text}",
            "in_progress": [],
        }

    if node_type == "AND":
        children = node.get("children", [])
        if not children:
            return {
                "satisfied": True,
                "missing": [],
                "reason": "No prerequisites required.",
                "in_progress": [],
            }
        results = [
            _evaluate_node(
                child,
                taken_norm,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
            )
            for child in children
        ]
        in_progress = _dedupe_preserve_order(
            [item for res in results for item in res.get("in_progress", [])]
        )
        failed = [res for res in results if not res["satisfied"]]
        if not failed:
            reason = (
                "All prerequisite requirements conditionally satisfied (with in-progress courses)."
                if in_progress
                else "All prerequisite requirements satisfied."
            )
            return {
                "satisfied": True,
                "missing": [],
                "reason": reason,
                "in_progress": in_progress,
            }
        missing = _dedupe_preserve_order(
            [item for res in failed for item in res["missing"]]
        )
        reasons = "; ".join(res["reason"] for res in failed)
        return {
            "satisfied": False,
            "missing": missing,
            "reason": f"Missing required prerequisites: {reasons}",
            "in_progress": in_progress,
        }

    if node_type == "OR":
        children = node.get("children", [])
        if not children:
            return {
                "satisfied": True,
                "missing": [],
                "reason": "No prerequisites required.",
                "in_progress": [],
            }
        results = [
            _evaluate_node(
                child,
                taken_norm,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
            )
            for child in children
        ]
        # Prefer a completed satisfied branch over an in-progress branch.
        for res in results:
            if res["satisfied"] and not res.get("in_progress"):
                return {
                    "satisfied": True,
                    "missing": [],
                    "reason": f"Satisfied alternative: {res['reason']}",
                    "in_progress": [],
                }
        for res in results:
            if res["satisfied"]:
                return {
                    "satisfied": True,
                    "missing": [],
                    "reason": f"Satisfied alternative: {res['reason']}",
                    "in_progress": res.get("in_progress", []),
                }
        missing = _dedupe_preserve_order(
            [item for res in results for item in res["missing"]]
        )
        in_progress = _dedupe_preserve_order(
            [item for res in results for item in res.get("in_progress", [])]
        )
        reasons = " OR ".join(res["reason"] for res in results)
        return {
            "satisfied": False,
            "missing": missing,
            "reason": f"None of the alternative prerequisites were met: {reasons}",
            "in_progress": in_progress,
        }

    raise ValueError(f"Unknown AST node_type: {node_type!r}")


def evaluate_ast(
    node: dict | None,
    taken: dict[str, str] | None,
    *,
    allow_in_progress: bool = False,
    course_credits: dict[str, float] | None = None,
    default_credits: float = 3.0,
) -> dict:
    """
    Evaluates a prerequisite AST against completed/in-progress courses and grades.
    Returns {"satisfied": bool, "missing": list[str], "reason": str, "in_progress": list[str]}.
    """
    taken_norm = _normalize_taken(taken)
    credits_norm = (
        {
            re.sub(r"\s+", " ", str(k).strip()).upper(): float(v)
            for k, v in course_credits.items()
        }
        if course_credits
        else None
    )
    return _evaluate_node(
        node,
        taken_norm,
        allow_in_progress=allow_in_progress,
        course_credits=credits_norm,
        default_credits=default_credits,
    )
