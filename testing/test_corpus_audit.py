import json

import pytest

from ingest.corpus_audit import (
    CORPUS_SCHEMA_VERSION,
    DEFAULT_AUDIT_PATH,
    DEFAULT_CORPUS_PATH,
    abstract_template,
    audit_corpus,
    build_catalog_from_corpus,
    extract_corpus,
    load_corpus,
    main,
    write_json,
)


def test_extract_corpus_dedupes_sorts_and_preserves_unicode():
    catalog = {
        "ZOOL 101": {"Prerequisites": "N/A"},
        "ACCT 100": {"Prerequisites": "n/a"},
        "ACCT 101": {"Prerequisites": "   "},
        "ACCT 102": {"Prerequisites": None},
        "CMPT 200": {"Prerequisites": "CMPT 101."},
        "CMPT 201": {"Prerequisites": "CMPT 101."},
        "CHEM 380": {"Prerequisites": "A minimum grade of C\u2013 in CHEM 211."},
        "ECON 489": {"Prerequisites": "A minimum grade of C\u00ad- in ECON 389."},
        "ENGL 086": {"Prerequisites": "IELTS 5\ua4f85."},
    }

    corpus = extract_corpus(
        catalog,
        snapshot_date="2026-08-11",
        catalog_year="2026-2027",
        snapshot_mtime_utc="2026-08-11T23:51:22Z",
        snapshot_sha256="abc123",
        catalog_year_source="test source",
    )

    assert corpus["schema_version"] == CORPUS_SCHEMA_VERSION
    assert corpus["source"]["snapshot_date"] == "2026-08-11"
    assert corpus["source"]["catalog_year"] == "2026-2027"
    assert corpus["source"]["snapshot_mtime_utc"] == "2026-08-11T23:51:22Z"
    assert corpus["source"]["snapshot_sha256"] == "abc123"
    assert corpus["source"]["catalog_year_source"] == "test source"
    assert corpus["stats"] == {
        "total_courses": 9,
        "na_courses": 4,
        "non_na_courses": 5,
        "distinct_prereq_strings": 4,
    }
    assert corpus["na_courses"] == ["ACCT 100", "ACCT 101", "ACCT 102", "ZOOL 101"]
    assert [e["id"] for e in corpus["entries"]] == ["P0001", "P0002", "P0003", "P0004"]
    raws = [e["raw"] for e in corpus["entries"]]
    assert raws == sorted(raws)
    by_raw = {e["raw"]: e["courses"] for e in corpus["entries"]}
    assert by_raw["CMPT 101."] == ["CMPT 200", "CMPT 201"]
    assert "C\u2013" in next(r for r in raws if "CHEM 211" in r)
    assert "C\u00ad-" in next(r for r in raws if "ECON 389" in r)
    assert "5\ua4f85" in next(r for r in raws if "IELTS" in r)


def test_build_catalog_from_corpus_roundtrip_and_duplicate_rejection():
    corpus = {
        "na_courses": ["ACCT 100"],
        "entries": [
            {"id": "P0001", "raw": "CMPT 101.", "courses": ["CMPT 200", "CMPT 201"]},
        ],
    }
    assert build_catalog_from_corpus(corpus) == {
        "ACCT 100": {"Prerequisites": "N/A"},
        "CMPT 200": {"Prerequisites": "CMPT 101."},
        "CMPT 201": {"Prerequisites": "CMPT 101."},
    }

    dup_across_na = {
        "na_courses": ["CMPT 200"],
        "entries": [{"id": "P0001", "raw": "CMPT 101.", "courses": ["CMPT 200"]}],
    }
    with pytest.raises(ValueError, match="Duplicate course code"):
        build_catalog_from_corpus(dup_across_na)

    dup_across_entries = {
        "na_courses": [],
        "entries": [
            {"id": "P0001", "raw": "CMPT 101.", "courses": ["CMPT 200"]},
            {"id": "P0002", "raw": "CMPT 103.", "courses": ["CMPT 200"]},
        ],
    }
    with pytest.raises(ValueError, match="Duplicate course code"):
        build_catalog_from_corpus(dup_across_entries)


def test_abstract_template_placeholders_and_guards():
    depts = {"CMPT", "MATH", "ENGL", "HIST", "BIOL"}

    # Course variants including hyphenated and letter-suffixed codes, NOT levels or 4-digit HS codes.
    assert abstract_template("MATH 030-1 or MATH 010C.", known_depts=depts) == (
        "<COURSE> or <COURSE>."
    )
    assert (
        abstract_template("3 credits of 200-level MATH courses.", known_depts=depts)
        == "<NUM> credits of <NUM>-level <DEPT> courses."
    )
    assert abstract_template("CSE 2120.", known_depts=depts) == "cse <NUM>."

    # Grades: sentence-initial "A" and "Level C CPR" must not become <GRADE>.
    assert (
        abstract_template("A minimum grade of C\u00ad- in CMPT 101.", known_depts=depts)
        == "a minimum grade of <GRADE> in <COURSE>."
    )
    assert (
        abstract_template("A minimum grade of C\u2013 in CMPT 101.", known_depts=depts)
        == "a minimum grade of <GRADE> in <COURSE>."
    )
    assert (
        abstract_template("Minimum of C in ENGL 102.", known_depts=depts)
        == "minimum of <GRADE> in <COURSE>."
    )
    assert (
        abstract_template("B or better in MATH 114.", known_depts=depts)
        == "<GRADE> or better in <COURSE>."
    )
    assert (
        abstract_template("CR in BIOL 397.", known_depts=depts)
        == "<GRADE> in <COURSE>."
    )
    assert (
        abstract_template("80% in Mathematics 30-1.", known_depts=depts)
        == "<GRADE> in mathematics <NUM>-<NUM>."
    )
    assert (
        abstract_template("Level C CPR.", known_depts=depts) == "level c cpr."
    )

    # Non-department acronyms remain literal; Lisu full stop normalizes to decimal dot.
    assert (
        abstract_template(
            "IELTS 5\ua4f85, CGPA 3.0, non-AACM students.", known_depts=depts
        )
        == "ielts <NUM>, cgpa <NUM>, non-aacm students."
    )


def test_audit_corpus_classifications_overrides_warnings_and_mixed_templates():
    catalog = {
        "CMPT 101": {"Prerequisites": "N/A"},
        "CMPT 200": {"Prerequisites": "CMPT 101."},
        "CMPT 201": {"Prerequisites": "CMPT 999."},
        "CMPT 299": {"Prerequisites": "Consent of department."},
        "CMPT 300": {"Prerequisites": "Special raw rule."},
        "CMPT 301": {"Prerequisites": "Consent of department."},
        "CMPT 302": {"Prerequisites": "CMPT 101 and consent of department."},
        "CMPT 398": {"Prerequisites": "CMPT 101 and consent of instructor."},
        "CMPT 399": {"Prerequisites": "CMPT 101 and consent of instructor."},
        "CMPT 401": {"Prerequisites": "ZZZ alpha."},
        "CMPT 402": {"Prerequisites": "ZZZ beta."},
    }
    overrides = {
        "by_raw": {
            "special raw rule.": {
                "node_type": "COURSE_CHECK",
                "course_code": "CMPT 101",
                "min_grade": "C-",
            }
        },
        "by_course": {
            "CMPT 299": {
                "node_type": "COURSE_CHECK",
                "course_code": "CMPT 101",
                "min_grade": "B",
            },
            "CMPT 398": {
                "node_type": "COURSE_CHECK",
                "course_code": "CMPT 101",
                "min_grade": "C",
            },
            "ZZZ_UNUSED": {
                "node_type": "NONE",
            },
        },
    }
    # Add a mixed-template pair where one entry is overridden to STRUCTURED and one is MANUAL.
    catalog["CMPT 501"] = {"Prerequisites": "Permission Alpha."}
    catalog["CMPT 502"] = {"Prerequisites": "Permission Beta."}
    overrides["by_course"]["CMPT 501"] = {
        "node_type": "COURSE_CHECK",
        "course_code": "CMPT 101",
        "min_grade": "D",
    }
    # Give both identical template after abstraction: use numbers so they share one template.
    del catalog["CMPT 501"]
    del catalog["CMPT 502"]
    del overrides["by_course"]["CMPT 501"]
    catalog["CMPT 501"] = {"Prerequisites": "Track 1 approval."}
    catalog["CMPT 502"] = {"Prerequisites": "Track 2 approval."}
    overrides["by_course"]["CMPT 501"] = {
        "node_type": "COURSE_CHECK",
        "course_code": "CMPT 101",
        "min_grade": "D",
    }
    # Remove unused courses so counts stay crystal clear.
    del catalog["CMPT 401"]
    del catalog["CMPT 402"]
    del overrides["by_course"]["ZZZ_UNUSED"]

    corpus = extract_corpus(
        catalog,
        snapshot_date="2026-08-11",
        catalog_year="2026-2027",
    )

    report_1 = audit_corpus(corpus, overrides=overrides, max_examples=2)
    report_2 = audit_corpus(corpus, overrides=overrides, max_examples=2)
    assert report_1 == report_2

    ds = report_1["summary"]["distinct_strings"]
    # Entries (8):
    # 1. "CMPT 101 and consent of department." -> MANUAL_PARTIAL (CMPT 302)
    # 2. "CMPT 101 and consent of instructor." -> MANUAL_PARTIAL (CMPT 398 [by_course override], CMPT 399)
    # 3. "CMPT 101." -> STRUCTURED (CMPT 200)
    # 4. "CMPT 999." -> STRUCTURED + UNKNOWN_COURSE_CODE (CMPT 201)
    # 5. "Consent of department." -> single-course by_course override hits on CMPT 299? No, shared with CMPT 301!
    #    So eff_course_code is None -> MANUAL_FULL at distinct level, with by_course_override_courses=["CMPT 299"].
    # 6. "Special raw rule." -> by_raw override -> STRUCTURED (CMPT 300)
    # 7. "Track 1 approval." -> by_course override -> STRUCTURED (CMPT 501)
    # 8. "Track 2 approval." -> MANUAL_FULL (CMPT 502)
    assert ds["total"] == 8
    assert ds["structured"] == 4
    assert ds["manual_approval"] == 4
    assert ds["manual_full"] == 2
    assert ds["manual_partial"] == 2
    assert ds["manual_approval_nodes"] == 4
    assert ds["pct_structured"] == 50.0
    assert ds["pct_manual_approval"] == 50.0
    assert ds["override_hits"] == 2
    assert ds["warning_counts"] == {"UNKNOWN_COURSE_CODE": 1}

    by_raw = {row["raw"]: row for row in report_1["results"]}
    assert by_raw["CMPT 999."]["warnings"] == [
        {
            "kind": "UNKNOWN_COURSE_CODE",
            "detail": "Referenced course CMPT 999 was not found in known catalog.",
            "unknown_course_code": "CMPT 999",
        }
    ]
    # CMPT 101 is in na_courses, so it must NOT trigger UNKNOWN_COURSE_CODE.
    assert by_raw["CMPT 101."]["warnings"] == []
    assert by_raw["Consent of department."]["override_hit"] is False
    assert by_raw["Consent of department."]["by_course_override_courses"] == ["CMPT 299"]
    assert by_raw["CMPT 101 and consent of instructor."]["by_course_override_courses"] == [
        "CMPT 398"
    ]
    assert "by_course_override_courses" not in by_raw["CMPT 101."]
    assert by_raw["Special raw rule."]["override_hit"] is True
    assert by_raw["Track 1 approval."]["override_hit"] is True

    mixed = [t for t in report_1["templates"] if t["template"] == "track <NUM> approval."]
    assert len(mixed) == 1
    assert mixed[0]["result_classes"] == {"MANUAL_APPROVAL": 1, "STRUCTURED": 1}
    assert {ex["result_class"] for ex in mixed[0]["examples"]} == {
        "MANUAL_APPROVAL",
        "STRUCTURED",
    }
    assert report_1["summary"]["templates"]["mixed_templates"] == 1


def test_cli_output_and_check_mode_in_tmp_path(tmp_path):
    corpus_path = tmp_path / "corpus.json"
    audit_path = tmp_path / "audit.json"
    corpus = extract_corpus(
        {
            "CMPT 101": {"Prerequisites": "N/A"},
            "CMPT 200": {"Prerequisites": "CMPT 101."},
        },
        snapshot_date="2026-08-11",
        catalog_year="2026-2027",
    )
    write_json(corpus_path, corpus)

    # Missing output fails --check.
    assert (
        main(["--corpus", str(corpus_path), "--output", str(audit_path), "--check"])
        == 1
    )

    # Generate output and verify --check passes.
    assert main(["--corpus", str(corpus_path), "--output", str(audit_path)]) == 0
    assert (
        main(["--corpus", str(corpus_path), "--output", str(audit_path), "--check"])
        == 0
    )

    # Tampered output fails --check.
    tampered = json.loads(audit_path.read_text(encoding="utf-8"))
    tampered["summary"]["distinct_strings"]["structured"] = 999
    audit_path.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
    assert (
        main(["--corpus", str(corpus_path), "--output", str(audit_path), "--check"])
        == 1
    )


def test_committed_golden_corpus_invariants():
    corpus = load_corpus(DEFAULT_CORPUS_PATH)
    assert corpus["schema_version"] == CORPUS_SCHEMA_VERSION
    assert corpus["source"]["snapshot_date"] == "2026-08-11"
    assert corpus["source"]["catalog_year"] == "2026-2027"
    assert (
        corpus["source"]["snapshot_sha256"]
        == "5f87733f566ff9b16dfb523f7140bcbcb54d55b0f74cbfae18e4c571b560d1b0"
    )
    assert corpus["stats"] == {
        "total_courses": 2195,
        "na_courses": 561,
        "non_na_courses": 1634,
        "distinct_prereq_strings": 1229,
    }

    catalog = build_catalog_from_corpus(corpus)
    assert len(catalog) == 2195
    assert len(corpus["na_courses"]) == 561
    assert corpus["na_courses"] == sorted(set(corpus["na_courses"]))

    entries = corpus["entries"]
    assert len(entries) == 1229
    assert [e["id"] for e in entries] == [f"P{i:04d}" for i in range(1, 1230)]
    raws = [e["raw"] for e in entries]
    assert raws == sorted(set(raws))
    assert sum(len(e["courses"]) for e in entries) == 1634

    assert "\u00ad" in catalog["ECON 489"]["Prerequisites"]
    assert "\u2013" in catalog["CHEM 380"]["Prerequisites"]
    assert "\ua4f8" in catalog["ENGL 086"]["Prerequisites"]


def test_committed_audit_matches_live_parser_without_catalog_file(
    monkeypatch, tmp_path
):
    missing_catalog = tmp_path / "does_not_exist.json"
    monkeypatch.setattr("ingest.corpus_audit.DEFAULT_CATALOG_PATH", missing_catalog)

    corpus = load_corpus(DEFAULT_CORPUS_PATH)
    live_report = audit_corpus(corpus)
    committed_report = json.loads(DEFAULT_AUDIT_PATH.read_text(encoding="utf-8"))

    assert live_report == committed_report
    assert main(["--check"]) == 0

    ds = committed_report["summary"]["distinct_strings"]
    cc = committed_report["summary"]["catalog_courses"]
    tp = committed_report["summary"]["templates"]

    assert ds["total"] == 1229
    assert ds["structured"] == 894
    assert ds["manual_approval"] == 335
    assert ds["manual_full"] == 169
    assert ds["manual_partial"] == 166
    assert ds["manual_approval_nodes"] == 392
    assert ds["pct_structured"] == 72.74
    assert ds["pct_manual_approval"] == 27.26
    assert ds["override_hits"] == 1
    assert ds["warning_counts"] == {
        "AMBIGUOUS_PRECEDENCE": 89,
        "HEURISTIC_ADJACENT_COURSES": 1,
        "UNKNOWN_COURSE_CODE": 119,
    }

    assert cc["total_courses"] == 2195
    assert cc["na_courses"] == 561
    assert cc["non_na_courses"] == 1634
    assert cc["pure_structured_asts"] == 1231
    assert cc["courses_with_manual_approval"] == 403
    assert cc["manual_approval_nodes"] == 461
    assert cc["pct_structured"] == 75.34
    assert cc["pct_manual_approval"] == 24.66
    assert cc["override_hits"] == 1
    assert cc["warning_counts"] == {
        "AMBIGUOUS_PRECEDENCE": 97,
        "HEURISTIC_ADJACENT_COURSES": 1,
        "UNKNOWN_COURSE_CODE": 178,
    }

    assert tp["distinct_templates"] == 493
    assert tp["structured_only_templates"] == 215
    assert tp["manual_only_templates"] == 278
    assert tp["mixed_templates"] == 0
    assert tp["max_examples_per_template"] == 3

    templates = committed_report["templates"]
    assert len(templates) == 493
    assert sum(t["count"] for t in templates) == 1229
    assert sum(t["course_count"] for t in templates) == 1634
    for row in templates:
        assert 1 <= len(row["examples"]) <= 3
        assert sum(row["result_classes"].values()) == row["count"]
