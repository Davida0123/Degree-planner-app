import copy
import itertools
import json
from pathlib import Path
import re

NON_DEPT_WORDS = frozenset({
    "AND", "ANY", "ONE", "TWO", "SIX", "TEN",
    "THE", "FOR", "NOT", "ALL", "NON", "FROM",
    "WITH", "INTO", "BOTH", "EACH", "PLUS", "OVER",
    "THAN", "MUST", "HAVE", "BEEN", "THAT", "THIS",
    "WILL", "ALSO", "ONLY", "MORE", "LESS", "SUCH",
    "NONE", "OPEN", "CORE", "ARTS", "FINE", "YEAR",
    "TERM", "FALL", "PASS", "FAIL", "HIGH",
})
DEPT_TOKEN_PATTERN = r"(?!(?:" + "|".join(sorted(NON_DEPT_WORDS)) + r")\b)[A-Z]{3,4}"
COURSE_CODE_PATTERN = rf"{DEPT_TOKEN_PATTERN}\s+\d{{3}}(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b)"
COURSE_CODE_RE = re.compile(
    rf"\b({DEPT_TOKEN_PATTERN})\s+(\d{{3}})(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b)"
)
GRADE_TOKEN_PATTERN = r"(?:CR|[A-C][+-]?|D\+?)"
GRADE_CAPTURE_PATTERN = r"(CR|[A-C][+-]?|D\+?)"
GRADE_TAG_RE = re.compile(rf"__GRADE_{GRADE_CAPTURE_PATTERN}__")
_SYN_PAREN_MARK = "\ue000"
TOP_LEVEL_OR_RE = r"\bor\b(?!\s+(?:better|higher|above|greater)\b)"
AT_LEAST_N_COUNT_PATTERN = (
    r"(?:zero|two|three|four|five|six|seven|eight|nine|ten"
    r"|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
    r"|twenty|thirty|forty-five|sixty|0|[2-9]|\d{2,})"
)
AT_LEAST_N_PAREN_START_RE = re.compile(
    rf"^\s*at\s+least\s+({AT_LEAST_N_COUNT_PATTERN})\s+of\s*\(",
    re.IGNORECASE,
)
EXCLUSION_COURSE_LIST_RE = re.compile(
    rf"^\s*{COURSE_CODE_PATTERN}"
    rf"(?:\s*(?:,\s*(?i:and|or)\b|,|/|\b(?i:and|or)\b)\s*{COURSE_CODE_PATTERN})*\s*\.?\s*$"
)
EXCLUSION_KEYWORD_PATTERN = r"(?:not\s+including|excluding|except(?:\s+for)?|other\s+than)"
EXCLUSION_START_RE = re.compile(rf"\b{EXCLUSION_KEYWORD_PATTERN}\b", re.IGNORECASE)
PAREN_EXCLUSION_START_RE = re.compile(
    rf"^\(\s*{EXCLUSION_KEYWORD_PATTERN}\b", re.IGNORECASE
)
PAREN_EXCL_OPEN_RE = re.compile(
    rf",?\s*\(\s*{EXCLUSION_KEYWORD_PATTERN}\b", re.IGNORECASE
)
UNPAREN_EXCL_RE = re.compile(
    rf",?\s*\b{EXCLUSION_KEYWORD_PATTERN}\s+((?:[^.;)]|\.(?=\d))+)", re.IGNORECASE
)


def _is_sentence_period(text: str, idx: int) -> bool:
    """Return True if `text[idx]` is a sentence-ending period (not a decimal point like 3.0 or .5)."""
    if idx < 0 or idx >= len(text) or text[idx] != ".":
        return False
    if idx + 1 < len(text) and text[idx + 1].isdigit():
        return False
    return True


def _normalize_exclusion_inner(inner: str) -> str:
    """Unwrap slash-expanded '(C1 or C2)' course groups inside exclusion lists."""
    updated = inner.replace(_SYN_PAREN_MARK, "")
    while True:
        next_updated = re.sub(
            r"\(([^()]+)\)",
            lambda m: m.group(1).strip()
            if EXCLUSION_COURSE_LIST_RE.fullmatch(m.group(1).strip())
            else m.group(0),
            updated,
        )
        if next_updated == updated:
            return updated
        updated = next_updated


OMITTED_COURSE_NUM_PATTERN = (
    r"\d{3}(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b|\s+(?i:credits?\b))"
)
OMITTED_COURSE_NUM_RE = re.compile(rf"^{OMITTED_COURSE_NUM_PATTERN}")
EXCLUSION_PRE_EXPAND_LIST_RE = re.compile(
    rf"^\s*{COURSE_CODE_PATTERN}"
    rf"(?:\s*(?:,\s*(?i:and|or)\b|,|/|\b(?i:and|or)\b)\s*(?:{COURSE_CODE_PATTERN}|{OMITTED_COURSE_NUM_PATTERN}))*\s*\.?\s*$"
)


def _is_valid_pre_expand_exclusion_list(text: str) -> bool:
    updated = text
    while True:
        next_updated = re.sub(
            r"\(([^()]+)\)",
            lambda m: m.group(1).strip()
            if EXCLUSION_PRE_EXPAND_LIST_RE.fullmatch(m.group(1).strip())
            else m.group(0),
            updated,
        )
        if next_updated == updated:
            return bool(EXCLUSION_PRE_EXPAND_LIST_RE.fullmatch(updated))
        updated = next_updated


def _is_valid_exclusion_course_list(text: str) -> bool:
    return bool(EXCLUSION_COURSE_LIST_RE.fullmatch(_normalize_exclusion_inner(text)))
STANDALONE_PREREQ_START_RE = re.compile(
    r"^(?:(?:a|an|any|one|two|three|four|five|six|\d+(?:\.\d+)?)\s+(?:[1-9]00\b|credits?\b)"
    r"|completion\s+of\b|(?:a\s+)?minimum\s+(?:grades?(?:\s+of)?|of)\b"
    r"|(?:a\s+)?grades?\s+of\b|(?:a\s+)?credit\s+in\b|(?:one|any|either)\s+of\b|at\s+least\s+)",
    re.IGNORECASE,
)


def _normalize_dashes(text: str) -> str:
    return (
        text.replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2212", "-")
        .replace("\u00ad", "")
    )


# Case-insensitive keywords, case-sensitive grade letter [A-C][+-]? / D+? or CR so lowercase "a" is never a grade.
LEADING_GRADE_FULL_RE = re.compile(
    r"^(?:[Aa]\s+)?"
    r"(?:[Mm][Ii][Nn][Ii][Mm][Uu][Mm]\s+[Gg][Rr][Aa][Dd][Ee][Ss]?(?:\s+[Oo][Ff])?"
    r"|[Gg][Rr][Aa][Dd][Ee][Ss]?\s+[Oo][Ff]\s+[Aa][Tt]\s+[Ll][Ee][Aa][Ss][Tt]"
    r"|[Gg][Rr][Aa][Dd][Ee][Ss]?(?:\s+[Oo][Ff])?"
    r"|[Aa][Tt]\s+[Ll][Ee][Aa][Ss][Tt](?:\s+[Aa])?"
    r"|[Mm][Ii][Nn][Ii][Mm][Uu][Mm]\s+[Oo][Ff](?:\s+[Aa])?"
    r"|[Mm][Ii][Nn][Ii][Mm][Uu][Mm])\s+"
    + GRADE_CAPTURE_PATTERN
    + r"(?:\s+(?i:or\s+(?:better|higher|above|greater)))?"
    + r"\s+(?:[Ii][Nn]|[Ff][Oo][Rr])\s+"
)
LEADING_GRADE_SHORT_RE = re.compile(
    r"^(?:[Aa]\s+)?"
    + GRADE_CAPTURE_PATTERN
    + r"(?:\s+(?i:or\s+(?:better|higher|above|greater)))?"
    + r"\s+(?:[Ii][Nn]|[Ff][Oo][Rr])\s+"
)
_SPACED_SIGN_GRADE = r"(?:[A-Za-z][+-]{1,2}|[A-F]\s+[+-]{1,2})"
_WORD_SIGN_GRADE = r"[A-F](?:\s*-\s*|\s+)(?i:plus|minus)"
_PCT_GRADE = r"\d+(?:\.\d+)?(?:\s*%|\s+(?i:percent|per\s+cent))"
_GPA_GRADE = r"\d+(?:\.\d+)?\s+(?i:gpa|cgpa)"
_NUM_GRADE = r"\d+(?:\.\d+)?"
_PAREN_QUAL = r"(?:\s*\([^()]{1,30}\))?"
_POST_GRADE_WORD = r"(?i:plus|minimum|min|average|avg|overall|final|passing|standing|grade|score)"
_POST_GRADE_QUAL = rf"(?:\s+{_POST_GRADE_WORD}){{0,2}}"
_UNPARSED_GRADE_COMP = (
    r"(?i:or\s+(?:better|higher|above|greater|equivalent|more|passing|comparable)"
    r"(?:\s+(?:grade|standing|score|mark))?)"
)
_UNPARSED_GRADE_TAIL = (
    rf"(?:{_POST_GRADE_QUAL}{_PAREN_QUAL}"
    rf"(?:\s+{_UNPARSED_GRADE_COMP}{_PAREN_QUAL}){{0,2}}{_POST_GRADE_QUAL}{_PAREN_QUAL})"
)
_TIER1_GRADE_TOK = (
    r"(?:\([^()]{1,30}\)|(?!\b(?i:in|for|credits?|courses?|level)\b)[^\s;,()]+)"
)
_UNPARSED_GRADE_CORE = (
    rf"(?:(?:(?i:a)\s+)?(?:(?i:minimum\s+(?:grades?|gpa|cgpa|average|score)(?:\s+of)?|(?:grades?|gpa|cgpa|average|score)\s+of\s+at\s+least|(?:grades?|gpa|cgpa|average|score)(?:\s+of)?))\s+"
    rf"{_TIER1_GRADE_TOK}(?:\s+{_TIER1_GRADE_TOK}){{0,7}}"
    rf"|(?:(?i:a)\s+)?(?:(?i:at\s+least(?:\s+a)?|minimum(?:\s+of(?:\s+a)?)?))\s+"
    rf"(?:{_SPACED_SIGN_GRADE}|{_WORD_SIGN_GRADE}|{_PCT_GRADE}|{_GPA_GRADE}|{_NUM_GRADE}|(?:CR|[A-F][+-]?)){_UNPARSED_GRADE_TAIL}"
    rf"|(?:(?i:a)\s+)?(?:{_SPACED_SIGN_GRADE}|{_WORD_SIGN_GRADE}|{_PCT_GRADE}|{_GPA_GRADE}|(?:CR|[A-F][+-]?)){_UNPARSED_GRADE_TAIL})"
    r"\s+(?i:in|for)\s+"
)
UNPARSED_LEADING_GRADE_RE = re.compile(rf"^{_UNPARSED_GRADE_CORE}")
LEADING_GRADE_ANY_RE = re.compile(rf"\b{_UNPARSED_GRADE_CORE}")
LEADING_CREDIT_IN_RE = re.compile(
    r"^(?:[Aa]\s+)?[Cc][Rr][Ee][Dd][Ii][Tt]\s+[Ii][Nn]\s+"
)
TRAILING_GRADE_RE = re.compile(
    rf"\b({COURSE_CODE_PATTERN})\b\s+"
    r"(?:(?i:with\s+(?:a\s+)?(?:minimum\s+)?grade\s+of\s+)"
    r"|(?i:with\s+(?:a\s+)?))"
    + GRADE_CAPTURE_PATTERN
    + r"(?:\s+(?i:or\s+(?:better|higher|above|greater)))?"
    r"(?=\s|$|[),;.])"
)
EDITORIAL_NOTE_START_RE = re.compile(r"\(\s*Note\s*:", re.IGNORECASE)
QUANTIFIER_RE = re.compile(
    r"\b(?:one\s+of|any\s+of|either\s+of|either)\b(?:\s+the\s+following(?:\s+courses)?\s*[:;]?)?\s*",
    re.IGNORECASE,
)
WORD_TO_INT = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty-five": 45,
    "sixty": 60,
}
ADVISORY_SEMI_RE = re.compile(
    r";\s*[^;]*(?:strongly\s+recommended|recommended\s+background|will\s+be\s+given\s+preference|may\s+specify[^;]*recommended)[^;]*\.?$",
    re.IGNORECASE,
)
AT_LEAST_N_PREFIX_RE = re.compile(
    rf"\b(?:at\s+least\s+)?(?:any\s+)?({AT_LEAST_N_COUNT_PATTERN})\s+"
    rf"(?:of|from|courses?\s+(?:from|(?:of|in)(?!\s+(?-i:{DEPT_TOKEN_PATTERN})\b(?!\s+\d{{3}}))))"
    r"(?!\s+(?:which|those|these|their|its)\b)"
    r"(?:\s+the\s+following(?:\s+courses)?)?\s*[:;]?\s*",
    re.IGNORECASE,
)
LEVEL_HINT_RE = re.compile(
    rf"\b(?:[1-9]00(?:(?:\s*-\s*|/)[1-9]00)*\s*-?\s*(?i:level)"
    rf"|(?i:any)\s+(?:{DEPT_TOKEN_PATTERN}(?:/{DEPT_TOKEN_PATTERN})*\s+)?(?i:courses?))\b"
)
CREDIT_HINT_RE = re.compile(r"\bcredits?\b", re.IGNORECASE)


def _strip_editorial_notes(text: str) -> str:
    """Remove balanced parenthesized '(Note: ...)' spans, including nested parens."""
    result = text
    search_from = 0
    while True:
        match = EDITORIAL_NOTE_START_RE.search(result, search_from)
        if not match:
            break
        start = match.start()
        depth = 0
        end = -1
        for idx in range(start, len(result)):
            ch = result[idx]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = idx + 1
                    break
        if end == -1:
            search_from = start + 1
            continue
        before = result[:start].rstrip()
        after = result[end:].lstrip()
        if not after:
            result = before
        elif after[0] in ".,;:)":
            result = before + after
        elif before and before[-1] != "(":
            result = before + " " + after
        else:
            result = before + after
        search_from = len(before)
    return result


def _has_parseable_rule(text: str) -> bool:
    return (
        _has_course_code(text)
        or bool(LEVEL_HINT_RE.search(text))
        or bool(CREDIT_HINT_RE.search(text))
        or bool(AT_LEAST_N_PAREN_START_RE.match(text))
    )


def _has_course_code(text: str) -> bool:
    return bool(COURSE_CODE_RE.search(text))


def _strip_grade_tags(text: str) -> str:
    return GRADE_TAG_RE.sub("", text).replace(_SYN_PAREN_MARK, "").strip()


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
    while True:
        cand = cleaned[1:] if cleaned.startswith(_SYN_PAREN_MARK) else cleaned
        if not (len(cand) >= 2 and cand.startswith("(") and cand.endswith(")")):
            break
        depth = 0
        encloses_all = True
        for idx, ch in enumerate(cand):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < len(cand) - 1:
                    encloses_all = False
                    break
        if encloses_all and depth == 0:
            cleaned = cand[1:-1].strip()
        else:
            break
    return cleaned


def _has_upcoming_semi_or(
    text: str, start_semi: int, *, prefix_has_rule: bool = False
) -> bool:
    """Return True if semicolon segments around `start_semi` form a list ending in '; or'."""
    k = start_semi + 1
    rel_depth = 0
    seg_start = k
    segments: list[str] = []
    while k < len(text):
        ch = text[k]
        if ch == "(":
            rel_depth += 1
        elif ch == ")":
            if rel_depth == 0:
                break
            rel_depth -= 1
        elif rel_depth == 0:
            if _is_sentence_period(text, k):
                break
            if ch == ";":
                segments.append(text[seg_start:k].strip())
                if re.match(r"^\s*and\b", text[k + 1:], re.IGNORECASE):
                    seg_start = k
                    break
                seg_start = k + 1
        k += 1
    if seg_start < k:
        tail = text[seg_start:k].strip()
        if tail:
            segments.append(tail)
    first_or = next(
        (idx for idx, seg in enumerate(segments) if re.match(r"^\s*or\b", seg, re.IGNORECASE)),
        None,
    )
    if first_or is None:
        return False
    return prefix_has_rule or any(
        _has_parseable_rule(seg) for seg in segments[: first_or + 1]
    )


def _group_quantifiers(text: str, *, mark_synthetic: bool = False) -> str:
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
        in_semi_list = False
        seen_semi_or = False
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
                    after_semi = text[j + 1:].lstrip()
                    if re.match(r"^and\b", after_semi, re.IGNORECASE):
                        span_end = j
                        break
                    if in_semi_list:
                        if re.match(r"^or\b", after_semi, re.IGNORECASE):
                            seen_semi_or = True
                            j += 1
                            continue
                        if seen_semi_or:
                            span_end = j
                            break
                        j += 1
                        continue
                    if len(split_at_top_level(text[match.end():j], TOP_LEVEL_OR_RE)) > 1:
                        span_end = j
                        break
                    if _has_upcoming_semi_or(
                        text, j, prefix_has_rule=_has_parseable_rule(text[match.end():j])
                    ):
                        in_semi_list = True
                        if re.match(r"^or\b", after_semi, re.IGNORECASE):
                            seen_semi_or = True
                        j += 1
                        continue
                    span_end = j
                    break
                if ch == ",":
                    after_comma = text[j + 1:].lstrip()
                    if (
                        PAREN_EXCLUSION_START_RE.match(after_comma)
                        or EXCLUSION_START_RE.match(after_comma)
                    ):
                        j += 1
                        continue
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

        inner = _group_quantifiers(trimmed_span, mark_synthetic=mark_synthetic)
        has_top_or = len(split_at_top_level(inner, TOP_LEVEL_OR_RE)) > 1
        if has_top_or and (
            _has_parseable_rule(inner)
            or "(" in inner
            or "__DECLINED_AT_LEAST_" in inner
        ):
            inner_unwrapped = _strip_outer_parens(inner)
            grouped = (
                f"{_SYN_PAREN_MARK}({inner_unwrapped})"
                if mark_synthetic
                else f"({inner_unwrapped})"
            )
            out.append(f"{grouped}{trailing_period}{trailing_ws}")
            i = span_end
        else:
            out.append(text[i:match.end()])
            i = match.end()

    return "".join(out)


_LEVEL_CHAIN_FOLLOW_PATTERN = (
    r"(?:(?:\s*[/-]\s*[1-9]00)*\s*-?\s*(?i:level)\b"
    r"|\s*-?(?:\s*(?:,\s*(?i:and|or)\b|,|\b(?i:and|or)\b)\s*[1-9]00)+\s*(?:[/-]\s*[1-9]00)*\s*-?\s*(?i:level)\b"
    r"|\s+(?i:credits?\b))"
)


def _normalize_prereq_with_metadata(
    raw_txt: str, *, mark_synthetic: bool = False
) -> str:
    """
    Preprocessor that normalizes passed prerequisite string, optionally prefixing
    synthetic parenthesized groups added by slash expansion or quantifier grouping.
    """
    if raw_txt is None:
        return "N/A"

    text = _normalize_dashes(raw_txt)
    text = re.sub(r"\s+", " ", text).strip()
    if not text or text.lower() == "n/a":
        return "N/A"

    # Normalize symmetric 'and/or' to 'or' before exclusion/chain/comma processing.
    text = re.sub(r"\band\s*/\s*or\b", "or", text, flags=re.IGNORECASE)

    # 0. Wrap unparenthesized exclusion clauses before chain/slash expansion so slashes
    # and omitted-department 'and <num>' stay inside the exclusion.
    text = _protect_exclusions(text)

    # 1. Forward-fill omitted department prefixes (e.g., "CMPT 101, 103, or 200", "MATH 114 / 115")
    dept_chain_pattern = (
        rf"\b({DEPT_TOKEN_PATTERN})\s+(\d{{3}})(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b)"
        rf"((?:\s*(?:,\s*(?i:and|or)\b|,|/|\b(?i:and|or)\b)\s*\b\d{{3}}(?![A-Za-z0-9]|{_LEVEL_CHAIN_FOLLOW_PATTERN}))+)"
    )

    def expand_chain(match: re.Match) -> str:
        dept = match.group(1)
        first_num = match.group(2)
        rest = match.group(3)
        expanded_rest = re.sub(
            rf"\b(\d{{3}})(?![A-Za-z0-9]|{_LEVEL_CHAIN_FOLLOW_PATTERN})",
            rf"{dept} \1",
            rest,
        )
        return f"{dept} {first_num}{expanded_rest}"

    text = re.sub(dept_chain_pattern, expand_chain, text)

    # 3. Standardize Oxford commas and clean punctuation
    text = re.sub(r"\s*,\s*or\b", " or", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*,\s*and\b", " and", text, flags=re.IGNORECASE)

    # 4. Handle serial OR lists: "CMPT 101, CMPT 103 or CMPT 200" -> "CMPT 101 or CMPT 103 or CMPT 200"
    serial_or_pattern = (
        rf"(\b{COURSE_CODE_PATTERN}\b)\s*,\s*"
        rf"(?=\b{COURSE_CODE_PATTERN}\b\s+(?i:or)\s+"
        rf"(?:(?:{GRADE_TOKEN_PATTERN}\s+)?(?i:in)\s+)?\b{COURSE_CODE_PATTERN}\b)"
    )
    while re.search(serial_or_pattern, text):
        text = re.sub(serial_or_pattern, r"\1 or ", text)

    # 5c. Group N-of-M course lists BEFORE slash expansion and quantifier grouping so
    # synthetic slash parens never fool the leading-'(' check and 'one of ... two of ...' stays intact.
    text, declined_placeholders = _group_at_least_n_with_protection(text)

    # 2. Standardize slashes between course codes into grouped OR expressions
    slash_chain_pattern = (
        rf"\b({COURSE_CODE_PATTERN})\b(?:\s*/\s*\b({COURSE_CODE_PATTERN})\b)+"
    )

    def expand_slashes(match: re.Match) -> str:
        courses = [
            re.sub(r"\s+", " ", c.strip()).upper()
            for c in match.group(0).split("/")
        ]
        grouped = "(" + " or ".join(courses) + ")"
        before = text[: match.start()].rstrip()
        after = text[match.end() :].lstrip()
        if mark_synthetic and not (before.endswith("(") and after.startswith(")")):
            return f"{_SYN_PAREN_MARK}{grouped}"
        return grouped

    text = re.sub(slash_chain_pattern, expand_slashes, text)

    # 5b. Preserve quantifier grouping ("one of", "any of", "either of", "either")
    text = _group_quantifiers(text, mark_synthetic=mark_synthetic)
    text = re.sub(
        rf"(?i:\bboth)\s+(?={COURSE_CODE_PATTERN}\b|{_SYN_PAREN_MARK}?\()",
        "",
        text,
    )

    # 6. Convert remaining standard commas between courses/groups to 'and' (Implicit AND),
    # keeping trailing parenthesized exclusions attached to the preceding expression.
    text = re.sub(
        rf"(\b{COURSE_CODE_PATTERN}|\))\s*,\s*(?=\b{COURSE_CODE_PATTERN}|{_SYN_PAREN_MARK}?\((?!\s*(?i:{EXCLUSION_KEYWORD_PATTERN})\b)|(?i:at\s+least\s+{AT_LEAST_N_COUNT_PATTERN}\s+of\s*\()|__DECLINED_AT_LEAST_\d+__)",
        r"\1 and ",
        text,
    )

    for token, replacement in declined_placeholders:
        text = text.replace(token, replacement)

    # 7. Clean up extra spaces
    text = re.sub(r"\s+", " ", text).strip()

    return text


def normalize_prereq_str(raw_txt: str) -> str:
    """
    Preprocessor that normalizes passed prerequisite string to enhance reading and sorting of data.
    """
    return _normalize_prereq_with_metadata(raw_txt, mark_synthetic=False)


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
        rf"\b({COURSE_CODE_PATTERN})(?!__GRADE_)",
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
    match = re.fullmatch(
        rf"({COURSE_CODE_PATTERN})__GRADE_{GRADE_CAPTURE_PATTERN}__", candidate
    )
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
    cleaned = expr.strip()
    patterns = [
        rf"^(?i:in|for)\s+(?:(?i:any)\s+)?(?={_SYN_PAREN_MARK}?\(|{COURSE_CODE_PATTERN}|(?i:at\s+least\s+{AT_LEAST_N_COUNT_PATTERN}\s+of\s*\())",
        rf"^(?i:in|for)\s+(?=(?:(?i:a|an|any|one|two|three|four|five|six|nine|twelve|fifteen|eighteen|twenty|thirty|forty-five|sixty)|\d+(?:\.\d+)?)\s*(?:[1-9]00(?:(?:\s*-\s*|/)[1-9]00)*\s*[-]?\s*(?i:level)|(?i:credits?\b)|(?i:a|an|any)\s|\s*{DEPT_TOKEN_PATTERN}(?:/{DEPT_TOKEN_PATTERN})*\s+(?i:courses?)))",
        r"^(?i:each\s+of|all\s+of|the\s+following(?:\s+courses)?\s*[:;])\s*",
        rf"^(?i:at\s+least)\s+(?={_SYN_PAREN_MARK}?\()",
    ]
    changed = True
    while changed:
        changed = False
        for pat in patterns:
            updated = re.sub(pat, "", cleaned).strip()
            if updated != cleaned:
                cleaned = updated
                changed = True
    return cleaned


def _unwrap_expr(expr: str) -> str:
    cleaned = expr.strip()
    if cleaned.endswith(").") and _has_parseable_rule(cleaned):
        cleaned = cleaned[:-1].strip()
    return _strip_outer_parens(cleaned)


LEVEL_CHAIN_RE = re.compile(
    r"\b([1-9]00(?:\s*-\s*[1-9]00)?(?:\s*-?\s*level|-)?"
    r"(?:\s*(?:,\s*|\bor\b\s*)[1-9]00(?:\s*-\s*[1-9]00)?(?:\s*-?\s*level|-)?)*"
    r"\s*(?:,\s*)?\bor\b\s*[1-9]00(?:\s*-\s*[1-9]00)?\s*-?\s*level)\b",
    re.IGNORECASE,
)


def _protect_level_ranges(text: str) -> str:
    """Collapse 2+ level 'or' chains into range ('200-400 level') or slash ('100/300-level') tokens."""
    out: list[str] = []
    pos = 0
    while True:
        match = LEVEL_CHAIN_RE.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        if re.search(rf"\b{DEPT_TOKEN_PATTERN}\s+$", text[:match.start()]):
            # Skip only the 3-digit course number so any trailing level chain is still processed.
            out.append(text[pos:match.start() + 3])
            pos = match.start() + 3
            continue

        out.append(text[pos:match.start()])
        vals: list[int] = []
        reversed_range = False
        for tok in re.finditer(r"([1-9]00)(?:\s*-\s*([1-9]00))?", match.group(1)):
            lo = int(tok.group(1))
            if tok.group(2):
                hi = int(tok.group(2))
                if lo > hi:
                    reversed_range = True
                    break
                vals.extend(range(lo, hi + 1, 100))
            else:
                vals.append(lo)

        if reversed_range:
            out.append(match.group(0))
        else:
            sorted_unique = sorted(set(vals))
            if len(sorted_unique) < 2:
                out.append(match.group(0))
            elif all(
                sorted_unique[k + 1] == sorted_unique[k] + 100
                for k in range(len(sorted_unique) - 1)
            ):
                out.append(f"{sorted_unique[0]}-{sorted_unique[-1]} level")
            else:
                out.append(f"{'/'.join(str(n) for n in sorted_unique)}-level")
        pos = match.end()

    return "".join(out)


def _protect_dept_lists(text: str) -> str:
    """Join multi-department lists in level/credit phrases with '/' so 'or'/'and' do not split them."""
    level_unit = r"[1-9]00(?:(?:\s*-\s*|/)[1-9]00)*\s*-?\s*(?i:level)(?:\s+(?i:or\s+(?:higher|above)))?"
    dept_list_re = re.compile(
        rf"\b("
        rf"(?i:any|a|an|one|two|three|four|five|six|\d+)(?:\s+{level_unit})?(?:\s+(?i:courses?\s+(?:in|of)))?"
        rf"|{level_unit}(?:\s+(?i:courses?\s+(?:in|of)))?"
        rf"|(?:\d+(?:\.\d+)?|(?i:one|two|three|four|five|six|nine|twelve|fifteen|eighteen|twenty|thirty|forty-five|sixty))"
        rf"\s+(?i:credits?\s+(?:of|in))(?:\s+(?i:any(?:\s+combination\s+of)?|university))?(?:\s+{level_unit})?"
        rf")\s+"
        rf"({DEPT_TOKEN_PATTERN}(?!\s*\d{{3}})(?:\s*(?:,\s*(?i:or|and)\b|,|/|\b(?i:or|and)\b)\s*{DEPT_TOKEN_PATTERN}(?!\s*\d{{3}}))+)"
        rf"(?=\s+(?i:courses?|coursework|{EXCLUSION_KEYWORD_PATTERN}|and|or)\b|\s*[.,;)(]|\s*$)"
    )

    def _join_depts(match: re.Match) -> str:
        prefix = match.group(1)
        depts = re.findall(rf"\b{DEPT_TOKEN_PATTERN}\b", match.group(2))
        return f"{prefix} {'/'.join(depts)}"

    return dept_list_re.sub(_join_depts, text)


def _is_same_dept_course_start(so_far: str, after: str) -> bool:
    matches = COURSE_CODE_RE.findall(so_far)
    if not matches:
        return False
    last_dept = matches[-1][0]
    m = re.match(
        rf"^({DEPT_TOKEN_PATTERN})\s+\d{{3}}(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b)",
        after,
    )
    return bool(m and m.group(1) == last_dept)


def _scan_exclusion_prefix_depts(fragment: str) -> set[str] | None:
    cleaned = fragment.strip().rstrip(",").strip()
    if not cleaned:
        return set()
    unwrapped = _strip_outer_parens(cleaned)
    if unwrapped != cleaned:
        return _scan_exclusion_prefix_depts(unwrapped)
    norm = _protect_level_ranges(cleaned)
    standalone_comma_re = (
        r",\s*(?=\d+(?:\.\d+)?\s+credits?\b"
        r"|(?:a|an|any|one|two|three|four|five|six)\s+(?:[1-9]00\b|credits?\b))"
    )
    for delim in (r";", TOP_LEVEL_OR_RE, r"\band\b", standalone_comma_re):
        parts = split_at_top_level(norm, delim)
        if len(parts) > 1:
            all_depts: set[str] = set()
            for part in parts:
                part_res = _scan_exclusion_prefix_depts(part)
                if part_res is None:
                    return None
                all_depts.update(part_res)
            return all_depts
    open_idx = norm.find("(")
    if open_idx != -1:
        depth = 0
        close_idx = -1
        for idx in range(open_idx, len(norm)):
            ch = norm[idx]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    close_idx = idx
                    break
        if close_idx != -1:
            outside = (norm[:open_idx] + " " + norm[close_idx + 1 :]).strip()
            if PAREN_EXCLUSION_START_RE.match(norm[open_idx : close_idx + 1]):
                return _scan_exclusion_prefix_depts(outside)
            res_in = _scan_exclusion_prefix_depts(norm[open_idx + 1 : close_idx])
            if res_in is None:
                return None
            res_out = _scan_exclusion_prefix_depts(outside)
            if res_out is None:
                return None
            return res_in | res_out
    seg_depts = set(re.findall(rf"\b({DEPT_TOKEN_PATTERN})\b(?!\s+\d{{3}})", norm))
    if not seg_depts and (LEVEL_HINT_RE.search(norm) or CREDIT_HINT_RE.search(norm)):
        return None
    return seg_depts


def _extract_exclusion_target_depts(text: str, excl_start: int) -> set[str] | None:
    """Return target dept codes before an exclusion, None if any-dept wildcard, or empty set."""
    depth = 0
    clause_start = 0
    for idx in range(excl_start - 1, -1, -1):
        ch = text[idx]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth > 0:
                depth -= 1
            else:
                clause_start = idx + 1
                break
        elif depth == 0 and _is_sentence_period(text, idx):
            clause_start = idx + 1
            break
    return _scan_exclusion_prefix_depts(text[clause_start:excl_start])


def _is_excluded_paren_group_start(
    so_far: str, after: str, target_depts: set[str] | None
) -> bool:
    if not after.startswith("("):
        return False
    depth = 0
    close_idx = -1
    for idx, ch in enumerate(after):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_idx = idx
                break
    if close_idx == -1:
        return False
    inner = after[1:close_idx].strip()
    if not _is_valid_pre_expand_exclusion_list(inner):
        return False
    codes = COURSE_CODE_RE.findall(inner)
    if not codes:
        return False
    return all(
        target_depts is None
        or dept in target_depts
        or _is_same_dept_course_start(so_far, f"{dept} 100")
        for dept, _ in codes
    )


def _is_excluded_dept_course_start(
    so_far: str, after: str, target_depts: set[str] | None
) -> bool:
    m = re.match(
        rf"^({DEPT_TOKEN_PATTERN})\s+\d{{3}}(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b)",
        after,
    )
    return bool(
        m
        and (
            target_depts is None
            or m.group(1) in target_depts
            or _is_same_dept_course_start(so_far, after)
        )
    )


def _protect_exclusions(text: str) -> str:
    """Wrap unparenthesized exclusion clauses in parentheses before quantifier/comma processing."""
    out: list[str] = []
    i = 0
    while i < len(text):
        match = EXCLUSION_START_RE.search(text, i)
        if not match:
            out.append(text[i:])
            break
        start = match.start()
        if re.search(r"\(\s*$", text[:start]):
            out.append(text[i:match.end()])
            i = match.end()
            continue

        out.append(text[i:start])
        kw = match.group(0)
        target_depts = _extract_exclusion_target_depts(text, start)
        j = match.end()
        rel_depth = 0
        seen_list_conj = False
        seen_paren_group = False
        seen_slash = False
        inner_paren_start = -1
        span_end = len(text)
        while j < len(text):
            ch = text[j]
            if ch == "(":
                if rel_depth == 0:
                    inner_paren_start = j
                rel_depth += 1
                j += 1
            elif ch == ")":
                if rel_depth == 0:
                    span_end = j
                    break
                rel_depth -= 1
                if rel_depth == 0 and inner_paren_start != -1:
                    if _is_valid_pre_expand_exclusion_list(text[match.end():j + 1].strip()):
                        seen_paren_group = True
                    inner_paren_start = -1
                j += 1
            elif rel_depth == 0:
                if ch == ";" or _is_sentence_period(text, j):
                    span_end = j
                    break
                if ch == "/":
                    if _is_valid_pre_expand_exclusion_list(text[match.end():j].strip()):
                        seen_slash = True
                    j += 1
                    continue
                if ch == ",":
                    so_far = text[match.end():j].strip()
                    after_comma = text[j + 1:].lstrip()
                    and_after_comma = re.match(r"^and\b\s*", after_comma, re.IGNORECASE)
                    if and_after_comma:
                        if not _is_valid_pre_expand_exclusion_list(so_far):
                            j += 1
                            continue
                        after_and = after_comma[and_after_comma.end():]
                        if OMITTED_COURSE_NUM_RE.match(after_and) or (
                            not seen_list_conj
                            and (
                                _is_excluded_dept_course_start(
                                    so_far, after_and, target_depts
                                )
                                or _is_excluded_paren_group_start(
                                    so_far, after_and, target_depts
                                )
                            )
                        ):
                            j += 1
                            continue
                        span_end = j
                        break
                    or_after_comma = re.match(r"^or\b\s*", after_comma, re.IGNORECASE)
                    if or_after_comma:
                        after_or = after_comma[or_after_comma.end():]
                        if _is_valid_pre_expand_exclusion_list(so_far) and (
                            STANDALONE_PREREQ_START_RE.match(after_or)
                            or (
                                after_or.startswith("(")
                                and (target_depts is None or bool(target_depts))
                                and not _is_excluded_paren_group_start(
                                    so_far, after_or, target_depts
                                )
                            )
                            or AT_LEAST_N_PREFIX_RE.match(after_or)
                            or QUANTIFIER_RE.match(after_or)
                            or (
                                re.match(rf"^{COURSE_CODE_PATTERN}", after_or)
                                and (
                                    seen_list_conj
                                    or (
                                        bool(target_depts)
                                        and not _is_excluded_dept_course_start(
                                            so_far, after_or, target_depts
                                        )
                                    )
                                )
                            )
                        ):
                            span_end = j
                            break
                        j += 1
                        continue
                    if _is_valid_pre_expand_exclusion_list(so_far) and (
                        after_comma.startswith("(")
                        or AT_LEAST_N_PREFIX_RE.match(after_comma)
                        or QUANTIFIER_RE.match(after_comma)
                        or STANDALONE_PREREQ_START_RE.match(after_comma)
                        or (
                            re.match(rf"^{COURSE_CODE_PATTERN}", after_comma)
                            and (
                                seen_list_conj
                                or seen_paren_group
                                or (
                                    seen_slash
                                    and target_depts is None
                                    and not _is_same_dept_course_start(
                                        so_far, after_comma
                                    )
                                )
                                or (
                                    bool(target_depts)
                                    and not _is_excluded_dept_course_start(
                                        so_far, after_comma, target_depts
                                    )
                                )
                            )
                        )
                    ):
                        span_end = j
                        break
                    j += 1
                    continue
                if j == 0 or not text[j - 1].isalnum():
                    and_match = re.match(r"\band\b", text[j:], re.IGNORECASE)
                    if and_match:
                        so_far_clean = text[match.end():j].rstrip().rstrip(",").strip()
                        if not _is_valid_pre_expand_exclusion_list(so_far_clean):
                            j += and_match.end()
                            continue
                        after_and = text[j + and_match.end():].lstrip()
                        if OMITTED_COURSE_NUM_RE.match(after_and) or (
                            not seen_list_conj
                            and (
                                _is_excluded_dept_course_start(
                                    so_far_clean, after_and, target_depts
                                )
                                or _is_excluded_paren_group_start(
                                    so_far_clean, after_and, target_depts
                                )
                            )
                        ):
                            seen_list_conj = True
                            j += and_match.end()
                            continue
                        span_end = j
                        break
                    or_match = re.match(r"\bor\b", text[j:], re.IGNORECASE)
                    if or_match:
                        so_far_clean = text[match.end():j].rstrip().rstrip(",").strip()
                        after_or = text[j + or_match.end():].lstrip()
                        if _is_valid_pre_expand_exclusion_list(so_far_clean) and (
                            STANDALONE_PREREQ_START_RE.match(after_or)
                            or AT_LEAST_N_PREFIX_RE.match(after_or)
                            or QUANTIFIER_RE.match(after_or)
                            or (
                                after_or.startswith("(")
                                and (target_depts is None or bool(target_depts))
                                and not _is_excluded_paren_group_start(
                                    so_far_clean, after_or, target_depts
                                )
                            )
                            or (
                                bool(target_depts)
                                and re.match(rf"^{COURSE_CODE_PATTERN}", after_or)
                                and not _is_excluded_dept_course_start(
                                    so_far_clean, after_or, target_depts
                                )
                            )
                        ):
                            span_end = j
                            break
                        if _is_valid_pre_expand_exclusion_list(so_far_clean):
                            seen_list_conj = True
                        j += or_match.end()
                        continue
                j += 1
            else:
                j += 1

        raw_span = text[match.end():span_end]
        trailing_ws_len = len(raw_span) - len(raw_span.rstrip())
        trailing_ws = raw_span[len(raw_span) - trailing_ws_len:] if trailing_ws_len else ""
        trimmed = raw_span.strip()
        if trimmed:
            out.append(f"({kw} {trimmed}){trailing_ws}")
        else:
            out.append(text[start:span_end])
        i = span_end

    return "".join(out)


def _find_clause_start(text: str, pos: int) -> int:
    """Walk backward from `pos` to the start of the enclosing clause."""
    depth = 0
    idx = pos - 1
    while idx >= 0:
        ch = text[idx]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth > 0:
                depth -= 1
            else:
                res = idx + 1
                while res < pos and text[res].isspace():
                    res += 1
                return res
        elif depth == 0:
            if ch in ";," or _is_sentence_period(text, idx):
                res = idx + 1
                while res < pos and text[res].isspace():
                    res += 1
                return res
            if ch.isalpha() and (idx + 1 >= len(text) or not text[idx + 1].isalnum()):
                w_start = idx
                while w_start > 0 and text[w_start - 1].isalnum():
                    w_start -= 1
                word = text[w_start : idx + 1].lower()
                if word == "and":
                    res = idx + 1
                    while res < pos and text[res].isspace():
                        res += 1
                    return res
                if word == "or" and not re.match(
                    r"^\s*(?:better|higher|above|greater)\b",
                    text[idx + 1 :],
                    re.IGNORECASE,
                ):
                    res = idx + 1
                    while res < pos and text[res].isspace():
                        res += 1
                    return res
                idx = w_start
        idx -= 1
    res = 0
    while res < pos and text[res].isspace():
        res += 1
    return res


def _paren_depth_at(text: str, pos: int) -> int:
    depth = 0
    for ch in text[:pos]:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
    return depth


def _first_top_level_clause(expr: str) -> str:
    first = split_at_top_level(expr, r";")[0]
    first = split_at_top_level(first, TOP_LEVEL_OR_RE)[0]
    first = split_at_top_level(first, r"\band\b")[0]
    return first


def _has_unparsed_leading_grade_clause(expr: str) -> bool:
    if _strip_leading_grade_scope(expr)[0] is not None:
        return False
    if UNPARSED_LEADING_GRADE_RE.match(expr):
        return True
    first_clause = _first_top_level_clause(expr)
    return any(
        _paren_depth_at(first_clause, m.start()) == 0
        for m in LEADING_GRADE_ANY_RE.finditer(first_clause)
    )


def _protect_unparsed_grade_clauses(text: str) -> str:
    """Wrap clauses led by invalid/unparsed grade phrases so RHS options never downgrade to D."""
    out: list[str] = []
    i = 0
    while i < len(text):
        match = LEADING_GRADE_ANY_RE.search(text, i)
        if not match:
            out.append(text[i:])
            break
        start = match.start()
        clause_start = _find_clause_start(text, start)
        if (
            _strip_leading_grade_scope(text[clause_start:])[0] is not None
            or (clause_start >= i and re.search(r"\(\s*$", text[:clause_start]))
        ):
            out.append(text[i:match.end()])
            i = match.end()
            continue

        wrap_start = max(i, clause_start)
        out.append(text[i:wrap_start])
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
                if _is_sentence_period(text, j):
                    span_end = j
                    break
                if ch == ";":
                    after_semi = re.sub(
                        r"^\s*(?:or|and)\b\s*", "", text[j + 1:].lstrip(), flags=re.IGNORECASE
                    )
                    if _strip_leading_grade_scope(after_semi)[0] is not None:
                        span_end = j
                        break
                    j += 1
                    continue
                if j == 0 or not text[j - 1].isalnum():
                    and_match = re.match(r"\band\b", text[j:], re.IGNORECASE)
                    if and_match:
                        after_and = text[j + and_match.end():].lstrip()
                        if _strip_leading_grade_scope(after_and)[0] is not None:
                            span_end = j
                            break
                        j += and_match.end()
                        continue
                    or_match = re.match(TOP_LEVEL_OR_RE, text[j:], re.IGNORECASE)
                    if or_match:
                        after_or = text[j + or_match.end():].lstrip()
                        if _strip_leading_grade_scope(after_or)[0] is not None:
                            span_end = j
                            break
                        j += or_match.end()
                        continue
                j += 1
            else:
                j += 1

        if wrap_start == 0 and (
            span_end == len(text) or text[span_end:].strip() == "."
        ):
            out.append(text[wrap_start:])
            i = len(text)
            continue

        raw_span = text[wrap_start:span_end]
        trailing_ws_len = len(raw_span) - len(raw_span.rstrip())
        trailing_ws = raw_span[len(raw_span) - trailing_ws_len:] if trailing_ws_len else ""
        trimmed = raw_span.strip()
        if trimmed:
            if text[:wrap_start].rstrip().endswith(";") and any(
                re.match(r"^\s*or\b", s, re.IGNORECASE)
                for s in split_at_top_level(trimmed, r";")[1:]
            ):
                out.append(f"or ({trimmed}){trailing_ws}")
            else:
                out.append(f"({trimmed}){trailing_ws}")
        else:
            out.append(raw_span)
        i = span_end

    return "".join(out)


def _has_later_semi_or_in_sentence(text: str, semi_idx: int) -> bool:
    """Return True if a later semicolon segment in the same sentence starts with 'or' (even past '; and')."""
    k = semi_idx + 1
    rel_depth = 0
    seg_start = k
    segments: list[str] = []
    while k < len(text):
        ch = text[k]
        if ch == "(":
            rel_depth += 1
        elif ch == ")":
            if rel_depth == 0:
                break
            rel_depth -= 1
        elif rel_depth == 0:
            if _is_sentence_period(text, k):
                break
            if ch == ";":
                segments.append(text[seg_start:k].strip())
                seg_start = k + 1
        k += 1
    if seg_start < k:
        tail = text[seg_start:k].strip()
        if tail:
            segments.append(tail)
    for idx, seg in enumerate(segments):
        if re.match(r"^or\b", seg, re.IGNORECASE):
            if _has_parseable_rule(seg) or any(
                _has_parseable_rule(prev) for prev in segments[:idx]
            ):
                return True
    return False


def _semi_tail_has_parseable_or(semi_text: str) -> bool:
    """Return True if a tail starting at ';' contains a parseable '; or' alternative."""
    s = semi_text.lstrip()
    if not s.startswith(";"):
        return False
    k = 1
    rel_depth = 0
    seg_start = 1
    segments: list[str] = []
    while k < len(s):
        ch = s[k]
        if ch == "(":
            rel_depth += 1
        elif ch == ")":
            if rel_depth == 0:
                break
            rel_depth -= 1
        elif rel_depth == 0:
            if _is_sentence_period(s, k):
                break
            if ch == ";":
                segments.append(s[seg_start:k].strip())
                if re.match(r"^\s*and\b", s[k + 1:], re.IGNORECASE):
                    seg_start = k
                    break
                seg_start = k + 1
        k += 1
    if seg_start < k:
        tail = s[seg_start:k].strip()
        if tail:
            segments.append(tail)
    for idx, seg in enumerate(segments):
        if re.match(r"^or\b", seg, re.IGNORECASE):
            if _has_parseable_rule(seg) or any(
                _has_parseable_rule(prev) for prev in segments[:idx]
            ):
                return True
    return False


def _comma_tail_continues_list(comma_text: str, *, at_exact_count: bool) -> bool:
    """Return True if a comma after an 'or' inside an N-of-M list introduces another option."""
    s = comma_text.lstrip()
    if not s.startswith(","):
        return False
    k = 1
    rel_depth = 0
    while k < len(s):
        ch = s[k]
        if ch == "(":
            rel_depth += 1
        elif ch == ")":
            if rel_depth == 0:
                break
            rel_depth -= 1
        elif rel_depth == 0 and (ch == ";" or _is_sentence_period(s, k)):
            break
        k += 1
    clause = s[1:k].strip()
    if not clause:
        return False
    or_segs = split_at_top_level(clause, TOP_LEVEL_OR_RE)
    if len(or_segs) > 1 and any(_has_parseable_rule(seg) for seg in or_segs[1:]):
        return True
    if at_exact_count and (clause.startswith("(") or _has_parseable_rule(clause)):
        return True
    return False


def _is_declined_at_least_n(expr: str) -> bool:
    if not AT_LEAST_N_PREFIX_RE.match(expr):
        return False
    paren_match = AT_LEAST_N_PAREN_START_RE.match(expr)
    if not paren_match:
        return True
    open_idx = paren_match.end() - 1
    depth = 0
    close_idx = -1
    for idx in range(open_idx, len(expr)):
        ch = expr[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_idx = idx
                break
    if close_idx == -1:
        return True
    after = expr[close_idx + 1:].strip()
    if not after or after == "." or re.match(r"^(?:and\b|;\s*and\b)", after, re.IGNORECASE):
        return False
    if re.match(r"^;\s*or\b", after, re.IGNORECASE) and not _semi_tail_has_parseable_or(after):
        return False
    return True


def _group_at_least_n_with_protection(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Normalize N-of-M course lists into 'at least N of (C1 or C2 or ...)', protecting declined ones."""
    out = []
    placeholders: list[tuple[str, str]] = []
    i = 0
    item_re = re.compile(rf"^(?:{GRADE_TOKEN_PATTERN}\s+(?i:in)\s+)?{COURSE_CODE_PATTERN}")
    sep_before_or_re = re.compile(r"^\s*(?:,\s*(?i:or)\b|\b(?i:or)\b|,)\s*")
    sep_after_or_re = re.compile(r"^\s*\b(?i:or)\b\s*")
    while i < len(text):
        match = AT_LEAST_N_PREFIX_RE.match(text, i)
        if not match:
            out.append(text[i])
            i += 1
            continue

        count = _parse_number_or_word(match.group(1))
        j = match.end()
        starts_with_paren = text[j:].lstrip().startswith("(")
        if starts_with_paren:
            paren_match = AT_LEAST_N_PAREN_START_RE.match(text[i:])
            if paren_match:
                open_idx = i + paren_match.end() - 1
                depth = 0
                close_idx = -1
                for idx in range(open_idx, len(text)):
                    ch = text[idx]
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            close_idx = idx
                            break
                if close_idx != -1:
                    after_close = text[close_idx + 1:]
                    clean_after_paren = bool(
                        re.match(
                            r"^\s*(?:$|[.)]|\band\b|;\s*and\b)",
                            after_close,
                            re.IGNORECASE,
                        )
                    ) or (
                        bool(re.match(r"^\s*;\s*or\b", after_close, re.IGNORECASE))
                        and not _semi_tail_has_parseable_or(after_close.lstrip())
                    )
                    if clean_after_paren:
                        out.append(text[i : close_idx + 1])
                        i = close_idx + 1
                        continue

        accepted = False
        if not starts_with_paren and count is not None and count > 0:
            items: list[str] = []
            seen_or = False
            rejected_continuation = False
            end_pos = j
            pos = j
            while pos < len(text):
                while pos < len(text) and text[pos].isspace():
                    pos += 1
                if pos >= len(text) or text[pos] in ";)":
                    end_pos = pos
                    break
                item_match = item_re.match(text[pos:])
                if not item_match:
                    break
                items.append(item_match.group(0).strip())
                pos += item_match.end()
                end_pos = pos

                # Never consume 'and' as an intra-list separator; once 'or' is seen, stop on bare commas.
                sep_re = sep_after_or_re if seen_or else sep_before_or_re
                sep_match = sep_re.match(text[pos:])
                if not sep_match:
                    if pos < len(text) and _is_sentence_period(text, pos):
                        end_pos = pos
                    break
                next_start = pos + sep_match.end()
                if not item_re.match(text[next_start:]):
                    rejected_continuation = True
                    end_pos = pos
                    break
                if re.search(r"\bor\b", sep_match.group(0), re.IGNORECASE):
                    seen_or = True
                pos = next_start

            rem_stripped = text[end_pos:].lstrip()
            if rem_stripped.startswith(";"):
                semi_safe = bool(re.match(r"^;\s*and\b", rem_stripped, re.IGNORECASE)) or (
                    seen_or
                    and not _semi_tail_has_parseable_or(rem_stripped)
                    and (
                        bool(re.match(r"^;\s*or\b", rem_stripped, re.IGNORECASE))
                        or len(items) > count
                    )
                )
                if not semi_safe:
                    rejected_continuation = True
            if seen_or and rem_stripped.startswith(","):
                if _comma_tail_continues_list(
                    rem_stripped, at_exact_count=(len(items) == count)
                ):
                    rejected_continuation = True

            clean_end = bool(
                re.match(r"^\s*(?:$|\.(?!\d)|[;),]|and\b)", text[end_pos:], re.IGNORECASE)
            )
            and_follow = re.match(r"^\s*(?:,\s*)?\band\b\s*", text[end_pos:], re.IGNORECASE)
            after_and = text[end_pos + and_follow.end():].lstrip() if and_follow else ""
            m_after = item_re.match(after_and)
            after_and_is_plain_item = bool(
                m_after and not re.match(r"^\s*/", after_and[m_after.end():])
            )
            and_ambiguous = bool(
                and_follow
                and (
                    after_and_is_plain_item
                    or (
                        len(items) == count
                        and (after_and.startswith("(") or _has_parseable_rule(after_and))
                    )
                )
            )
            accepted = (
                not rejected_continuation
                and clean_end
                and len(items) >= 2
                and len(items) >= count
                and not (not seen_or and and_ambiguous)
            )

        if accepted:
            out.append(f"at least {count} of ({' or '.join(items)})")
            i = end_pos
        else:
            # Wrap declined N-of-M clause and protect commas from Step 6 implicit-AND conversion.
            k = j
            rel_depth = 0
            declined_end = len(text)
            while k < len(text):
                ch = text[k]
                if ch == "(":
                    rel_depth += 1
                    k += 1
                elif ch == ")":
                    if rel_depth == 0:
                        declined_end = k
                        break
                    rel_depth -= 1
                    k += 1
                elif rel_depth == 0:
                    if _is_sentence_period(text, k):
                        declined_end = k
                        break
                    if (
                        ch == ";"
                        and re.match(r"^\s*and\b", text[k + 1:], re.IGNORECASE)
                        and not _has_later_semi_or_in_sentence(text, k)
                    ):
                        declined_end = k
                        break
                    k += 1
                else:
                    k += 1

            raw_span = text[i:declined_end]
            trailing_ws_len = len(raw_span) - len(raw_span.rstrip())
            trailing_ws = raw_span[len(raw_span) - trailing_ws_len:] if trailing_ws_len else ""
            trimmed = raw_span.strip()
            token = f"__DECLINED_AT_LEAST_{len(placeholders)}__"
            already_wrapped = bool(re.search(r"\(\s*$", text[:i]))
            placeholders.append((token, trimmed if already_wrapped else f"({trimmed})"))
            out.append(f"{token}{trailing_ws}")
            i = declined_end

    return "".join(out), placeholders


def _group_at_least_n(text: str) -> str:
    """Normalize N-of-M course lists into 'at least N of (C1 or C2 or ...)', wrapping declined ones."""
    grouped, placeholders = _group_at_least_n_with_protection(text)
    for token, replacement in placeholders:
        grouped = grouped.replace(token, replacement)
    return grouped


def _preprocess_for_ast(text: str) -> str:
    cleaned = ADVISORY_SEMI_RE.sub("", text).strip()
    if not cleaned or not _has_parseable_rule(cleaned):
        cleaned = text
    cleaned = re.sub(
        r"(?:\s*,\s*\b(?i:plus)\b\s+"
        r"|(?<!\b[A-F])(?<!%)(?<!\b(?i:percent))(?<!\b(?i:cent))(?<!\b(?i:gpa))(?<!\b(?i:cgpa))\s+\b(?i:plus)\b\s+"
        r"(?!(?i:in|for|(?:minimum|average)\s+(?:in|for)|or\s+(?:better|higher|above|greater|equivalent))\b))",
        " and ",
        cleaned,
    )
    cleaned = _protect_unparsed_grade_clauses(cleaned)
    cleaned = _protect_level_ranges(cleaned)
    cleaned = _protect_dept_lists(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _parse_number_or_word(token: str) -> int | None:
    low = token.strip().lower()
    if low.isdigit():
        return int(low)
    return WORD_TO_INT.get(low)


def _extract_exclusions(expr: str) -> tuple[list[str], str] | None:
    excl: list[str] = []
    cleaned = expr

    # Pass 1: balanced-paren exclusion groups (handles slash-expanded inner parens).
    while True:
        match = PAREN_EXCL_OPEN_RE.search(cleaned)
        if not match:
            break
        open_paren = cleaned.index("(", match.start())
        depth = 0
        close_idx = -1
        for idx in range(open_paren, len(cleaned)):
            ch = cleaned[idx]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    close_idx = idx
                    break
        if close_idx == -1:
            return None
        inner = cleaned[match.end():close_idx]
        if not _is_valid_exclusion_course_list(inner):
            return None
        codes = [f"{c.group(1)} {c.group(2)}" for c in COURSE_CODE_RE.finditer(inner)]
        if not codes:
            return None
        excl.extend(codes)
        cleaned = cleaned[:match.start()] + " " + cleaned[close_idx + 1:]

    # Pass 2: any remaining unparenthesized exclusion spans.
    for match in UNPAREN_EXCL_RE.finditer(cleaned):
        inner = match.group(1)
        if not _is_valid_exclusion_course_list(inner):
            return None
        codes = [f"{c.group(1)} {c.group(2)}" for c in COURSE_CODE_RE.finditer(inner)]
        if not codes:
            return None
        excl.extend(codes)
    cleaned = UNPAREN_EXCL_RE.sub("", cleaned)

    return _dedupe_preserve_order(excl), re.sub(r"\s+", " ", cleaned).strip()


def _parse_at_least_n(
    expr: str,
    current_grade: str,
    ambiguous_state: dict | None = None,
) -> dict | None:
    candidate = expr[:-1].strip() if expr.endswith(".") else expr.strip()
    match = AT_LEAST_N_PAREN_START_RE.match(candidate)
    if not match:
        return None
    count = _parse_number_or_word(match.group(1))
    if count is None or count <= 0:
        return None
    open_idx = match.end() - 1
    depth = 0
    for idx in range(open_idx, len(candidate)):
        ch = candidate[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                if idx != len(candidate) - 1:
                    return None
                break
    else:
        return None
    inner = candidate[open_idx + 1 : -1].strip()
    if _has_unparsed_leading_grade_clause(inner):
        return None
    parts = split_at_top_level(inner, TOP_LEVEL_OR_RE)
    if len(parts) < 2 or count > len(parts):
        return None
    if len(split_at_top_level(inner, r";")) > 1 or any(
        len(split_at_top_level(p, r"\band\b")) > 1 for p in parts
    ):
        if ambiguous_state is not None:
            ambiguous_state["found"] = True
        return None
    children = _parse_branch_list(
        inner,
        "OR",
        parts,
        current_grade,
        ambiguous_state,
    )
    if children is None:
        return None
    seen_course_codes: set[str] = set()
    for child in children:
        if child.get("node_type") == "COURSE_CHECK":
            cc = re.sub(r"\s+", " ", str(child.get("course_code", "")).strip()).upper()
            if cc in seen_course_codes:
                return None
            seen_course_codes.add(cc)
    return {
        "node_type": "AT_LEAST_N",
        "count": count,
        "children": children,
    }


def _parse_credit_check(expr: str, current_grade: str) -> dict | None:
    if not CREDIT_HINT_RE.search(expr):
        return None
    # Guard against high school / program prose or four-digit codes like CSE 2120
    if re.search(r"\b[A-Za-z]{3,4}\s+\d{4}\b", expr):
        return None

    excl_res = _extract_exclusions(expr)
    if excl_res is None:
        return None
    exclude, body = excl_res
    if re.search(
        r"\b(?:non-|standing|student|program|major|minor|consent|permission|approval|relevant|senior|junior|intermediate|including)\b",
        body,
        re.IGNORECASE,
    ):
        return None

    body = _strip_outer_parens(body.rstrip(".").strip())
    credit_match = re.match(
        r"^(?:(?:completion\s+of|a\s+minimum\s+of|minimum\s+of|at\s+least)\s+)?"
        r"(\d+(?:\.\d+)?|one|two|three|four|five|six|nine|twelve|fifteen|eighteen|twenty|thirty|forty-five|sixty)"
        r"\s+credits?\b(.*)$",
        body,
        re.IGNORECASE,
    )
    if not credit_match:
        return None

    raw_num = credit_match.group(1).lower()
    if raw_num in WORD_TO_INT:
        min_credits = float(WORD_TO_INT[raw_num])
    else:
        min_credits = float(raw_num)
    if min_credits <= 0:
        return None

    rest = credit_match.group(2).strip()
    rest = re.sub(
        r"^(?:of|in)\s+(?:any\s+combination\s+of\s+)?(?:university\s+)?",
        "",
        rest,
        flags=re.IGNORECASE,
    ).strip()

    min_level: int | None = None
    max_level: int | None = None
    lvl_match = re.match(
        r"^([1-9]00)(?:(?:\s*-\s*|/)([1-9]00))?(?:/[1-9]00)*\s*[-]?\s*level(?:\s+or\s+(?:higher|above))?\s*",
        rest,
        re.IGNORECASE,
    )
    if lvl_match:
        if "/" in lvl_match.group(0):
            return None
        has_or_higher = bool(
            re.search(r"\bor\s+(?:higher|above)\b", lvl_match.group(0), re.IGNORECASE)
        )
        min_level = int(lvl_match.group(1))
        if lvl_match.group(2) and min_level > int(lvl_match.group(2)):
            return None
        if has_or_higher:
            max_level = 999
        elif lvl_match.group(2):
            max_level = int(lvl_match.group(2)) + 99
        else:
            max_level = min_level + 99
        rest = rest[lvl_match.end():].strip()

    departments: list[str] = []
    if rest:
        dept_match = re.match(
            rf"^({DEPT_TOKEN_PATTERN}(?:/{DEPT_TOKEN_PATTERN})*)\b(.*)$",
            rest,
        )
        if dept_match:
            departments = dept_match.group(1).split("/")
            rest = dept_match.group(2).strip()

    has_course_word = bool(re.match(r"^(?:courses?|coursework)\b", rest, re.IGNORECASE))
    rest = re.sub(r"^(?:courses?|coursework)\b", "", rest, flags=re.IGNORECASE).strip()
    if rest:
        return None
    if min_level is not None and not departments and not has_course_word:
        return None

    return {
        "node_type": "CREDIT_CHECK",
        "min_credits": min_credits,
        "departments": departments,
        "min_level": min_level,
        "max_level": max_level,
        "min_grade": current_grade,
        "exclude": exclude,
    }


def _parse_level_check(expr: str, current_grade: str) -> dict | None:
    if CREDIT_HINT_RE.search(expr):
        return None

    excl_res = _extract_exclusions(expr)
    if excl_res is None:
        return None
    exclude, body = excl_res
    if re.search(
        r"\b(?:standing|admission|student|program|major|minor|consent|permission|approval|preference|recommended|lab|relevant|topic|including)\b",
        body,
        re.IGNORECASE,
    ):
        return None

    body = _strip_outer_parens(body.rstrip(".").strip())
    if not body:
        return None

    # Strip optional leading quantifier/article
    count = 1
    has_lead_or_any = False
    has_singular_course = False
    has_plural_courses = False

    def _record_course_word(word: str | None) -> None:
        nonlocal has_singular_course, has_plural_courses
        if not word:
            return
        if word.lower() == "courses":
            has_plural_courses = True
        else:
            has_singular_course = True

    lead_match = re.match(
        r"^(?:at\s+least\s+)?(?:any\s+)?(one|two|three|four|five|six|a|an|\d+)\s+",
        body,
        re.IGNORECASE,
    )
    if lead_match:
        has_lead_or_any = True
        tok = lead_match.group(1).lower()
        if tok not in {"a", "an"}:
            parsed = _parse_number_or_word(tok)
            if parsed is None or parsed <= 0 or parsed >= 100:
                return None
            count = parsed
        body = body[lead_match.end():].strip()
    elif re.match(r"^any\s+", body, re.IGNORECASE):
        has_lead_or_any = True
        body = re.sub(r"^any\s+", "", body, flags=re.IGNORECASE).strip()

    min_level = 100
    max_level = 999
    has_level = False
    discrete_levels: list[int] | None = None
    discrete_open_ended = False

    lvl_match = re.match(
        r"^([1-9]00(?:(?:\s*-\s*|/)[1-9]00)*)\s*[-]?\s*level(?:\s+(courses?))?(?:\s+or\s+(?:higher|above))?\b\s*",
        body,
        re.IGNORECASE,
    )
    if lvl_match:
        has_level = True
        _record_course_word(lvl_match.group(2))
        lvl_spec = lvl_match.group(1)
        has_or_higher = bool(
            re.search(r"\bor\s+(?:higher|above)\b", lvl_match.group(0), re.IGNORECASE)
        )
        if "/" in lvl_spec and "-" in lvl_spec:
            return None
        if "/" in lvl_spec:
            discrete_levels = [int(lv) for lv in lvl_spec.split("/")]
            if any(a >= b for a, b in zip(discrete_levels, discrete_levels[1:])):
                return None
            discrete_open_ended = has_or_higher
        elif "-" in lvl_spec:
            range_parts = re.split(r"\s*-\s*", lvl_spec)
            if len(range_parts) != 2:
                return None
            lo_lvl, hi_lvl = int(range_parts[0]), int(range_parts[1])
            if lo_lvl > hi_lvl:
                return None
            min_level = lo_lvl
            max_level = 999 if has_or_higher else hi_lvl + 99
        elif has_or_higher:
            min_level = int(lvl_spec)
            max_level = 999
        else:
            min_level = int(lvl_spec)
            max_level = min_level + 99
        body = body[lvl_match.end():].strip()

    # Handle "a 100-level course in ANTH" vs "a 300-level CMPT course" vs "any CMPT/ENGL course"
    in_match = re.match(r"^(?:(courses?)\s+)?(?:in|of)\s+", body, re.IGNORECASE)
    if in_match:
        _record_course_word(in_match.group(1))
        body = body[in_match.end():].strip()
    departments: list[str] = []
    dept_match = re.match(rf"^({DEPT_TOKEN_PATTERN}(?:/{DEPT_TOKEN_PATTERN})*)\b(.*)$", body)
    if dept_match:
        departments = dept_match.group(1).split("/")
        body = dept_match.group(2).strip()

    trailing_course_match = re.match(r"^(courses?)\b", body, re.IGNORECASE)
    if trailing_course_match:
        _record_course_word(trailing_course_match.group(1))
        body = body[trailing_course_match.end():].strip()

    has_course_word = has_singular_course or has_plural_courses
    if body:
        return None
    if not has_level and not departments:
        return None
    if has_level and not departments and not has_course_word:
        return None
    if not has_level and departments and not (has_lead_or_any and has_course_word):
        return None
    if not has_lead_or_any and not (
        has_level and departments and has_singular_course and not has_plural_courses
    ):
        return None

    if discrete_levels is not None:
        if count != 1:
            return None
        return _make_logic_node(
            "OR",
            [
                {
                    "node_type": "LEVEL_CHECK",
                    "departments": departments,
                    "min_level": lv,
                    "max_level": (
                        999
                        if (discrete_open_ended and idx == len(discrete_levels) - 1)
                        else lv + 99
                    ),
                    "count": 1,
                    "min_grade": current_grade,
                    "exclude": list(exclude),
                }
                for idx, lv in enumerate(discrete_levels)
            ],
        )

    return {
        "node_type": "LEVEL_CHECK",
        "departments": departments,
        "min_level": min_level,
        "max_level": max_level,
        "count": count,
        "min_grade": current_grade,
        "exclude": exclude,
    }


def _split_trailing_exclusions(expr: str) -> tuple[str, list[str], bool]:
    """Peel trailing balanced parenthesized exclusion groups from the end of `expr`."""
    s = expr.strip()
    while s and s[-1] in ".;":
        s = s[:-1].rstrip()
    groups: list[str] = []
    had_comma = False
    while s.endswith(")"):
        depth = 0
        open_idx = -1
        for idx in range(len(s) - 1, -1, -1):
            ch = s[idx]
            if ch == ")":
                depth += 1
            elif ch == "(":
                depth -= 1
                if depth == 0:
                    open_idx = idx
                    break
        if open_idx <= 0:
            break
        candidate = s[open_idx:]
        if not PAREN_EXCLUSION_START_RE.match(candidate):
            break
        groups.append(candidate)
        prefix = s[:open_idx].rstrip()
        if prefix.endswith(","):
            had_comma = True
            prefix = prefix[:-1].rstrip()
        s = prefix
    if not groups:
        return expr, [], False
    groups.reverse()
    return s, groups, had_comma


def _extract_codes_from_exclusion_groups(groups: list[str]) -> list[str] | None:
    res = _extract_exclusions(" ".join(groups))
    if res is None:
        return None
    codes, remainder = res
    if remainder or not codes:
        return None
    return codes


def _collect_wildcard_nodes(node: dict) -> list[dict]:
    if node.get("node_type") in {"LEVEL_CHECK", "CREDIT_CHECK"}:
        return [node]
    wildcards: list[dict] = []
    for child in node.get("children", []):
        wildcards.extend(_collect_wildcard_nodes(child))
    return wildcards


def _collect_course_check_codes(node: dict) -> set[str]:
    if node.get("node_type") == "COURSE_CHECK":
        return {node["course_code"]}
    codes: set[str] = set()
    for child in node.get("children", []):
        codes.update(_collect_course_check_codes(child))
    return codes


def _apply_exclusions_to_wildcards(wildcards: list[dict], codes: list[str]) -> None:
    for code in codes:
        dept = code.split()[0]
        targets = [w for w in wildcards if not w["departments"] or dept in w["departments"]]
        if not targets:
            targets = wildcards
        for target in targets:
            target["exclude"] = _dedupe_preserve_order(target.get("exclude", []) + [code])


def _extract_branch_trailing_exclusion(part: str) -> tuple[str, list[str], bool]:
    body, groups, had_comma = _split_trailing_exclusions(part)
    if not groups:
        unwrapped_part = _unwrap_expr(part)
        if unwrapped_part != part.strip() and _is_declined_at_least_n(unwrapped_part):
            body, groups, had_comma = _split_trailing_exclusions(unwrapped_part)
    return body, groups, had_comma


def _unparen_leading_grade(part: str) -> str | None:
    g, rest = _strip_leading_grade_scope(part.strip())
    if g is None:
        return None
    return None if rest.strip().startswith("(") else g


def _propagated_branch_grade(part: str) -> str | None:
    stripped = part.strip()
    if not stripped:
        return None
    if _is_declined_at_least_n(stripped) or _has_unparsed_leading_grade_clause(stripped):
        return None
    last_g = _unparen_leading_grade(stripped)

    semi_subs = split_at_top_level(stripped, r";")
    if len(semi_subs) > 1:
        for idx, seg in enumerate(semi_subs):
            seg_clean = (
                re.sub(r"^\s*(?:and|or)\b\s*", "", seg, flags=re.IGNORECASE)
                if idx > 0
                else seg
            )
            sub_g = _propagated_branch_grade(seg_clean)
            if sub_g is not None:
                last_g = (
                    sub_g if last_g is None else _next_running_grade(last_g, sub_g)
                )
        return last_g

    or_subs = split_at_top_level(stripped, TOP_LEVEL_OR_RE)
    if len(or_subs) > 1:
        for sub in or_subs:
            sub_g = _propagated_branch_grade(sub)
            if sub_g is not None:
                last_g = (
                    sub_g if last_g is None else _next_running_grade(last_g, sub_g)
                )
        return last_g

    and_subs = split_at_top_level(stripped, r"\band\b")
    if len(and_subs) > 1:
        for sub in and_subs:
            sub_g = _propagated_branch_grade(sub)
            if sub_g is not None:
                last_g = (
                    sub_g if last_g is None else _next_running_grade(last_g, sub_g)
                )
        return last_g

    return last_g


def _next_running_grade(running_grade: str, new_grade: str | None) -> str:
    if new_grade is None:
        return running_grade
    if new_grade == "CR" and running_grade not in {"D", "CR"}:
        return running_grade
    return new_grade


_MANUAL_TRAILING_COURSE_RE = re.compile(rf"\b{COURSE_CODE_PATTERN}\s*$")


def _is_manual_ending_in_course_code(node: dict) -> bool:
    return node.get("node_type") == "MANUAL_APPROVAL" and bool(
        _MANUAL_TRAILING_COURSE_RE.search(node.get("raw_text", "").strip())
    )


def _parse_branch_list(
    expr: str,
    op: str,
    parts: list[str],
    current_grade: str,
    ambiguous_state: dict | None,
    *,
    outer_prefix_nodes: list[dict] | None = None,
    is_semi_split: bool = False,
) -> list[dict] | None:
    prefix = list(outer_prefix_nodes) if outer_prefix_nodes else []
    parsed_nodes: list[dict] = []
    running_grade = current_grade
    for k, part in enumerate(parts):
        if k == 0 and not prefix:
            parsed_nodes.append(
                _parse_expr(part, running_grade, ambiguous_state=ambiguous_state)
            )
            running_grade = _next_running_grade(
                running_grade, _propagated_branch_grade(part)
            )
            continue

        all_earlier = prefix + parsed_nodes
        part_body, excl_groups, had_comma = _extract_branch_trailing_exclusion(part)
        if excl_groups:
            part_body_node = _parse_expr(
                part_body, running_grade, ambiguous_state=ambiguous_state
            )
            earlier_wildcards = [
                w for n in all_earlier for w in _collect_wildcard_nodes(n)
            ]
            curr_wildcards = _collect_wildcard_nodes(part_body_node)
            excl_codes = _extract_codes_from_exclusion_groups(excl_groups)

            if excl_codes is None:
                if earlier_wildcards or had_comma or not curr_wildcards:
                    return None
                parsed_nodes.append(
                    _parse_expr(part, running_grade, ambiguous_state=ambiguous_state)
                )
                running_grade = _next_running_grade(
                    running_grade, _propagated_branch_grade(part_body)
                )
                continue

            prefix_course_codes = set().union(
                *(
                    _collect_course_check_codes(n)
                    for n in all_earlier + [part_body_node]
                )
            )
            if any(c in prefix_course_codes for c in excl_codes):
                return None

            if earlier_wildcards:
                _apply_exclusions_to_wildcards(
                    earlier_wildcards + curr_wildcards, excl_codes
                )
                parsed_nodes.append(part_body_node)
            elif curr_wildcards:
                _apply_exclusions_to_wildcards(curr_wildcards, excl_codes)
                parsed_nodes.append(part_body_node)
            elif _count_manual_nodes(part_body_node) == 0:
                return None
            else:
                parsed_nodes.append(
                    _parse_expr(part, running_grade, ambiguous_state=ambiguous_state)
                )
            running_grade = _next_running_grade(
                running_grade, _propagated_branch_grade(part_body)
            )
            continue

        if PAREN_EXCL_OPEN_RE.search(part):
            part_stripped = part.strip()
            unwrapped_part = _unwrap_expr(part)
            is_syn_group = part_stripped.startswith(_SYN_PAREN_MARK + "(")
            is_declined_wrap = (
                unwrapped_part != part_stripped
                and _is_declined_at_least_n(unwrapped_part)
            )
            is_user_paren_wrap = (
                unwrapped_part != part_stripped
                and not is_syn_group
                and not is_declined_wrap
            )
            if not is_user_paren_wrap:
                cand = (
                    unwrapped_part
                    if (is_syn_group or is_declined_wrap)
                    else part_stripped
                )
                if not _has_unparsed_leading_grade_clause(cand):
                    sub_op: str | None = None
                    sub_parts: list[str] = []
                    sub_grade = running_grade
                    sub_is_semi = False
                    recurse_expr = cand
                    semi_subs = split_at_top_level(cand, r";")
                    if len(semi_subs) <= 1:
                        scope_g, stripped_cand = _strip_leading_grade_scope(cand)
                        sub_grade = scope_g or running_grade
                        cleaned_cand = _clean_dangling_connectors(stripped_cand)
                        if (
                            cleaned_cand.startswith(_SYN_PAREN_MARK + "(")
                            and _unwrap_expr(cleaned_cand) != cleaned_cand
                        ):
                            cleaned_cand = _unwrap_expr(cleaned_cand)
                        if not _has_unparsed_leading_grade_clause(cleaned_cand):
                            recurse_expr = cleaned_cand
                            semi_subs = split_at_top_level(cleaned_cand, r";")
                        else:
                            recurse_expr = ""
                    if recurse_expr and len(semi_subs) > 1:
                        sub_is_semi = True
                        later_subs = semi_subs[1:]
                        has_semi_or = any(
                            re.match(r"^\s*or\b", p, re.IGNORECASE) for p in later_subs
                        )
                        has_semi_and = any(
                            re.match(r"^\s*and\b", p, re.IGNORECASE) for p in later_subs
                        )
                        first_or_idx = next(
                            (
                                idx
                                for idx, p in enumerate(later_subs)
                                if re.match(r"^\s*or\b", p, re.IGNORECASE)
                            ),
                            None,
                        )
                        has_trailing_bare = first_or_idx is not None and any(
                            not re.match(r"^\s*or\b", p, re.IGNORECASE)
                            for p in later_subs[first_or_idx + 1 :]
                        )
                        if has_semi_or and (has_semi_and or has_trailing_bare):
                            or_branches = split_at_top_level(recurse_expr, r";\s*or\b")
                            if len(or_branches) > 1:
                                if any(
                                    len(split_at_top_level(b, r";")) > 1
                                    for b in or_branches
                                ):
                                    if ambiguous_state is not None:
                                        ambiguous_state["found"] = True
                                    return None
                                sub_op = "OR"
                                scope_g, stripped_0 = _strip_leading_grade_scope(
                                    or_branches[0]
                                )
                                sub_grade = scope_g or sub_grade
                                sub_parts = [stripped_0] + or_branches[1:]
                        elif has_semi_or and not has_semi_and:
                            sub_op = "OR"
                            scope_g, stripped_0 = _strip_leading_grade_scope(
                                semi_subs[0]
                            )
                            sub_grade = scope_g or sub_grade
                            sub_parts = [stripped_0] + [
                                re.sub(r"^\s*or\b\s*", "", p, flags=re.IGNORECASE)
                                for p in later_subs
                            ]
                        else:
                            sub_op = "AND"
                            scope_g, stripped_0 = _strip_leading_grade_scope(
                                semi_subs[0]
                            )
                            sub_grade = scope_g or sub_grade
                            sub_parts = [stripped_0] + [
                                re.sub(r"^\s*and\b\s*", "", p, flags=re.IGNORECASE)
                                for p in later_subs
                            ]
                    elif recurse_expr:
                        or_subs = split_at_top_level(recurse_expr, TOP_LEVEL_OR_RE)
                        if len(or_subs) > 1:
                            if any(
                                len(split_at_top_level(p, r"\band\b")) > 1
                                for p in or_subs
                            ):
                                if ambiguous_state is not None:
                                    ambiguous_state["found"] = True
                                return None
                            sub_op = "OR"
                            sub_parts = or_subs
                        else:
                            and_subs = split_at_top_level(recurse_expr, r"\band\b")
                            if len(and_subs) > 1:
                                sub_op = "AND"
                                sub_parts = and_subs

                    if sub_op is not None and len(sub_parts) > 1:
                        should_decompose = True
                        if _is_declined_at_least_n(cand):
                            should_decompose = any(
                                _extract_branch_trailing_exclusion(s)[1]
                                for s in sub_parts
                            )
                        if should_decompose:
                            sub_children = _parse_branch_list(
                                recurse_expr,
                                sub_op,
                                sub_parts,
                                sub_grade,
                                ambiguous_state,
                                outer_prefix_nodes=all_earlier,
                                is_semi_split=sub_is_semi,
                            )
                            if sub_children is None:
                                return None
                            parsed_nodes.append(_make_logic_node(sub_op, sub_children))
                            running_grade = _next_running_grade(
                                running_grade, _propagated_branch_grade(part)
                            )
                            continue

        parsed_nodes.append(
            _parse_expr(part, running_grade, ambiguous_state=ambiguous_state)
        )
        running_grade = _next_running_grade(
            running_grade, _propagated_branch_grade(part)
        )

    if op == "OR" and not is_semi_split:
        for idx in range(len(parsed_nodes) - 1):
            if (
                _is_manual_ending_in_course_code(parsed_nodes[idx])
                and _strip_leading_grade_scope(parts[idx + 1].strip())[0] is None
            ):
                return None

    return parsed_nodes


def _parse_branches_with_trailing_exclusion(
    expr: str,
    op: str,
    parts: list[str],
    current_grade: str,
    ambiguous_state: dict | None,
    *,
    is_semi_split: bool = False,
) -> dict:
    children = _parse_branch_list(
        expr,
        op,
        parts,
        current_grade,
        ambiguous_state,
        is_semi_split=is_semi_split,
    )
    if children is None:
        return make_course_node(expr)
    return _make_logic_node(op, children)


def _parse_expr(
    expr: str,
    inherited_grade: str = "D",
    ambiguous_state: dict | None = None,
) -> dict:
    expr = _unwrap_expr(expr)
    if not _has_parseable_rule(expr):
        return make_course_node(expr)

    # Guard declined N-of-M lists and unparsed leading grade scopes before semicolon splitting.
    if _is_declined_at_least_n(expr):
        return make_course_node(expr)
    if _has_unparsed_leading_grade_clause(expr):
        return make_course_node(expr)

    # 1. Handle top-level semicolons before splitting on 'or'/'and'.
    semi_parts = split_at_top_level(expr, r";")
    if len(semi_parts) > 1:
        later_parts = semi_parts[1:]
        has_semi_or = any(re.match(r"^\s*or\b", p, re.IGNORECASE) for p in later_parts)
        has_semi_and = any(re.match(r"^\s*and\b", p, re.IGNORECASE) for p in later_parts)
        first_or_idx = next(
            (idx for idx, p in enumerate(later_parts) if re.match(r"^\s*or\b", p, re.IGNORECASE)),
            None,
        )
        has_trailing_bare_after_semi_or = first_or_idx is not None and any(
            not re.match(r"^\s*or\b", p, re.IGNORECASE)
            for p in later_parts[first_or_idx + 1 :]
        )

        if has_semi_or and (has_semi_and or has_trailing_bare_after_semi_or):
            or_branches = split_at_top_level(expr, r";\s*or\b")
            if len(or_branches) > 1:
                if any(
                    len(split_at_top_level(branch, r";")) > 1 for branch in or_branches
                ):
                    if ambiguous_state is not None:
                        ambiguous_state["found"] = True
                    return make_course_node(expr)
                scope_grade, stripped_first = _strip_leading_grade_scope(or_branches[0])
                current_grade = scope_grade or inherited_grade
                branches = [stripped_first] + or_branches[1:]
                return _parse_branches_with_trailing_exclusion(
                    expr,
                    "OR",
                    branches,
                    current_grade,
                    ambiguous_state,
                    is_semi_split=True,
                )

        if has_semi_or and not has_semi_and:
            scope_grade, stripped_first = _strip_leading_grade_scope(semi_parts[0])
            current_grade = scope_grade or inherited_grade
            cleaned_branches = [stripped_first] + [
                re.sub(r"^\s*or\b\s*", "", part, flags=re.IGNORECASE)
                for part in later_parts
            ]
            return _parse_branches_with_trailing_exclusion(
                expr,
                "OR",
                cleaned_branches,
                current_grade,
                ambiguous_state,
                is_semi_split=True,
            )

        scope_grade, stripped_first = _strip_leading_grade_scope(semi_parts[0])
        current_grade = scope_grade or inherited_grade
        clauses = [stripped_first] + [
            re.sub(r"^\s*and\b\s*", "", part, flags=re.IGNORECASE)
            for part in later_parts
        ]
        return _parse_branches_with_trailing_exclusion(
            expr,
            "AND",
            clauses,
            current_grade,
            ambiguous_state,
            is_semi_split=True,
        )

    # 2. Extract leading grade scope and unwrap any newly exposed outer parentheses.
    scope_grade, expr = _strip_leading_grade_scope(expr)
    current_grade = scope_grade or inherited_grade
    expr = _clean_dangling_connectors(expr)
    expr = _unwrap_expr(expr)

    if not _has_parseable_rule(expr):
        return make_course_node(expr)

    if len(split_at_top_level(expr, r";")) > 1:
        return _parse_expr(expr, current_grade, ambiguous_state=ambiguous_state)

    # Keep declined/unparenthesized N-of-M lists and unparsed grade scopes intact as MANUAL_APPROVAL.
    if _is_declined_at_least_n(expr):
        return make_course_node(expr)
    if _has_unparsed_leading_grade_clause(expr):
        return make_course_node(expr)

    # Apply trailing exclusions across parenthesized multi-branch groups.
    trail_body, trail_groups, _ = _split_trailing_exclusions(expr)
    if trail_groups and _unwrap_expr(trail_body) != trail_body.strip():
        unwrapped_body = _unwrap_expr(trail_body)
        if (
            len(split_at_top_level(unwrapped_body, r";")) > 1
            or len(split_at_top_level(unwrapped_body, TOP_LEVEL_OR_RE)) > 1
            or len(split_at_top_level(unwrapped_body, r"\band\b")) > 1
        ):
            excl_codes = _extract_codes_from_exclusion_groups(trail_groups)
            if excl_codes is None:
                return make_course_node(expr)
            inner_ast = _parse_expr(
                unwrapped_body, current_grade, ambiguous_state=ambiguous_state
            )
            wildcards = _collect_wildcard_nodes(inner_ast)
            course_codes = _collect_course_check_codes(inner_ast)
            if not wildcards or any(c in course_codes for c in excl_codes):
                return make_course_node(expr)
            _apply_exclusions_to_wildcards(wildcards, excl_codes)
            return inner_ast

    # 3. Lowest precedence binary operator: OR
    or_parts = split_at_top_level(expr, TOP_LEVEL_OR_RE)
    if len(or_parts) > 1:
        if any(len(split_at_top_level(p, r"\band\b")) > 1 for p in or_parts):
            if ambiguous_state is not None:
                ambiguous_state["found"] = True
            return make_course_node(expr)
        return _parse_branches_with_trailing_exclusion(
            expr, "OR", or_parts, current_grade, ambiguous_state
        )

    # 4. Higher precedence binary operator: AND
    and_parts = split_at_top_level(expr, r"\band\b")
    if len(and_parts) > 1:
        return _parse_branches_with_trailing_exclusion(
            expr, "AND", and_parts, current_grade, ambiguous_state
        )

    # 5. Leaf node: AT_LEAST_N, single COURSE_CHECK, CREDIT_CHECK, LEVEL_CHECK, or fallback MANUAL_APPROVAL
    at_least_node = _parse_at_least_n(
        expr, current_grade, ambiguous_state=ambiguous_state
    )
    if at_least_node is not None:
        return at_least_node

    leaf_candidate = expr[:-1].strip() if expr.endswith(".") else expr.strip()
    tagged = extract_grade_requirements(leaf_candidate, default_grade=current_grade)
    node = make_course_node(tagged)
    if node["node_type"] == "COURSE_CHECK":
        return node

    credit_node = _parse_credit_check(expr, current_grade)
    if credit_node is not None:
        return credit_node

    level_node = _parse_level_check(expr, current_grade)
    if level_node is not None:
        return level_node

    return make_course_node(expr)


DEFAULT_OVERRIDES_PATH = Path(__file__).with_name("prereq_overrides.json")
_CACHED_DEFAULT_OVERRIDES: dict | None = None


def _normalize_override_raw_key(raw: str) -> str:
    text = _normalize_dashes(raw)
    return re.sub(r"\s+", " ", text.strip()).lower()


def _normalize_overrides_dict(data: dict | None) -> dict:
    if not data:
        return {"by_raw": {}, "by_course": {}}
    by_raw = {
        _normalize_override_raw_key(str(k)): copy.deepcopy(v)
        for k, v in data.get("by_raw", {}).items()
    }
    by_course = {
        re.sub(r"\s+", " ", str(k).strip()).upper(): copy.deepcopy(v)
        for k, v in data.get("by_course", {}).items()
    }
    return {"by_raw": by_raw, "by_course": by_course}


def _get_default_overrides() -> dict:
    global _CACHED_DEFAULT_OVERRIDES
    if _CACHED_DEFAULT_OVERRIDES is not None:
        return _CACHED_DEFAULT_OVERRIDES
    target = DEFAULT_OVERRIDES_PATH
    if not target.exists():
        _CACHED_DEFAULT_OVERRIDES = {"by_raw": {}, "by_course": {}}
        return _CACHED_DEFAULT_OVERRIDES
    with target.open("r", encoding="utf-8") as f:
        _CACHED_DEFAULT_OVERRIDES = _normalize_overrides_dict(json.load(f))
    return _CACHED_DEFAULT_OVERRIDES


def load_overrides(path: Path | str | None = None) -> dict:
    """Loads curated prerequisite AST overrides from JSON."""
    if path is None:
        return copy.deepcopy(_get_default_overrides())

    target = Path(path)
    if not target.exists():
        return {"by_raw": {}, "by_course": {}}
    with target.open("r", encoding="utf-8") as f:
        return _normalize_overrides_dict(json.load(f))


def _lookup_override(
    raw: str,
    course_code: str | None,
    overrides: dict,
) -> dict | None:
    if course_code:
        norm_code = re.sub(r"\s+", " ", course_code.strip()).upper()
        hit = overrides.get("by_course", {}).get(norm_code)
        if hit is not None:
            return copy.deepcopy(hit)
    norm_raw = _normalize_override_raw_key(raw)
    hit = overrides.get("by_raw", {}).get(norm_raw)
    if hit is not None:
        return copy.deepcopy(hit)
    return None


def _apply_adjacent_course_heuristic(text: str) -> tuple[str, bool]:
    """
    Layer 3 safe fallback: expands space-separated adjacent course codes into 'and'.
    E.g. 'CMPT 272 276' -> 'CMPT 272 and CMPT 276', 'ACUP 101 ACUP 104' -> 'ACUP 101 and ACUP 104'.
    """
    updated = text
    triggered = False

    same_prefix_re = re.compile(
        rf"\b({DEPT_TOKEN_PATTERN})\s+(\d{{3}})((?:\s+\d{{3}})+)(?![A-Za-z0-9]|{_LEVEL_CHAIN_FOLLOW_PATTERN})"
    )

    def _expand_same_prefix(match: re.Match) -> str:
        nonlocal triggered
        triggered = True
        dept = match.group(1)
        nums = [match.group(2)] + match.group(3).split()
        return " and ".join(f"{dept} {n}" for n in nums)

    updated = same_prefix_re.sub(_expand_same_prefix, updated)

    adjacent_full_re = re.compile(
        rf"\b({COURSE_CODE_PATTERN})(?=(?:\s+{COURSE_CODE_PATTERN}))"
    )
    new_updated = adjacent_full_re.sub(
        lambda m: re.sub(r"\s+", " ", m.group(1)).upper() + " and",
        updated,
    )
    if new_updated != updated:
        triggered = True
        updated = new_updated

    return updated, triggered


def _collect_referenced_courses(node: dict) -> list[str]:
    node_type = node.get("node_type")
    if node_type == "COURSE_CHECK":
        return [node["course_code"]]
    codes: list[str] = []
    if node_type in {"LEVEL_CHECK", "CREDIT_CHECK"}:
        codes.extend(node.get("exclude", []))
    for child in node.get("children", []):
        codes.extend(_collect_referenced_courses(child))
    return codes


def _count_manual_nodes(node: dict) -> int:
    if node.get("node_type") == "MANUAL_APPROVAL":
        return 1
    return sum(_count_manual_nodes(child) for child in node.get("children", []))


def _validate_known_courses(
    ast: dict,
    known_courses: set[str] | frozenset[str] | list[str],
    referencing_course: str | None,
    raw: str,
    warnings_out: list[dict],
) -> None:
    known_set = {re.sub(r"\s+", " ", str(c).strip()).upper() for c in known_courses}
    for cc in _dedupe_preserve_order(_collect_referenced_courses(ast)):
        norm_cc = re.sub(r"\s+", " ", cc.strip()).upper()
        if norm_cc not in known_set:
            warnings_out.append(
                {
                    "kind": "UNKNOWN_COURSE_CODE",
                    "course_code": referencing_course,
                    "unknown_course_code": norm_cc,
                    "raw": raw,
                    "detail": f"Referenced course {norm_cc} was not found in known catalog.",
                }
            )


def parse_prereq_to_ast(
    raw: str,
    *,
    course_code: str | None = None,
    overrides: dict | None = None,
    known_courses: set[str] | frozenset[str] | list[str] | None = None,
    warnings_out: list[dict] | None = None,
) -> dict:
    """
    Parses a raw MacEwan prerequisite string into a nested logical AST using a 4-layer pipeline:
    1. Curated override map lookup
    2. Catalog course code validation (when `known_courses` is provided)
    3. Safe adjacent-course heuristic fallback
    4. Ambiguity & heuristic warning logging (when `warnings_out` is provided)
    """
    if raw is None or not isinstance(raw, str):
        return {"node_type": "NONE"}

    eff_overrides = (
        _normalize_overrides_dict(overrides)
        if overrides is not None
        else _get_default_overrides()
    )

    # Layer 1: Curated override map first
    override_hit = _lookup_override(raw, course_code, eff_overrides)
    if override_hit is not None:
        if known_courses is not None and warnings_out is not None:
            _validate_known_courses(
                override_hit, known_courses, course_code, raw, warnings_out
            )
        return override_hit

    normalized = _normalize_prereq_with_metadata(raw, mark_synthetic=True)
    if normalized == "N/A":
        return {"node_type": "NONE"}

    without_notes = _strip_editorial_notes(normalized)
    without_notes = re.sub(r"\s+", " ", without_notes).strip()
    if _has_parseable_rule(without_notes):
        cleaned = without_notes
    else:
        cleaned = normalized

    # Layer 3: Safe adjacent-course heuristic
    cleaned, heuristic_triggered = _apply_adjacent_course_heuristic(cleaned)
    if heuristic_triggered and warnings_out is not None:
        warnings_out.append(
            {
                "kind": "HEURISTIC_ADJACENT_COURSES",
                "course_code": course_code,
                "raw": raw,
                "detail": "Inferred implicit AND between space-separated course codes.",
            }
        )

    cleaned = _preprocess_for_ast(cleaned)

    # Tag trailing grades only at leaf level so MANUAL_APPROVAL never loses grade text.
    ambiguous_state = {"found": False}
    ast = _parse_expr(
        cleaned,
        inherited_grade="D",
        ambiguous_state=ambiguous_state,
    )

    # Layer 4: Log structural mixed AND/OR ambiguity found during parsing.
    if ambiguous_state["found"] and warnings_out is not None:
        warnings_out.append(
            {
                "kind": "AMBIGUOUS_PRECEDENCE",
                "course_code": course_code,
                "raw": raw,
                "detail": "Unparenthesized mixed AND/OR without explicit grouping.",
            }
        )

    # Layer 2: Validate extracted course codes against known catalog (without removing legacy codes)
    if known_courses is not None and warnings_out is not None:
        _validate_known_courses(ast, known_courses, course_code, raw, warnings_out)

    return ast


def audit_catalog(
    catalog: dict,
    *,
    overrides: dict | None = None,
    warning_log_path: Path | str | None = None,
) -> dict:
    """
    Parses every course prerequisite in a catalog dict, validates course codes,
    collects ambiguity/heuristic/unknown-code warnings, and optionally writes a JSON log.
    """
    eff_overrides = (
        _normalize_overrides_dict(overrides)
        if overrides is not None
        else _get_default_overrides()
    )
    known_courses = set(catalog.keys())

    total_courses = len(catalog)
    non_na_courses = 0
    pure_structured_asts = 0
    courses_with_manual_approval = 0
    manual_approval_nodes = 0
    override_hits = 0
    all_warnings: list[dict] = []
    warning_counts: dict[str, int] = {}

    for code, info in sorted(catalog.items()):
        raw = info.get("Prerequisites", "N/A") if isinstance(info, dict) else "N/A"
        raw_stripped = raw.strip() if isinstance(raw, str) else ""
        is_non_na = bool(raw_stripped) and raw_stripped.lower() != "n/a"
        if is_non_na:
            non_na_courses += 1
        if isinstance(raw, str) and _lookup_override(raw, code, eff_overrides) is not None:
            override_hits += 1

        course_warnings: list[dict] = []
        ast = parse_prereq_to_ast(
            raw,
            course_code=code,
            overrides=eff_overrides,
            known_courses=known_courses,
            warnings_out=course_warnings,
        )
        for w in course_warnings:
            kind = w["kind"]
            warning_counts[kind] = warning_counts.get(kind, 0) + 1
            all_warnings.append(w)

        if ast.get("node_type") != "NONE":
            manual_cnt = _count_manual_nodes(ast)
            if manual_cnt > 0:
                courses_with_manual_approval += 1
                manual_approval_nodes += manual_cnt
            else:
                pure_structured_asts += 1

    report = {
        "total_courses": total_courses,
        "non_na_courses": non_na_courses,
        "pure_structured_asts": pure_structured_asts,
        "courses_with_manual_approval": courses_with_manual_approval,
        "manual_approval_nodes": manual_approval_nodes,
        "override_hits": override_hits,
        "warning_counts": warning_counts,
        "warnings": all_warnings,
    }

    if warning_log_path is not None:
        target = Path(warning_log_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

    return report



GRADE_ORDER = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F"]
GRADE_RANK = {
    grade: rank for rank, grade in enumerate(reversed(GRADE_ORDER), start=1)
}
FAILING_NON_LETTER_GRADES = {"NC", "NCR", "W", "AU", "AW", "IN"}
IN_PROGRESS_GRADES = {"IP"}


def _validate_min_grade(min_grade: str) -> str:
    req = _normalize_dashes(str(min_grade)).strip().upper()
    if req != "CR" and req not in GRADE_RANK:
        raise ValueError(f"Unknown minimum grade: {req!r}")
    return req


def grade_satisfies(
    actual_grade: str,
    min_grade: str,
    allow_in_progress: bool = False,
) -> tuple[bool, bool, str]:
    """
    Checks whether `actual_grade` satisfies `min_grade`.
    Returns (satisfied, used_in_progress, detail).
    """
    actual = _normalize_dashes(str(actual_grade)).strip().upper()
    req = _validate_min_grade(min_grade)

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
        clean_grade = _normalize_dashes(str(grade)).strip().upper()
        normalized[clean_code] = clean_grade
    return normalized


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _is_scoped_wildcard(node: dict) -> bool:
    node_type = node.get("node_type")
    if node_type == "LEVEL_CHECK":
        return True
    if node_type == "CREDIT_CHECK":
        return (
            bool(node.get("departments"))
            or node.get("min_level") is not None
            or node.get("max_level") is not None
        )
    return False


def _contains_scoped_wildcard(node: dict) -> bool:
    if _is_scoped_wildcard(node):
        return True
    return any(_contains_scoped_wildcard(child) for child in node.get("children", []))


def _child_assignment_priority(node: dict) -> int:
    node_type = node.get("node_type")
    if node_type == "CREDIT_CHECK" and not _is_scoped_wildcard(node):
        return 3
    if not _contains_scoped_wildcard(node):
        return 0
    if node_type == "LEVEL_CHECK":
        return 1
    def _has_scoped_credit(n: dict) -> bool:
        if n.get("node_type") == "CREDIT_CHECK" and _is_scoped_wildcard(n):
            return True
        return any(_has_scoped_credit(c) for c in n.get("children", []))
    return 2 if _has_scoped_credit(node) else 1


def _node_relevant_courses(node: dict, taken_norm: dict[str, str]) -> set[str]:
    node_type = node.get("node_type")
    if node_type == "COURSE_CHECK":
        code = re.sub(r"\s+", " ", node["course_code"].strip()).upper()
        return {code} if code in taken_norm else set()
    if node_type in {"LEVEL_CHECK", "CREDIT_CHECK"} and _is_scoped_wildcard(node):
        departments = [d.strip().upper() for d in node.get("departments", [])]
        min_level = node.get("min_level")
        max_level = node.get("max_level")
        exclude = {
            re.sub(r"\s+", " ", c.strip()).upper() for c in node.get("exclude", [])
        }
        relevant: set[str] = set()
        for code in taken_norm:
            if code in exclude:
                continue
            m = re.fullmatch(r"([A-Z]{3,4})\s+(\d{3})", code)
            if not m:
                continue
            dept, num = m.group(1), int(m.group(2))
            if departments and dept not in departments:
                continue
            if min_level is not None and num < int(min_level):
                continue
            if max_level is not None and num > int(max_level):
                continue
            relevant.add(code)
        return relevant
    if node_type in {"AND", "OR", "AT_LEAST_N"}:
        out: set[str] = set()
        for child in node.get("children", []):
            out.update(_node_relevant_courses(child, taken_norm))
        return out
    return set()


def _iter_ordered_and_assignments(
    children: list[dict],
    taken_norm: dict[str, str],
    *,
    allow_in_progress: bool,
    course_credits: dict[str, float] | None,
    default_credits: float,
    forbidden: frozenset[str],
    outer_contended: set[str],
):
    ordered = sorted(children, key=_child_assignment_priority)
    suffix_rel: list[set[str]] = [set() for _ in range(len(ordered) + 1)]
    for idx in range(len(ordered) - 1, -1, -1):
        suffix_rel[idx] = suffix_rel[idx + 1] | _node_relevant_courses(
            ordered[idx], taken_norm
        )

    def _recurse(idx: int, forb: frozenset[str], acc_consumed: frozenset[str], acc_ip: tuple[str, ...]):
        if idx == len(ordered):
            yield acc_consumed, acc_ip
            return
        contended = outer_contended | suffix_rel[idx + 1]
        seen_local: set[tuple[frozenset[str], tuple[str, ...]]] = set()
        for consumed, used_ip in _iter_disjoint_assignments(
            ordered[idx],
            taken_norm,
            allow_in_progress=allow_in_progress,
            course_credits=course_credits,
            default_credits=default_credits,
            forbidden=forb,
            contended=contended,
        ):
            key = (consumed, used_ip)
            if key in seen_local:
                continue
            seen_local.add(key)
            yield from _recurse(
                idx + 1,
                forb | consumed,
                acc_consumed | consumed,
                acc_ip + used_ip,
            )

    yield from _recurse(0, forbidden, frozenset(), ())


def _iter_disjoint_assignments(
    node: dict | None,
    taken_norm: dict[str, str],
    *,
    allow_in_progress: bool,
    course_credits: dict[str, float] | None,
    default_credits: float,
    forbidden: frozenset[str] = frozenset(),
    contended: set[str] | None = None,
):
    if not node or node.get("node_type") == "NONE":
        yield frozenset(), ()
        return

    node_type = node.get("node_type")
    eff_contended = contended or set()

    if node_type == "MANUAL_APPROVAL":
        return

    if node_type == "COURSE_CHECK":
        course_code = re.sub(r"\s+", " ", node["course_code"].strip()).upper()
        min_grade = _validate_min_grade(node.get("min_grade", "D"))
        if course_code in forbidden:
            return
        actual_grade = taken_norm.get(course_code)
        if actual_grade is None:
            return
        ok, used_ip, _ = grade_satisfies(
            actual_grade, min_grade, allow_in_progress=allow_in_progress
        )
        if ok:
            yield frozenset({course_code}), (course_code,) if used_ip else ()
        return

    if node_type == "LEVEL_CHECK":
        departments = [d.strip().upper() for d in node.get("departments", [])]
        min_level = int(node.get("min_level", 100))
        max_level = int(node.get("max_level", 999))
        count = int(node.get("count", 1))
        min_grade = _validate_min_grade(node.get("min_grade", "D"))
        exclude = {
            re.sub(r"\s+", " ", c.strip()).upper() for c in node.get("exclude", [])
        }
        eligible: list[tuple[bool, str]] = []
        for code, actual_grade in sorted(taken_norm.items()):
            if code in forbidden or code in exclude:
                continue
            code_match = re.fullmatch(r"([A-Z]{3,4})\s+(\d{3})", code)
            if not code_match:
                continue
            dept, num = code_match.group(1), int(code_match.group(2))
            if departments and dept not in departments:
                continue
            if not (min_level <= num <= max_level):
                continue
            ok, used_ip, _ = grade_satisfies(
                actual_grade, min_grade, allow_in_progress=allow_in_progress
            )
            if ok:
                eligible.append((used_ip, code))
        eligible.sort(key=lambda item: (item[0], item[1]))
        free = [item for item in eligible if item[1] not in eff_contended]
        shared = [item for item in eligible if item[1] in eff_contended]
        chosen_free = free[:count]
        need = count - len(chosen_free)
        if need <= 0:
            yield (
                frozenset(c for _, c in chosen_free),
                tuple(c for is_ip, c in chosen_free if is_ip),
            )
            return
        if len(shared) < need:
            return
        for comb in itertools.combinations(shared, need):
            chosen = chosen_free + list(comb)
            yield (
                frozenset(c for _, c in chosen),
                tuple(c for is_ip, c in chosen if is_ip),
            )
        return

    if node_type == "CREDIT_CHECK":
        if not _is_scoped_wildcard(node):
            res = _evaluate_node(
                node,
                taken_norm,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
            )
            if res["satisfied"]:
                yield frozenset(), tuple(res.get("in_progress", []))
            return
        min_credits = float(node.get("min_credits", 0))
        departments = [d.strip().upper() for d in node.get("departments", [])]
        min_level = node.get("min_level")
        max_level = node.get("max_level")
        min_grade = _validate_min_grade(node.get("min_grade", "D"))
        exclude = {
            re.sub(r"\s+", " ", c.strip()).upper() for c in node.get("exclude", [])
        }
        eligible_cr: list[tuple[bool, str, float]] = []
        for code, actual_grade in sorted(taken_norm.items()):
            if code in forbidden or code in exclude:
                continue
            code_match = re.fullmatch(r"([A-Z]{3,4})\s+(\d{3})", code)
            if not code_match:
                continue
            dept, num = code_match.group(1), int(code_match.group(2))
            if departments and dept not in departments:
                continue
            if min_level is not None and num < int(min_level):
                continue
            if max_level is not None and num > int(max_level):
                continue
            ok, used_ip, _ = grade_satisfies(
                actual_grade, min_grade, allow_in_progress=allow_in_progress
            )
            if ok:
                cr = (
                    course_credits.get(code, default_credits)
                    if course_credits is not None
                    else default_credits
                )
                eligible_cr.append((used_ip, code, float(cr)))
        eligible_cr.sort(key=lambda item: (item[0], -item[2], item[1]))
        free_cr = [item for item in eligible_cr if item[1] not in eff_contended]
        shared_cr = [item for item in eligible_cr if item[1] in eff_contended]
        chosen_free_cr: list[tuple[bool, str, float]] = []
        free_total = 0.0
        for item in free_cr:
            chosen_free_cr.append(item)
            free_total += item[2]
            if free_total >= min_credits:
                yield (
                    frozenset(c for _, c, _ in chosen_free_cr),
                    tuple(c for is_ip, c, _ in chosen_free_cr if is_ip),
                )
                return
        need = min_credits - free_total
        suffix_sum = [0.0] * (len(shared_cr) + 1)
        for idx in range(len(shared_cr) - 1, -1, -1):
            suffix_sum[idx] = suffix_sum[idx + 1] + shared_cr[idx][2]
        if suffix_sum[0] < need:
            return

        def _dfs_cr(idx: int, acc: float, picked: list[tuple[bool, str, float]]):
            if acc >= need:
                chosen = chosen_free_cr + picked
                yield (
                    frozenset(c for _, c, _ in chosen),
                    tuple(c for is_ip, c, _ in chosen if is_ip),
                )
                return
            if idx >= len(shared_cr) or acc + suffix_sum[idx] < need:
                return
            picked.append(shared_cr[idx])
            yield from _dfs_cr(idx + 1, acc + shared_cr[idx][2], picked)
            picked.pop()
            yield from _dfs_cr(idx + 1, acc, picked)

        yield from _dfs_cr(0, 0.0, [])
        return

    if node_type == "OR":
        children = node.get("children", [])
        if not children:
            yield frozenset(), ()
            return
        seen_or: set[tuple[frozenset[str], tuple[str, ...]]] = set()
        for child in children:
            for consumed, used_ip in _iter_disjoint_assignments(
                child,
                taken_norm,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
                forbidden=forbidden,
                contended=eff_contended,
            ):
                key = (consumed, used_ip)
                if key in seen_or:
                    continue
                seen_or.add(key)
                yield consumed, used_ip
        return

    if node_type == "AND":
        children = node.get("children", [])
        if not children:
            yield frozenset(), ()
            return
        yield from _iter_ordered_and_assignments(
            children,
            taken_norm,
            allow_in_progress=allow_in_progress,
            course_credits=course_credits,
            default_credits=default_credits,
            forbidden=forbidden,
            outer_contended=eff_contended,
        )
        return

    if node_type == "AT_LEAST_N":
        count = int(node.get("count", 1))
        children = node.get("children", [])
        if count <= 0:
            yield frozenset(), ()
            return
        if count > len(children):
            return
        seen_aln: set[tuple[frozenset[str], tuple[str, ...]]] = set()
        for comb in itertools.combinations(children, count):
            for consumed, used_ip in _iter_ordered_and_assignments(
                list(comb),
                taken_norm,
                allow_in_progress=allow_in_progress,
                course_credits=course_credits,
                default_credits=default_credits,
                forbidden=forbidden,
                outer_contended=eff_contended,
            ):
                key = (consumed, used_ip)
                if key in seen_aln:
                    continue
                seen_aln.add(key)
                yield consumed, used_ip
        return

    raise ValueError(f"Unknown AST node_type: {node_type!r}")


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
        min_grade = _validate_min_grade(node.get("min_grade", "D"))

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
            if len(children) >= 2 and any(_contains_scoped_wildcard(c) for c in children):
                comp_hit = next(
                    _iter_disjoint_assignments(
                        node,
                        taken_norm,
                        allow_in_progress=False,
                        course_credits=course_credits,
                        default_credits=default_credits,
                    ),
                    None,
                )
                if comp_hit is not None:
                    return {
                        "satisfied": True,
                        "missing": [],
                        "reason": "All prerequisite requirements satisfied.",
                        "in_progress": [],
                    }
                if allow_in_progress:
                    ip_hit = next(
                        _iter_disjoint_assignments(
                            node,
                            taken_norm,
                            allow_in_progress=True,
                            course_credits=course_credits,
                            default_credits=default_credits,
                        ),
                        None,
                    )
                    if ip_hit is not None:
                        used_ip = _dedupe_preserve_order(list(ip_hit[1]))
                        reason = (
                            "All prerequisite requirements conditionally satisfied (with in-progress courses)."
                            if used_ip
                            else "All prerequisite requirements satisfied."
                        )
                        return {
                            "satisfied": True,
                            "missing": [],
                            "reason": reason,
                            "in_progress": used_ip,
                        }
                # No disjoint assignment exists: simulate greedy sequential consumption for details.
                ordered = sorted(children, key=_child_assignment_priority)
                remaining_taken = dict(taken_norm)
                seq_failed: list[dict] = []
                seq_ip: list[str] = []
                for child in ordered:
                    is_unscoped_cr = (
                        child.get("node_type") == "CREDIT_CHECK"
                        and not _is_scoped_wildcard(child)
                    )
                    child_taken = taken_norm if is_unscoped_cr else remaining_taken
                    child_res = _evaluate_node(
                        child,
                        child_taken,
                        allow_in_progress=allow_in_progress,
                        course_credits=course_credits,
                        default_credits=default_credits,
                    )
                    seq_ip.extend(child_res.get("in_progress", []))
                    if child_res["satisfied"]:
                        if not is_unscoped_cr:
                            hit = next(
                                _iter_disjoint_assignments(
                                    child,
                                    remaining_taken,
                                    allow_in_progress=allow_in_progress,
                                    course_credits=course_credits,
                                    default_credits=default_credits,
                                ),
                                None,
                            )
                            if hit is not None:
                                for code in hit[0]:
                                    remaining_taken.pop(code, None)
                    else:
                        seq_failed.append(child_res)
                if seq_failed:
                    return {
                        "satisfied": False,
                        "missing": _dedupe_preserve_order(
                            [item for res in seq_failed for item in res["missing"]]
                        ),
                        "reason": (
                            "Missing required prerequisites (distinct courses required): "
                            + "; ".join(res["reason"] for res in seq_failed)
                        ),
                        "in_progress": _dedupe_preserve_order(seq_ip),
                    }
                return {
                    "satisfied": False,
                    "missing": ["Distinct courses required across overlapping prerequisites."],
                    "reason": "Available courses cannot simultaneously satisfy all requirements without double-counting.",
                    "in_progress": _dedupe_preserve_order(in_progress + seq_ip),
                }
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

    if node_type == "AT_LEAST_N":
        count = int(node.get("count", 1))
        children = node.get("children", [])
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
        seen_courses: set[str] = set()
        completed_ok: list[dict] = []
        ip_ok: list[dict] = []
        failed = [res for res in results if not res["satisfied"]]
        for child, res in zip(children, results):
            if res["satisfied"] and not res.get("in_progress"):
                if child.get("node_type") == "COURSE_CHECK":
                    cc = re.sub(
                        r"\s+", " ", str(child.get("course_code", "")).strip()
                    ).upper()
                    if cc in seen_courses:
                        continue
                    seen_courses.add(cc)
                completed_ok.append(res)
        for child, res in zip(children, results):
            if res["satisfied"] and res.get("in_progress"):
                if child.get("node_type") == "COURSE_CHECK":
                    cc = re.sub(
                        r"\s+", " ", str(child.get("course_code", "")).strip()
                    ).upper()
                    if cc in seen_courses:
                        continue
                    seen_courses.add(cc)
                ip_ok.append(res)

        has_scoped_wildcard = any(_contains_scoped_wildcard(c) for c in children)
        if has_scoped_wildcard and len(completed_ok) + len(ip_ok) >= count:
            comp_hit = next(
                _iter_disjoint_assignments(
                    node,
                    taken_norm,
                    allow_in_progress=False,
                    course_credits=course_credits,
                    default_credits=default_credits,
                ),
                None,
            )
            if comp_hit is not None:
                return {
                    "satisfied": True,
                    "missing": [],
                    "reason": f"Satisfied at least {count} of {len(children)} requirements.",
                    "in_progress": [],
                }
            if allow_in_progress:
                ip_hit = next(
                    _iter_disjoint_assignments(
                        node,
                        taken_norm,
                        allow_in_progress=True,
                        course_credits=course_credits,
                        default_credits=default_credits,
                    ),
                    None,
                )
                if ip_hit is not None:
                    used_ip = _dedupe_preserve_order(list(ip_hit[1]))
                    return {
                        "satisfied": True,
                        "missing": [],
                        "reason": (
                            f"Conditionally satisfied at least {count} of {len(children)} "
                            f"requirements (with in-progress courses)."
                        ),
                        "in_progress": used_ip,
                    }
            all_ip = _dedupe_preserve_order(
                [item for res in results for item in res.get("in_progress", [])]
            )
            missing = _dedupe_preserve_order(
                [item for res in failed for item in res["missing"]]
            ) or [
                f"Distinct courses required for at least {count} of {len(children)} options."
            ]
            return {
                "satisfied": False,
                "missing": missing,
                "reason": (
                    f"Available courses cannot satisfy {count} distinct requirements "
                    f"of {len(children)} without double-counting."
                ),
                "in_progress": all_ip,
            }

        if len(completed_ok) >= count:
            return {
                "satisfied": True,
                "missing": [],
                "reason": f"Satisfied at least {count} of {len(children)} requirements.",
                "in_progress": [],
            }

        if len(completed_ok) + len(ip_ok) >= count:
            needed_ip = count - len(completed_ok)
            used_ip = _dedupe_preserve_order(
                [item for r in ip_ok[:needed_ip] for item in r.get("in_progress", [])]
            )
            return {
                "satisfied": True,
                "missing": [],
                "reason": (
                    f"Conditionally satisfied at least {count} of {len(children)} "
                    f"requirements (with in-progress courses)."
                ),
                "in_progress": used_ip,
            }

        missing = _dedupe_preserve_order(
            [item for res in failed for item in res["missing"]]
        )
        all_ip = _dedupe_preserve_order(
            [item for res in results for item in res.get("in_progress", [])]
        )
        met = len(completed_ok) + len(ip_ok)
        return {
            "satisfied": False,
            "missing": missing,
            "reason": f"Only {met} of {count} required options satisfied.",
            "in_progress": all_ip,
        }

    if node_type == "LEVEL_CHECK":
        departments = [d.strip().upper() for d in node.get("departments", [])]
        min_level = int(node.get("min_level", 100))
        max_level = int(node.get("max_level", 999))
        count = int(node.get("count", 1))
        min_grade = _validate_min_grade(node.get("min_grade", "D"))
        exclude_ordered = _dedupe_preserve_order(
            [re.sub(r"\s+", " ", c.strip()).upper() for c in node.get("exclude", [])]
        )
        exclude = set(exclude_ordered)

        matches: list[tuple[bool, str]] = []
        unmet_ip: list[str] = []
        for code, actual_grade in sorted(taken_norm.items()):
            code_match = re.fullmatch(r"([A-Z]{3,4})\s+(\d{3})", code)
            if not code_match:
                continue
            dept, num_str = code_match.group(1), code_match.group(2)
            num = int(num_str)
            if code in exclude:
                continue
            if departments and dept not in departments:
                continue
            if not (min_level <= num <= max_level):
                continue
            ok, used_ip, _ = grade_satisfies(
                actual_grade, min_grade, allow_in_progress=allow_in_progress
            )
            if ok:
                matches.append((used_ip, code))
            elif used_ip:
                unmet_ip.append(code)

        # Prefer completed courses before IP courses
        matches.sort(key=lambda item: (item[0], item[1]))
        dept_desc = "/".join(departments) if departments else "any"
        level_desc = (
            f"{min_level}-{max_level} level"
            if max_level < 999 and max_level != min_level + 99
            else (f"{min_level}-level" if max_level == min_level + 99 else f"{min_level}-level+")
        )
        excl_desc = f", excluding {', '.join(exclude_ordered)}" if exclude_ordered else ""
        if min_level == 100 and max_level == 999 and departments:
            desc = f"{count} {dept_desc} course(s) (min grade {min_grade}{excl_desc})"
        else:
            desc = f"{count} {level_desc} {dept_desc} course(s) (min grade {min_grade}{excl_desc})"

        if len(matches) >= count:
            chosen = matches[:count]
            used_ip = [code for is_ip, code in chosen if is_ip]
            return {
                "satisfied": True,
                "missing": [],
                "reason": f"Satisfied {desc} with {', '.join(c for _, c in chosen)}.",
                "in_progress": used_ip,
            }

        all_ip = _dedupe_preserve_order(
            [code for is_ip, code in matches if is_ip] + unmet_ip
        )
        return {
            "satisfied": False,
            "missing": [desc],
            "reason": f"Missing {desc} ({len(matches)}/{count} met).",
            "in_progress": all_ip,
        }

    if node_type == "CREDIT_CHECK":
        min_credits = float(node.get("min_credits", 0))
        departments = [d.strip().upper() for d in node.get("departments", [])]
        min_level = node.get("min_level")
        max_level = node.get("max_level")
        min_grade = _validate_min_grade(node.get("min_grade", "D"))
        exclude_ordered = _dedupe_preserve_order(
            [re.sub(r"\s+", " ", c.strip()).upper() for c in node.get("exclude", [])]
        )
        exclude = set(exclude_ordered)

        matches_cr: list[tuple[bool, str, float]] = []
        unmet_ip: list[str] = []
        for code, actual_grade in sorted(taken_norm.items()):
            code_match = re.fullmatch(r"([A-Z]{3,4})\s+(\d{3})", code)
            if not code_match:
                continue
            dept, num_str = code_match.group(1), code_match.group(2)
            num = int(num_str)
            if code in exclude:
                continue
            if departments and dept not in departments:
                continue
            if min_level is not None and num < int(min_level):
                continue
            if max_level is not None and num > int(max_level):
                continue
            ok, used_ip, _ = grade_satisfies(
                actual_grade, min_grade, allow_in_progress=allow_in_progress
            )
            if ok:
                cr = (
                    course_credits.get(code, default_credits)
                    if course_credits is not None
                    else default_credits
                )
                matches_cr.append((used_ip, code, float(cr)))
            elif used_ip:
                unmet_ip.append(code)

        matches_cr.sort(key=lambda item: (item[0], item[1]))
        completed_total = sum(cr for is_ip, _, cr in matches_cr if not is_ip)
        ip_matches = [(code, cr) for is_ip, code, cr in matches_cr if is_ip]
        total_with_ip = completed_total + sum(cr for _, cr in ip_matches)

        level_desc = ""
        if min_level is not None or max_level is not None:
            lo = int(min_level) if min_level is not None else 100
            hi = int(max_level) if max_level is not None else 999
            if hi == 999:
                level_desc = f" {lo}-level+"
            elif hi == lo + 99:
                level_desc = f" {lo}-level"
            else:
                level_desc = f" {lo}-{hi} level"
        dept_desc = f" {'/'.join(departments)}" if departments else ""
        scope_desc = f" in{level_desc}{dept_desc}" if (level_desc or dept_desc) else ""
        excl_desc = f", excluding {', '.join(exclude_ordered)}" if exclude_ordered else ""
        desc = f"{min_credits:g} credits{scope_desc} (min grade {min_grade}{excl_desc})"

        if completed_total >= min_credits:
            return {
                "satisfied": True,
                "missing": [],
                "reason": f"Satisfied {desc} ({completed_total:g} credits completed).",
                "in_progress": [],
            }

        if total_with_ip >= min_credits:
            running = completed_total
            used_ip: list[str] = []
            for code, cr in ip_matches:
                used_ip.append(code)
                running += cr
                if running >= min_credits:
                    break
            return {
                "satisfied": True,
                "missing": [],
                "reason": f"Conditionally satisfied {desc} ({total_with_ip:g} credits including in-progress).",
                "in_progress": used_ip,
            }

        return {
            "satisfied": False,
            "missing": [desc],
            "reason": f"Missing {desc} ({total_with_ip:g}/{min_credits:g} credits).",
            "in_progress": _dedupe_preserve_order(
                [code for code, _ in ip_matches] + unmet_ip
            ),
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
