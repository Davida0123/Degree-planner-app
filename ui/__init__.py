"""Minimal local web UI for the MacEwan Degree Planner."""

from ui.server import create_server, main
from ui.service import DEMO_TRANSCRIPT, VALID_GRADES_ORDERED, PlannerUIService

__all__ = [
    "DEMO_TRANSCRIPT",
    "PlannerUIService",
    "VALID_GRADES_ORDERED",
    "create_server",
    "main",
]
