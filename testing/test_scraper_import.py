import importlib
import sys

import requests


def test_importing_scraper_does_not_scrape(monkeypatch):
    def fail_get(*args, **kwargs):
        raise RuntimeError("scraper must not run on import")

    monkeypatch.setattr(requests, "get", fail_get)
    sys.modules.pop("source.scraper", None)

    scraper = importlib.import_module("source.scraper")

    assert callable(scraper.scrape_course_offering)
    assert callable(scraper.scrape_department)
