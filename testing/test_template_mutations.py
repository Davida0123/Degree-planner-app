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
    evaluate_ast,
    parse_prereq_to_ast,
)
from testing.test_corpus_acceptance import (
    GRADE_ORDER,
    _build_witness,
    _grade_below,
    _has_marker_leak,
    _raw_has_alternative_or,
)

OVERRIDE_ENTRY_ID = "P0108"
GRADE_TOKEN_SWAP_RE = re.compile(
    r"(?<![A-Za-z0-9])(C-|C\+|B-|B\+|A-|A\+|D\+|(?<=of )C|(?<=of )B|(?<=of )D|(?<=of )A|(?<=of )CR|(?<=a )C-|(?<=minimum )C-)(?![A-Za-z0-9])"
)
INT_TO_WORD = {
    0: "zero",
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    20: "twenty",
}


def _load_fixtures():
    corpus = load_corpus(DEFAULT_CORPUS_PATH)
    audit = json.loads(DEFAULT_AUDIT_PATH.read_text(encoding="utf-8"))
    known = set(corpus["na_courses"])
    for entry in corpus["entries"]:
        known.update(entry["courses"])
    depts = sorted(collect_corpus_departments(corpus))
    return corpus, audit, known, depts


def _map_ast(node: dict, dept_map: dict[str, str], course_map: dict[str, str]) -> dict:
    t = node.get("node_type")
    if t == "COURSE_CHECK":
        return {
            **node,
            "course_code": course_map.get(node["course_code"], node["course_code"]),
        }
    if t in {"LEVEL_CHECK", "CREDIT_CHECK"}:
        return {
            **node,
            "departments": [dept_map.get(d, d) for d in node.get("departments", [])],
            "exclude": [course_map.get(c, c) for c in node.get("exclude", [])],
        }
    if t in {"AND", "OR", "AT_LEAST_N"}:
        return {
            **node,
            "children": [_map_ast(c, dept_map, course_map) for c in node.get("children", [])],
        }
    return dict(node)


def _walk(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def _swap_courses_and_depts(raw: str, dept_map: dict[str, str], all_depts: list[str]) -> tuple[str, dict[str, str]]:
    course_map: dict[str, str] = {}

    def _repl_course(match: re.Match) -> str:
        orig_dept, orig_num = match.group(1), match.group(2)
        orig_code = f"{orig_dept} {orig_num}"
        if orig_code not in course_map:
            new_dept = dept_map.get(orig_dept, "MARK")
            num_val = int(orig_num)
            new_num = num_val + 1 if (num_val % 100) < 99 else num_val - 1
            course_map[orig_code] = f"{new_dept} {new_num:03d}"
        return course_map[orig_code]

    mutated = COURSE_CODE_RE.sub(_repl_course, raw)
    # Also map omitted-department course numbers in chains like "ECCS 301 and 302" or "THPR 221, 222, 223 and 224".
    omitted_chain_re = re.compile(
        r"\b([A-Z]{3,4})\s+(\d{3})((?:\s*(?:,\s*(?i:and|or)\b|,|/|\b(?i:and|or)\b)\s*\d{3}(?![A-Za-z0-9]|\s*-?\s*(?i:level)\b|\s+(?i:credits?\b)))+)"
    )
    inv_dept = {v: k for k, v in dept_map.items()}
    def _record_omitted(match: re.Match) -> str:
        new_dept = match.group(1)
        orig_dept = inv_dept.get(new_dept, new_dept)
        rest = match.group(3)
        for nm in re.finditer(r"\b(\d{3})\b", rest):
            orig_code = f"{orig_dept} {nm.group(1)}"
            course_map[orig_code] = f"{new_dept} {nm.group(1)}"
        return match.group(0)
    omitted_chain_re.sub(_record_omitted, mutated)
    dept_re = re.compile(
        r"\b(" + "|".join(re.escape(d) for d in sorted(all_depts, key=lambda x: (-len(x), x))) + r")\b(?!\s+\d{3})"
    )
    mutated = dept_re.sub(lambda m: dept_map.get(m.group(1), m.group(1)), mutated)
    return mutated, course_map


def test_course_and_department_swaps_across_all_templates():
    _, audit, known, all_depts = _load_fixtures()
    assert len(audit["templates"]) == 493
    dept_cycle = {d: all_depts[(i + 7) % len(all_depts)] for i, d in enumerate(all_depts)}
    # Verify MARK participates in the cycle and no stop word is introduced.
    assert "MARK" in dept_cycle.values()
    assert not (set(dept_cycle.values()) & NON_DEPT_WORDS)

    for tmpl in audit["templates"]:
        ex = tmpl["examples"][0]
        eid = ex["id"]
        raw = ex["raw"]
        eff_cc = ex["courses"][0] if len(ex["courses"]) == 1 else None
        base_ast = parse_prereq_to_ast(raw, course_code=eff_cc, known_courses=known)
        base_cls = classify_ast(base_ast)

        mutated_raw, course_map = _swap_courses_and_depts(raw, dept_cycle, all_depts)
        if mutated_raw == raw:
            continue

        mut_warnings: list[dict] = []
        mut_ast = parse_prereq_to_ast(mutated_raw, warnings_out=mut_warnings)
        mut_cls = classify_ast(mut_ast)
        assert not _has_marker_leak(mut_ast), f"{eid}: marker leak in {mut_ast}"
        assert evaluate_ast(mut_ast, {})["satisfied"] is False

        if eid == OVERRIDE_ENTRY_ID:
            # Mutating CMPT 272 bypasses the curated by_raw override -> must fail closed!
            assert mut_ast["node_type"] == "MANUAL_APPROVAL"
            assert any(w["kind"] == "AMBIGUOUS_PRECEDENCE" for w in mut_warnings)
            first_mut = next(iter(course_map.values()))
            assert evaluate_ast(mut_ast, {first_mut: "A+"})["satisfied"] is False
            continue

        if base_cls == "STRUCTURED":
            assert mut_cls == "STRUCTURED", (
                f"{eid}: STRUCTURED -> {mut_cls} on swap:\n  base={raw}\n  mut={mutated_raw}\n  ast={mut_ast}"
            )
            expected_ast = _map_ast(base_ast, dept_cycle, course_map)
            assert mut_ast == expected_ast, (
                f"{eid}: AST drift on swap:\n  expected={expected_ast}\n  actual={mut_ast}"
            )
            witness = _build_witness(mut_ast)
            assert evaluate_ast(mut_ast, witness)["satisfied"] is True
            if mut_ast.get("node_type") == "AND" and len(mut_ast["children"]) >= 2:
                first_w = _build_witness(mut_ast["children"][0])
                reduced = {k: v for k, v in witness.items() if k not in first_w}
                if not evaluate_ast(mut_ast["children"][0], reduced)["satisfied"]:
                    assert evaluate_ast(mut_ast, reduced)["satisfied"] is False

            # Lightweight x00 course-number swap (e.g., 200/300/400/100) without colliding.
            first_cc = COURSE_CODE_RE.search(raw)
            if first_cc is not None:
                orig_dept, orig_num = first_cc.group(1), first_cc.group(2)
                orig_code = f"{orig_dept} {orig_num}"
                target_num = next(
                    (cand for cand in ("200", "300", "400", "100") if re.search(rf"\b{cand}\b", raw) is None),
                    None,
                )
                if target_num is not None:
                    x00_code = f"{orig_dept} {target_num}"
                    x00_raw = re.sub(rf"\b{re.escape(orig_dept)}\s+{orig_num}\b", x00_code, raw)
                    x00_ast = parse_prereq_to_ast(x00_raw)
                    assert not _has_marker_leak(x00_ast), f"{eid}: marker leak in x00 swap {x00_ast}"
                    assert classify_ast(x00_ast) == "STRUCTURED", (
                        f"{eid}: STRUCTURED -> {classify_ast(x00_ast)} on x00 swap:\n"
                        f"  base={raw}\n  x00={x00_raw}\n  ast={x00_ast}"
                    )
                    expected_x00 = _map_ast(base_ast, {}, {orig_code: x00_code})
                    assert x00_ast == expected_x00, (
                        f"{eid}: AST drift on x00 swap:\n  expected={expected_x00}\n  actual={x00_ast}"
                    )
                    x00_witness = _build_witness(x00_ast)
                    assert evaluate_ast(x00_ast, x00_witness)["satisfied"] is True
                    assert evaluate_ast(x00_ast, {})["satisfied"] is False
        else:
            assert mut_cls == "MANUAL_APPROVAL", (
                f"{eid}: MANUAL_APPROVAL upgraded to {mut_cls} on swap:\n  base={raw}\n  mut={mutated_raw}"
            )
            if not _raw_has_alternative_or(mutated_raw) and len(course_map) >= 2:
                for mc in course_map.values():
                    assert evaluate_ast(mut_ast, {mc: "A+"})["satisfied"] is False


def test_grade_swaps_across_all_graded_templates():
    _, audit, known, _ = _load_fixtures()

    for tmpl in audit["templates"]:
        ex = tmpl["examples"][0]
        eid = ex["id"]
        raw = ex["raw"]
        if not GRADE_TOKEN_SWAP_RE.search(raw):
            continue
        eff_cc = ex["courses"][0] if len(ex["courses"]) == 1 else None
        base_ast = parse_prereq_to_ast(raw, course_code=eff_cc, known_courses=known)
        base_cls = classify_ast(base_ast)

        # Valid grade swaps on structured templates (skip override P0108 which becomes AMBIGUOUS)
        if base_cls == "STRUCTURED" and eid != OVERRIDE_ENTRY_ID:
            for new_grade in ("A+", "A", "B+", "C", "CR"):
                mut_raw = GRADE_TOKEN_SWAP_RE.sub(new_grade, raw)
                if mut_raw == raw:
                    continue
                mut_ast = parse_prereq_to_ast(mut_raw)
                assert classify_ast(mut_ast) == "STRUCTURED", (
                    f"{eid}: grade swap to {new_grade} failed: {mut_raw} -> {mut_ast}"
                )
                assert not _has_marker_leak(mut_ast)
                grades_in_ast = {n["min_grade"] for n in _walk(mut_ast) if "min_grade" in n}
                assert new_grade in grades_in_ast
                witness = _build_witness(mut_ast)
                assert evaluate_ast(mut_ast, witness)["satisfied"] is True
                if new_grade in {"A", "B+", "C"} and "D" not in grades_in_ast and "CR" not in grades_in_ast:
                    below = _grade_below(new_grade)
                    assert below is not None
                    assert evaluate_ast(mut_ast, {k: below for k in witness})["satisfied"] is False

        # Invalid grade swaps on ALL graded templates (including MANUAL_APPROVAL & P0108)
        for bad_grade in ("D-", "70%", "B plus", "C-minus"):
            mut_raw = GRADE_TOKEN_SWAP_RE.sub(bad_grade, raw)
            if mut_raw == raw:
                continue
            mut_ast = parse_prereq_to_ast(mut_raw)
            assert not _has_marker_leak(mut_ast)
            if base_cls == "STRUCTURED" and eid != OVERRIDE_ENTRY_ID:
                # For multi-branch OR templates where only one branch had a grade (e.g. P1048),
                # the mutated branch must fail closed to MANUAL_APPROVAL.
                has_manual = any(n.get("node_type") == "MANUAL_APPROVAL" for n in _walk(mut_ast))
                assert has_manual, (
                    f"{eid}: invalid grade {bad_grade} did not fail closed:\n  mut={mut_raw}\n  ast={mut_ast}"
                )
            # Probe courses that live inside any MANUAL_APPROVAL branch (never untouched OR branches).
            manual_courses = {
                f"{m.group(1)} {m.group(2)}"
                for n in _walk(mut_ast)
                if n.get("node_type") == "MANUAL_APPROVAL"
                for m in COURSE_CODE_RE.finditer(n.get("raw_text", ""))
            }
            if manual_courses:
                if mut_ast.get("node_type") == "MANUAL_APPROVAL":
                    assert evaluate_ast(mut_ast, {c: "A+" for c in manual_courses})["satisfied"] is False
                    assert evaluate_ast(mut_ast, {c: "D" for c in manual_courses})["satisfied"] is False
                elif mut_ast.get("node_type") == "OR":
                    # Only probe courses exclusive to MANUAL branches.
                    struct_courses = {
                        n["course_code"]
                        for ch in mut_ast["children"]
                        if classify_ast(ch) == "STRUCTURED"
                        for n in _walk(ch)
                        if n.get("node_type") == "COURSE_CHECK"
                    }
                    isolated = manual_courses - struct_courses
                    if isolated:
                        assert evaluate_ast(mut_ast, {c: "A+" for c in isolated})["satisfied"] is False
                        assert evaluate_ast(mut_ast, {c: "D" for c in isolated})["satisfied"] is False


def test_count_credit_and_level_swaps_across_relevant_templates():
    _, audit, known, _ = _load_fixtures()

    aln_tested = 0
    credit_tested = 0
    level_tested = 0

    for tmpl in audit["templates"]:
        ex = tmpl["examples"][0]
        raw = ex["raw"]
        eff_cc = ex["courses"][0] if len(ex["courses"]) == 1 else None
        base_ast = parse_prereq_to_ast(raw, course_code=eff_cc, known_courses=known)
        if classify_ast(base_ast) != "STRUCTURED":
            continue

        # AT_LEAST_N mutations
        aln_nodes = [n for n in _walk(base_ast) if n.get("node_type") == "AT_LEAST_N"]
        if aln_nodes:
            aln_tested += 1
            aln = aln_nodes[0]
            m_count = len(aln["children"])
            count_re = re.compile(r"\b(two|three|four|2|3|4)(?=\s+(?:of|from|courses?)\b)", re.IGNORECASE)
            if count_re.search(raw):
                # Valid counts: 2, 3 (if <= m), m
                for new_n in sorted({2, min(3, m_count), m_count}):
                    mut_raw = count_re.sub(INT_TO_WORD.get(new_n, str(new_n)), raw, count=1)
                    mut_ast = parse_prereq_to_ast(mut_raw)
                    assert classify_ast(mut_ast) == "STRUCTURED"
                    mut_aln = next(n for n in _walk(mut_ast) if n.get("node_type") == "AT_LEAST_N")
                    assert mut_aln["count"] == new_n
                    w = _build_witness(mut_ast)
                    assert evaluate_ast(mut_ast, w)["satisfied"] is True
                    if base_ast.get("node_type") == "AT_LEAST_N":
                        keys = sorted(w.keys())
                        assert evaluate_ast(mut_ast, {k: w[k] for k in keys[: new_n - 1]})["satisfied"] is False
                # Invalid counts: 0, zero, 1, m+1, twenty
                for bad_tok in ("0", "zero", "1", str(m_count + 1), "twenty"):
                    mut_raw = count_re.sub(bad_tok, raw, count=1)
                    mut_ast = parse_prereq_to_ast(mut_raw)
                    assert classify_ast(mut_ast) == "MANUAL_APPROVAL", (
                        f"AT_LEAST_N invalid count {bad_tok} did not fail closed: {mut_raw}"
                    )
                    if base_ast.get("node_type") == "AT_LEAST_N":
                        first_c = aln["children"][0]["course_code"]
                        assert evaluate_ast(mut_ast, {first_c: "A+"})["satisfied"] is False
                # Duplicate course code in AT_LEAST_N fails closed
                if m_count >= 2:
                    c0 = aln["children"][0]["course_code"]
                    c1 = aln["children"][1]["course_code"]
                    dup_raw = raw.replace(c1, c0, 1)
                    dup_ast = parse_prereq_to_ast(dup_raw)
                    assert classify_ast(dup_ast) == "MANUAL_APPROVAL"
                    assert evaluate_ast(dup_ast, {c0: "A+"})["satisfied"] is False

        # CREDIT_CHECK mutations
        cr_nodes = [n for n in _walk(base_ast) if n.get("node_type") == "CREDIT_CHECK"]
        if cr_nodes:
            credit_tested += 1
            cr_re = re.compile(r"\b(\d+(?:\.\d+)?|three|six|nine|twelve)\s+(credits?)\b", re.IGNORECASE)
            if cr_re.search(raw):
                for valid_cr in ("3", "6", "9", "1.5", "30"):
                    mut_raw = cr_re.sub(rf"{valid_cr} \2", raw, count=1)
                    mut_ast = parse_prereq_to_ast(mut_raw)
                    assert classify_ast(mut_ast) == "STRUCTURED", f"Credit swap failed: {mut_raw}"
                    mut_cr = next(n for n in _walk(mut_ast) if n.get("node_type") == "CREDIT_CHECK")
                    assert mut_cr["min_credits"] == float(valid_cr)
                    if base_ast.get("node_type") == "CREDIT_CHECK":
                        w = _build_witness(mut_ast)
                        assert evaluate_ast(mut_ast, w)["satisfied"] is True
                        if float(valid_cr) >= 3.0:
                            keys = sorted(w.keys())
                            assert evaluate_ast(mut_ast, {k: w[k] for k in keys[:-1]})["satisfied"] is False
                for bad_cr in ("0", "zero"):
                    mut_raw = cr_re.sub(rf"{bad_cr} \2", raw, count=1)
                    mut_ast = parse_prereq_to_ast(mut_raw)
                    assert classify_ast(mut_ast) == "MANUAL_APPROVAL", f"Bad credit {bad_cr} did not fail closed: {mut_raw}"

        # LEVEL_CHECK mutations
        lvl_nodes = [n for n in _walk(base_ast) if n.get("node_type") == "LEVEL_CHECK"]
        if lvl_nodes:
            level_tested += 1
            lvl_re = re.compile(r"\b([1-9]00)(?=\s*-\s*level\b|\s+level\b)", re.IGNORECASE)
            if lvl_re.search(raw) and base_ast.get("node_type") == "LEVEL_CHECK":
                is_single_level = base_ast["min_level"] == base_ast["max_level"] - 99
                if is_single_level:
                    for new_lvl in ("100", "200", "300", "400"):
                        mut_raw = lvl_re.sub(new_lvl, raw, count=1)
                        mut_ast = parse_prereq_to_ast(mut_raw)
                        assert classify_ast(mut_ast) == "STRUCTURED"
                        w = _build_witness(mut_ast)
                        assert evaluate_ast(mut_ast, w)["satisfied"] is True
                # Invalid levels fail closed
                for bad_lvl in ("000", "300-200"):
                    mut_raw = lvl_re.sub(bad_lvl, raw, count=1)
                    mut_ast = parse_prereq_to_ast(mut_raw)
                    assert classify_ast(mut_ast) == "MANUAL_APPROVAL", f"Bad level {bad_lvl} did not fail closed: {mut_raw}"
                # Non-contiguous swap on single-level template
                if is_single_level and "or" not in raw.lower():
                    nc_raw = lvl_re.sub("100- or 300", raw, count=1)
                    nc_ast = parse_prereq_to_ast(nc_raw)
                    dept = base_ast["departments"][0] if base_ast["departments"] else "ZZZZ"
                    if base_ast["count"] == 1:
                        assert nc_ast.get("node_type") == "OR"
                        assert evaluate_ast(nc_ast, {f"{dept} 201": "A+"})["satisfied"] is False
                        assert evaluate_ast(nc_ast, {f"{dept} 101": "A+"})["satisfied"] is True
                    else:
                        # Non-contiguous discrete levels with count > 1 intentionally fail closed.
                        assert classify_ast(nc_ast) == "MANUAL_APPROVAL"
                        assert evaluate_ast(nc_ast, {f"{dept} 201": "A+"})["satisfied"] is False
            # Invalid count mutation on quantified LEVEL_CHECK
            lvl_cnt_re = re.compile(r"\b(one|two|three|four|five|six)\s+(?=[1-9]00\s*-?\s*level\b)", re.IGNORECASE)
            if lvl_cnt_re.search(raw) and base_ast.get("node_type") == "LEVEL_CHECK":
                for bad_cnt in ("0", "zero", "100"):
                    mut_raw = lvl_cnt_re.sub(f"{bad_cnt} ", raw, count=1)
                    mut_ast = parse_prereq_to_ast(mut_raw)
                    assert classify_ast(mut_ast) == "MANUAL_APPROVAL"

    # Explicit same-dept AND wildcard duplicate-course mutation
    ast_same_dept = parse_prereq_to_ast(
        "Minimum grades of C- in a 200-level CHEM course and a 200-level CHEM course."
    )
    assert evaluate_ast(ast_same_dept, {"CHEM 201": "A+"})["satisfied"] is False
    assert evaluate_ast(ast_same_dept, {"CHEM 201": "C-", "CHEM 202": "C-"})["satisfied"] is True

    assert aln_tested >= 6
    assert credit_tested >= 20
    assert level_tested >= 40


@pytest.mark.parametrize(
    "raw,probe",
    [
        ("CMPT 101 and CMPT 103 or CMPT 200", {"CMPT 200": "A+"}),
        ("At least 2 of CMPT 101, CMPT 103, or topics courses", {"CMPT 101": "A+"}),
        ("Minimum grade of 75% in CMPT 101 or CMPT 103", {"CMPT 103": "A+"}),
        ("Minimum grade of C-minus in CMPT 101 or CMPT 103", {"CMPT 103": "A+"}),
        ("Minimum grade of B plus in CMPT 101 or CMPT 103", {"CMPT 103": "A+"}),
        ("Minimum grade of D- in CMPT 101 or CMPT 103", {"CMPT 103": "A+"}),
        ("a 200-300-400 level CMPT course", {"CMPT 201": "A+"}),
        ("a 300/100-level CMPT course", {"CMPT 301": "A+"}),
        ("3 credits of ENGL not including creative writing or ENGL 108", {"ENGL 108": "A+"}),
        ("0 credits of CMPT", {"CMPT 101": "A+"}),
        ("0 300-level CMPT courses", {"CMPT 301": "A+"}),
        ("Two courses in ANTH or SOCI", {"ANTH 101": "A+", "SOCI 101": "A+"}),
    ],
)
def test_out_of_corpus_synthetic_shapes_fail_closed(raw, probe):
    ast = parse_prereq_to_ast(raw)
    assert ast["node_type"] == "MANUAL_APPROVAL"
    assert evaluate_ast(ast, probe)["satisfied"] is False
