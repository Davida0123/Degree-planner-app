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
from degree.programs import AVAILABLE_CS_STREAMS, get_bsc_cs_degree

__all__ = [
    "AVAILABLE_CS_STREAMS",
    "CorpusCatalog",
    "DegreeSpec",
    "RequirementRule",
    "STATUS_CHECK_MANUALLY",
    "STATUS_ELIGIBLE",
    "STATUS_INELIGIBLE",
    "STATUS_UNKNOWN",
    "evaluate_degree",
    "get_bsc_cs_degree",
    "load_corpus_catalog",
]
