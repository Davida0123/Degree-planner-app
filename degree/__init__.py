"""MacEwan degree model and corpus-backed prerequisite eligibility package."""

from degree.catalog import (
    STATUS_CHECK_MANUALLY,
    STATUS_ELIGIBLE,
    STATUS_INELIGIBLE,
    STATUS_UNKNOWN,
    CorpusCatalog,
    load_corpus_catalog,
)
from degree.model import DegreeSpec, RequirementRule, evaluate_degree
from degree.planner import DegreePlanner, evaluate_student_progress
from degree.programs import AVAILABLE_CS_STREAMS, get_bsc_cs_degree

__all__ = [
    "AVAILABLE_CS_STREAMS",
    "CorpusCatalog",
    "DegreePlanner",
    "DegreeSpec",
    "RequirementRule",
    "STATUS_CHECK_MANUALLY",
    "STATUS_ELIGIBLE",
    "STATUS_INELIGIBLE",
    "STATUS_UNKNOWN",
    "evaluate_degree",
    "evaluate_student_progress",
    "get_bsc_cs_degree",
    "load_corpus_catalog",
]
