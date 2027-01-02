import json
import re

import pytest

from ingest.corpus_audit import (
    DEFAULT_AUDIT_PATH,
    DEFAULT_CORPUS_PATH,
    classify_ast,
    collect_corpus_departments,
    load_corpus,
)
from ingest.prereq_parser import (
    COURSE_CODE_RE,
    NON_DEPT_WORDS,
    _strip_editorial_notes,
    _strip_leading_grade_scope,
    evaluate_ast,
    parse_prereq_to_ast,
)

GRADE_ORDER = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F"]
FAILING_GRADES = ("F", "W", "NC", "NCR", "AU", "AW", "IN")
UNSCOPED_ANY_DEPT_IDS = frozenset({"P0020", "P0876"})

EXCLUSION_RE = re.compile(
    r"\b(?:not\s+including|excluding|except(?:\s+for)?|other\s+than)\s+([^.;)]+)",
    re.IGNORECASE,
)
ADVISORY_TAIL_RE = re.compile(
    r";\s*[^;]*(?:strongly\s+recommended|recommended\s+background|will\s+be\s+given\s+preference|may\s+specify[^;]*recommended)[^;]*\.?$",
    re.IGNORECASE,
)
CONJ_MULTI_RE = re.compile(
    r"\b(?:and|plus|two|three|four|five|six|nine|twelve|15|24|30|45|60|6|9|12)\b",
    re.IGNORECASE,
)
SIGNED_OR_EXPLICIT_GRADE_RE = re.compile(
    r"(?<![A-Za-z0-9])(CR|TR|A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|F)(?![A-Za-z0-9])"
)
SINGLE_UNIFORM_GRADE_RE = re.compile(
    r"\b(?:minimum\s+grades?(?:\s+of)?|minimum\s+of(?:\s+a)?|at\s+least(?:\s+a)?|grade\s+of)\s+"
    r"(A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+)(?![A-Za-z0-9+\-])",
    re.IGNORECASE,
)
MANUAL_TRAILING_COURSE_RE = re.compile(rf"\b([A-Z]{{3,4}}\s+\d{{3}})\s*$")


def _load_corpus_and_known():
    corpus = load_corpus(DEFAULT_CORPUS_PATH)
    known = set(corpus["na_courses"])
    for entry in corpus["entries"]:
        known.update(entry["courses"])
    return corpus, known


def _walk(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def _grade_below(grade: str) -> str | None:
    if grade in GRADE_ORDER:
        idx = GRADE_ORDER.index(grade)
        if idx + 1 < len(GRADE_ORDER):
            return GRADE_ORDER[idx + 1]
    return None


def _has_marker_leak(ast: dict) -> bool:
    dumped = json.dumps(ast)
    return (
        "__GRADE_" in dumped
        or "__DECLINED_AT_LEAST_" in dumped
        or "\ue000" in dumped
    )


def _synthetic_dept_courses(depts: set[str], grade: str, levels=(100, 200, 300, 400)) -> dict[str, str]:
    taken: dict[str, str] = {}
    for dept in sorted(depts):
        for lvl in levels:
            taken[f"{dept} {lvl + 1}"] = grade
            taken[f"{dept} {lvl + 2}"] = grade
    return taken


def _parse_entry(entry: dict, known_courses: set[str]) -> tuple[dict, list[dict]]:
    courses = entry["courses"]
    eff_cc = courses[0] if len(courses) == 1 else None
    warnings: list[dict] = []
    ast = parse_prereq_to_ast(
        entry["raw"],
        course_code=eff_cc,
        known_courses=known_courses,
        warnings_out=warnings,
    )
    return ast, warnings


def _raw_has_alternative_or(raw: str) -> bool:
    text = _strip_editorial_notes(raw)
    text = ADVISORY_TAIL_RE.sub("", text).strip()
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-").replace("\u00ad", "")
    # Strip exclusion clauses, level 'or' chains, 'or better/higher/above/greater', and multi-dept 'or' lists.
    text = EXCLUSION_RE.sub("", text)
    text = re.sub(r"\bor\s+(?:better|higher|above|greater|equivalent)\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[1-9]00(?:\s*-?\s*level|-)?\s+or\s+[1-9]00\s*-?\s*level\b", "RANGE_LVL", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[1-9]00-\s+or\s+[1-9]00-\s*level\b", "RANGE_LVL", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:[A-Z]{3,4}\s*,\s*)+or\s+[A-Z]{3,4}\b(?!\s+\d{3})", "DEPT_LIST", text)
    text = re.sub(r"\b[A-Z]{3,4}\s+or\s+[A-Z]{3,4}\b(?!\s+\d{3})", "DEPT_LIST", text)
    text = re.sub(r"\band\s*/\s*or\b", "OR_SYM", text, flags=re.IGNORECASE)
    if re.search(r"\b(?:one|any|either)\s+of\b|\beither\b|\bOR_SYM\b", text, re.IGNORECASE):
        return True
    if re.search(r"\bor\b", text, re.IGNORECASE):
        return True
    if "/" in text:
        return True
    return False


def _build_witness(
    node: dict,
    reserved: set[str] | None = None,
    *,
    default_credits: float = 3.0,
) -> dict[str, str]:
    used = set(reserved) if reserved else set()
    witness: dict[str, str] = {}

    def _fresh_code(dept: str, lo: int, hi: int, exclude: set[str]) -> str:
        eff_lo = max(100, lo)
        eff_hi = min(999, hi)
        for num in range(eff_lo + 50, eff_hi + 1):
            cand = f"{dept} {num:03d}"
            if cand not in exclude and cand not in used and cand not in witness:
                return cand
        for num in range(eff_lo, eff_hi + 1):
            cand = f"{dept} {num:03d}"
            if cand not in exclude and cand not in used and cand not in witness:
                return cand
        raise AssertionError(f"Could not allocate fresh course for {dept} {eff_lo}-{eff_hi}")

    def _fill(curr: dict) -> None:
        t = curr.get("node_type")
        if t == "NONE":
            return
        if t == "COURSE_CHECK":
            code = curr["course_code"]
            req = curr.get("min_grade", "D")
            if code in witness:
                # Raise grade if needed.
                cur_g = witness[code]
                if req != "CR" and cur_g == "CR":
                    witness[code] = req
                elif req in GRADE_ORDER and cur_g in GRADE_ORDER:
                    if GRADE_ORDER.index(req) < GRADE_ORDER.index(cur_g):
                        witness[code] = req
            else:
                witness[code] = req
            used.add(code)
            return
        if t == "OR":
            for child in curr.get("children", []):
                if classify_ast(child) == "STRUCTURED":
                    _fill(child)
                    return
            raise AssertionError(f"No structured child in OR node: {curr}")
        if t == "AND":
            # Fill concrete COURSE_CHECK / OR children before wildcards so wildcards pick disjoint codes.
            children = curr.get("children", [])
            ordered = sorted(
                children,
                key=lambda c: 1 if c.get("node_type") in {"LEVEL_CHECK", "CREDIT_CHECK"} else 0,
            )
            for child in ordered:
                _fill(child)
            return
        if t == "AT_LEAST_N":
            count = int(curr["count"])
            picked = 0
            for child in curr.get("children", []):
                if picked >= count:
                    break
                if classify_ast(child) == "STRUCTURED":
                    _fill(child)
                    picked += 1
            assert picked >= count
            return
        if t == "LEVEL_CHECK":
            depts = curr.get("departments") or ["ZZZZ"]
            lo = int(curr.get("min_level", 100))
            hi = int(curr.get("max_level", 999))
            count = int(curr.get("count", 1))
            req = curr.get("min_grade", "D")
            excl = set(curr.get("exclude", []))
            for idx in range(count):
                dept = depts[idx % len(depts)]
                cand = _fresh_code(dept, lo, hi, excl)
                witness[cand] = req
                used.add(cand)
            return
        if t == "CREDIT_CHECK":
            depts = curr.get("departments") or ["ZZZZ"]
            lo = int(curr["min_level"]) if curr.get("min_level") is not None else 100
            hi = int(curr["max_level"]) if curr.get("max_level") is not None else 999
            min_cr = float(curr.get("min_credits", 0))
            req = curr.get("min_grade", "D")
            excl = set(curr.get("exclude", []))
            is_unscoped = not curr.get("departments") and curr.get("min_level") is None and curr.get("max_level") is None
            earned = len(witness) * default_credits if is_unscoped else 0.0
            idx = 0
            while earned < min_cr:
                dept = depts[idx % len(depts)]
                cand = _fresh_code(dept, lo, hi, excl)
                witness[cand] = req
                used.add(cand)
                earned += default_credits
                idx += 1
            return
        raise AssertionError(f"Cannot build witness for node type {t!r}: {curr}")

    _fill(node)
    return witness


def _is_clean_non_overlapping_and(node: dict) -> bool:
    return node.get("node_type") == "AND" and all(
        c.get("node_type") == "COURSE_CHECK" for c in node.get("children", [])
    )


def test_all_corpus_strings_classified_and_well_formed():
    corpus, known = _load_corpus_and_known()
    assert len(corpus["na_courses"]) == 561
    assert len(corpus["entries"]) == 1229

    for code in corpus["na_courses"]:
        assert parse_prereq_to_ast("N/A", course_code=code, known_courses=known) == {
            "node_type": "NONE"
        }

    for entry in corpus["entries"]:
        ast, warnings = _parse_entry(entry, known)
        cls = classify_ast(ast)
        assert cls in {"STRUCTURED", "MANUAL_APPROVAL"}, f"{entry['id']}: got {cls}"
        assert not _has_marker_leak(ast), f"{entry['id']}: marker leak in {ast}"
        if cls == "STRUCTURED":
            assert not any(
                w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in warnings
            ), f"{entry['id']}: STRUCTURED with AMBIGUOUS_PRECEDENCE"

        for node in _walk(ast):
            t = node.get("node_type")
            if t == "AT_LEAST_N":
                children = node["children"]
                assert 1 <= node["count"] <= len(children), f"{entry['id']}: bad AT_LEAST_N count"
                codes = [
                    c["course_code"]
                    for c in children
                    if c.get("node_type") == "COURSE_CHECK"
                ]
                assert len(codes) == len(set(codes)), f"{entry['id']}: duplicate AT_LEAST_N course"
            elif t == "LEVEL_CHECK":
                assert 1 <= node["count"] < 100, f"{entry['id']}: bad LEVEL_CHECK count"
                assert 100 <= node["min_level"] <= node["max_level"] <= 999
                assert not (set(node["departments"]) & NON_DEPT_WORDS)
            elif t == "CREDIT_CHECK":
                assert node["min_credits"] > 0, f"{entry['id']}: bad CREDIT_CHECK credits"
                assert not (set(node["departments"]) & NON_DEPT_WORDS)
            elif t == "COURSE_CHECK":
                dept = node["course_code"].split()[0]
                assert dept not in NON_DEPT_WORDS, f"{entry['id']}: stop-word dept {dept}"


def test_corpus_adversarial_zero_false_satisfy():
    corpus, known = _load_corpus_and_known()
    all_depts = collect_corpus_departments(corpus)

    for entry in corpus["entries"]:
        eid = entry["id"]
        raw = entry["raw"]
        ast, _ = _parse_entry(entry, known)
        raw_codes = sorted({f"{m.group(1)} {m.group(2)}" for m in COURSE_CODE_RE.finditer(raw)})
        entry_depts = {c.split()[0] for c in raw_codes} | (
            set(re.findall(r"\b([A-Z]{3,4})\b", raw)) & all_depts
        )

        # 1. Empty taken-set never satisfies
        assert evaluate_ast(ast, {})["satisfied"] is False, f"{eid}: empty satisfied"

        # 2. Failing / non-credit grades never satisfy
        all_probe_codes = set(raw_codes) | set(_synthetic_dept_courses(entry_depts or {"ZZZZ"}, "F"))
        for bad_grade in FAILING_GRADES:
            taken_bad = {c: bad_grade for c in all_probe_codes}
            assert evaluate_ast(ast, taken_bad)["satisfied"] is False, (
                f"{eid}: satisfied with {bad_grade}"
            )

        # 3. IP never satisfies in strict mode
        taken_ip = {c: "IP" for c in all_probe_codes}
        assert evaluate_ast(ast, taken_ip, allow_in_progress=False)["satisfied"] is False, (
            f"{eid}: satisfied with IP in strict mode"
        )

        # 4. Unrelated ZZZZ courses never satisfy except explicitly unscoped any-dept rules
        taken_unrelated = {"ZZZZ 101": "A+", "ZZZZ 201": "A+", "ZZZZ 301": "A+", "ZZZZ 401": "A+"}
        if eid in UNSCOPED_ANY_DEPT_IDS:
            if eid == "P0020":
                assert evaluate_ast(ast, {"ZZZZ 101": "A+", "ZZZZ 201": "A+", "ZZZZ 301": "A+"})["satisfied"] is False
            elif eid == "P0876":
                assert evaluate_ast(ast, {"ZZZZ 101": "A+"})["satisfied"] is False
        else:
            assert evaluate_ast(ast, taken_unrelated)["satisfied"] is False, (
                f"{eid}: unrelated ZZZZ courses satisfied {raw}"
            )

        # 5. Raw-text-derived single-course adversarial check on conjunctive multi-course entries
        if not _raw_has_alternative_or(raw) and CONJ_MULTI_RE.search(raw):
            raw_without_excl = EXCLUSION_RE.sub("", raw)
            req_raw_codes = sorted(
                {f"{m.group(1)} {m.group(2)}" for m in COURSE_CODE_RE.finditer(raw_without_excl)}
            )
            requires_multi = (
                len(req_raw_codes) >= 2
                or bool(
                    re.search(
                        r"\b(?:two|three|four|five|six|nine|twelve)\b(?!\s+credits?\b)",
                        raw_without_excl,
                        re.IGNORECASE,
                    )
                )
                or bool(
                    re.search(
                        r"\b(?:six|nine|twelve|6|9|12|15|24|30|45|60)\s+credits?\b",
                        raw_without_excl,
                        re.IGNORECASE,
                    )
                )
            )
            if requires_multi:
                singles = set(raw_codes) | set(_synthetic_dept_courses(entry_depts, "A+")) | {"ZZZZ 201"}
                for code in sorted(singles):
                    assert evaluate_ast(ast, {code: "A+"})["satisfied"] is False, (
                        f"{eid}: single course {code} satisfied conjunctive entry {raw}"
                    )

        # 6. Uniform leading grade-floor check (skip entries with separate ungraded OR/AND branches)
        raw_no_notes = (
            _strip_editorial_notes(raw)
            .replace("\u2013", "-")
            .replace("\u2014", "-")
            .replace("\u2212", "-")
            .replace("\u00ad", "")
        )
        lead_match = re.match(
            r"^\s*(?:a\s+)?(?:minimum\s+(?:grades?(?:\s+of)?|of(?:\s+a)?)|grades?(?:\s+of)?|at\s+least(?:\s+a)?)\s+"
            r"(A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+)(?![A-Za-z0-9+\-])",
            raw_no_notes,
            re.IGNORECASE,
        )
        explicit_grades = {
            m.group(1).upper()
            for m in SINGLE_UNIFORM_GRADE_RE.finditer(raw_no_notes)
        }
        other_grades = {
            m.group(1).upper()
            for m in re.finditer(r"(?<![A-Za-z0-9])(CR|TR|[A-D][+-]?)(?![A-Za-z0-9])", raw_no_notes)
            if m.group(1).upper() != "A" or not re.match(r"^\s+[a-z]", raw_no_notes[m.end():])
        }
        if (
            lead_match
            and len(explicit_grades) == 1
            and "CR" not in raw_no_notes
            and "credit in" not in raw_no_notes.lower()
            and not re.search(r"\b(?:D|D\+|TR)\b", raw_no_notes)
        ):
            req_g = next(iter(explicit_grades))
            if other_grades <= {req_g, "A"} or (req_g == "A" and other_grades <= {"A"}):
                below = _grade_below(req_g)
                if below is not None:
                    taken_below = {c: below for c in all_probe_codes}
                    assert evaluate_ast(ast, taken_below)["satisfied"] is False, (
                        f"{eid}: grade {below} satisfied uniform {req_g} rule: {raw}"
                    )

        # 7. Exclusion check: excluded courses alone never satisfy (even with required non-wildcard courses)
        excl_codes: list[str] = []
        for m in EXCLUSION_RE.finditer(raw):
            excl_codes.extend(f"{cm.group(1)} {cm.group(2)}" for cm in COURSE_CODE_RE.finditer(m.group(1)))
        if excl_codes:
            req_non_wc: dict[str, str] = {}
            if ast.get("node_type") == "AND":
                for ch in ast["children"]:
                    if ch.get("node_type") == "COURSE_CHECK":
                        req_non_wc[ch["course_code"]] = "A+"
            for ec in excl_codes:
                probe = dict(req_non_wc)
                probe[ec] = "A+"
                assert evaluate_ast(ast, probe)["satisfied"] is False, (
                    f"{eid}: excluded course {ec} satisfied {raw}"
                )

        # 8. Partial-MANUAL invariants
        if ast.get("node_type") == "AND" and any(
            ch.get("node_type") == "MANUAL_APPROVAL" for ch in ast.get("children", [])
        ):
            full_probe = {c: "A+" for c in raw_codes}
            for d in entry_depts or {"ZZZZ"}:
                for i in range(1, 11):
                    full_probe[f"{d} {100 + i}"] = "A+"
                    full_probe[f"{d} {200 + i}"] = "A+"
                    full_probe[f"{d} {300 + i}"] = "A+"
                    full_probe[f"{d} {400 + i}"] = "A+"
            assert evaluate_ast(ast, full_probe)["satisfied"] is False, (
                f"{eid}: AND with MANUAL_APPROVAL was satisfied by {full_probe}"
            )
        if ast.get("node_type") == "OR" and ";" not in raw:
            children = ast.get("children", [])
            has_man = any(ch.get("node_type") == "MANUAL_APPROVAL" for ch in children)
            has_struct = any(classify_ast(ch) == "STRUCTURED" for ch in children)
            if has_man and has_struct:
                for idx in range(len(children) - 1):
                    ch = children[idx]
                    if ch.get("node_type") == "MANUAL_APPROVAL":
                        if MANUAL_TRAILING_COURSE_RE.search(ch.get("raw_text", "").strip()):
                            next_ch = children[idx + 1]
                            assert (
                                next_ch.get("node_type") == "COURSE_CHECK"
                                and next_ch.get("min_grade") != "D"
                                and _strip_leading_grade_scope(raw)[0] is None
                            ), f"{eid}: OR split MANUAL ending in course code: {raw}"


def test_every_structured_corpus_entry_satisfiable_and_minimal_adversarial():
    corpus, known = _load_corpus_and_known()
    structured_count = 0

    for entry in corpus["entries"]:
        eid = entry["id"]
        ast, _ = _parse_entry(entry, known)
        if classify_ast(ast) != "STRUCTURED":
            continue
        structured_count += 1

        witness = _build_witness(ast)
        assert evaluate_ast(ast, witness)["satisfied"] is True, (
            f"{eid}: witness {witness} failed AST {ast}"
        )

        # Drop-one check for direct AND children
        if ast.get("node_type") == "AND":
            for child in ast["children"]:
                child_w = _build_witness(child)
                reduced = {k: v for k, v in witness.items() if k not in child_w}
                # Only assert when dropping child_w removes every course satisfying child
                if evaluate_ast(child, reduced)["satisfied"] is False:
                    assert evaluate_ast(ast, reduced)["satisfied"] is False, (
                        f"{eid}: dropping child {child} still satisfied {ast}"
                    )
        elif ast.get("node_type") == "AT_LEAST_N":
            count = int(ast["count"])
            keys = sorted(witness.keys())
            assert evaluate_ast(ast, {k: witness[k] for k in keys[: count - 1]})["satisfied"] is False
        elif ast.get("node_type") == "LEVEL_CHECK":
            count = int(ast["count"])
            keys = sorted(witness.keys())
            assert evaluate_ast(ast, {k: witness[k] for k in keys[: count - 1]})["satisfied"] is False
            if ast["departments"]:
                assert evaluate_ast(ast, {f"ZZZZ {ast['min_level'] + 1}": "A+"})["satisfied"] is False
            if ast["min_level"] > 100:
                wrong_dept = ast["departments"][0] if ast["departments"] else "ZZZZ"
                assert evaluate_ast(ast, {f"{wrong_dept} 101": "A+"})["satisfied"] is False
            if ast["max_level"] < 999:
                wrong_dept = ast["departments"][0] if ast["departments"] else "ZZZZ"
                assert evaluate_ast(ast, {f"{wrong_dept} {ast['max_level'] + 1}": "A+"})["satisfied"] is False
            for ec in ast.get("exclude", []):
                assert evaluate_ast(ast, {ec: "A+"})["satisfied"] is False
            if ast["min_grade"] not in {"D", "CR"}:
                below = _grade_below(ast["min_grade"])
                assert below is not None
                assert evaluate_ast(ast, {k: below for k in witness})["satisfied"] is False
        elif ast.get("node_type") == "CREDIT_CHECK":
            keys = sorted(witness.keys())
            assert evaluate_ast(ast, {k: witness[k] for k in keys[:-1]})["satisfied"] is False
            for ec in ast.get("exclude", []):
                assert evaluate_ast(ast, {ec: "A+"})["satisfied"] is False
            if ast["min_grade"] not in {"D", "CR"}:
                below = _grade_below(ast["min_grade"])
                assert below is not None
                assert evaluate_ast(ast, {k: below for k in witness})["satisfied"] is False

    audit = json.loads(DEFAULT_AUDIT_PATH.read_text(encoding="utf-8"))
    assert structured_count == audit["summary"]["distinct_strings"]["structured"]


REPRO_CLOSED_CASES = [
    ("P0003", {"ACCT 255": "A+"}),
    ("P0086", {"BICM 320": "A+"}),
    ("P0105", {"CLAS 208": "A+"}),
    ("P0139", {"ENGL 267": "A+"}),
    ("P0169", {"PHYS 126": "A+"}),
    ("P0170", {"PHYS 126": "A+"}),
    ("P0205", {"SOCI 315": "A+"}),
    ("P0271", {"ENGL 288": "C-", "ENGL 205": "C-", "ENGL 206": "C-"}),
    ("P0283", {"STAT 161": "A+"}),
    ("P0288", {"BCSC 301": "A+"}),
    ("P0455", {"ECCS 265": "A+"}),
    ("P0486", {"ENGL 102": "A+"}),
    ("P0487", {"ENGL 102": "A+"}),
    ("P0567", {"PSYC 315": "A+"}),
    ("P0569", {"ACCT 322": "A+"}),
    ("P0595", {"MUSC 104": "A+"}),
    ("P0729", {"BCSC 411": "A+"}),
    ("P0774", {"HLST 354": "A+"}),
    ("P0796", {"NURS 341": "A+"}),
    ("P0814", {"NURS 344": "A+"}),
    ("P0882", {"PSYC 241": "A+"}),
    ("P0911", {"HIST 205": "A+"}),
    ("P0912", {"HIST 211": "A+"}),
    ("P0931", {"BIOL 207": "A+"}),
    ("P0964", {"ENGL 102": "A+"}),
    ("P0971", {"MATH 120": "A+"}),
    ("P0992", {"STAT 161": "A+"}),
    ("P1010", {"SOCI 227": "A+"}),
    ("P1015", {"STAT 252": "A+"}),
    ("P1017", {"STAT 265": "A+"}),
    ("P1040", {"MATH 114": "A+", "CMPT 200": "A+"}),
    ("P1044", {"MATH 125": "A+"}),
    ("P1046", {"BIOL 208": "A+"}),
    ("P1049", {"STAT 151": "A+"}),
    ("P1072", {"NURS 380": "A+"}),
    ("P1096", {"ORGA 101": "A+"}),
    ("P1111", {"PHYS 020": "A+"}),
    ("P1124", {"PSSC 122": "A+"}),
    ("P1142", {"SCIE 010": "A+"}),
]


@pytest.mark.parametrize("entry_id,adversarial_taken", REPRO_CLOSED_CASES)
def test_previously_false_satisfying_corpus_entries_closed(entry_id, adversarial_taken):
    corpus, known = _load_corpus_and_known()
    by_id = {e["id"]: e for e in corpus["entries"]}
    entry = by_id[entry_id]
    ast, _ = _parse_entry(entry, known)
    assert evaluate_ast(ast, adversarial_taken)["satisfied"] is False, (
        f"{entry_id} falsely satisfied by {adversarial_taken}: {entry['raw']}"
    )


def test_disjoint_corpus_entries_accept_valid_distinct_sets():
    corpus, known = _load_corpus_and_known()
    by_id = {e["id"]: e for e in corpus["entries"]}

    ast_964, _ = _parse_entry(by_id["P0964"], known)
    assert evaluate_ast(ast_964, {"ENGL 102": "C-", "ENGL 103": "C-"})["satisfied"] is True

    ast_486, _ = _parse_entry(by_id["P0486"], known)
    assert evaluate_ast(ast_486, {"ENGL 102": "D", "ENGL 103": "D"})["satisfied"] is True
    assert evaluate_ast(ast_486, {"ENGL 102": "D", "BCSC 100": "D"})["satisfied"] is True

    ast_271, _ = _parse_entry(by_id["P0271"], known)
    assert evaluate_ast(
        ast_271,
        {"ENGL 288": "C-", "ENGL 205": "C-", "ENGL 206": "C-", "ENGL 207": "C-"},
    )["satisfied"] is True
    assert evaluate_ast(
        ast_271,
        {"ENGL 288": "C-", "BCSC 205": "C-", "ENGL 205": "C-", "ENGL 206": "C-"},
    )["satisfied"] is True
