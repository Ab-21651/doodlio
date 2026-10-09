"""Skeleton rigging (step 3). Not implemented yet; returns the limb tips we already know."""

from __future__ import annotations

from .limbcheck import Report


def rig(report: Report) -> dict:
    return {"status": "coming_soon", "limb_tips": report.tips}
