"""MacEwan degree model and corpus-backed prerequisite eligibility package."""

from degree.catalog import (
    STATUS_CHECK_MANUALLY,
    STATUS_ELIGIBLE,
    STATUS_INELIGIBLE,
    STATUS_UNKNOWN,
    CorpusCatalog,
    load_corpus_catalog,
)

__all__ = [
    "CorpusCatalog",
    "STATUS_CHECK_MANUALLY",
    "STATUS_ELIGIBLE",
    "STATUS_INELIGIBLE",
    "STATUS_UNKNOWN",
    "load_corpus_catalog",
]
