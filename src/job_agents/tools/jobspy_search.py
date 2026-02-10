"""Job search via python-jobspy (Indeed, Glassdoor, etc.)."""

from __future__ import annotations

import json
import math
from pathlib import Path

from jobspy import scrape_jobs


def _clean(val, default: str = "") -> str:
    """Convert a pandas value to a clean string, replacing NaN with default."""
    if val is None:
        return default
    try:
        if math.isnan(val):
            return default
    except TypeError:
        pass
    s = str(val)
    return default if s == "nan" else s


def search_jobs_jobspy(
    search_term: str,
    location: str = "Remote",
    max_jobs: int = 20,
    hours_old: int | None = None,
    is_remote: bool = True,
) -> list[dict]:
    """Search Indeed/Glassdoor via JobSpy and return jobs in our standard format."""
    jobs_df = scrape_jobs(
        site_name=["indeed", "glassdoor"],
        search_term=search_term,
        location=location,
        results_wanted=max_jobs,
        hours_old=hours_old,
        is_remote=is_remote,
        description_format="markdown",
    )

    jobs: list[dict] = []
    for _, row in jobs_df.iterrows():
        # Build salary string from min/max amounts
        salary = _format_salary(row)

        description = _clean(row.get("description"))
        jobs.append({
            "title": _clean(row.get("title")),
            "company": _clean(row.get("company")),
            "location": _clean(row.get("location")),
            "employment_type": _clean(row.get("job_type")),
            "salary": salary,
            "summary": description[:500] if description else "",
            "full_description": description,
            "url": _clean(row.get("job_url")),
            "posted_date": _clean(row.get("date_posted")),
            "source": _clean(row.get("site")),
        })

    return jobs


def _format_salary(row) -> str:
    """Format salary from min/max amount fields."""
    min_amt = row.get("min_amount")
    max_amt = row.get("max_amount")
    currency = _clean(row.get("currency"), "USD")
    interval = _clean(row.get("interval"))

    try:
        min_f = float(min_amt)
        if math.isnan(min_f):
            min_f = None
    except (ValueError, TypeError):
        min_f = None

    try:
        max_f = float(max_amt)
        if math.isnan(max_f):
            max_f = None
    except (ValueError, TypeError):
        max_f = None

    if min_f and max_f:
        return f"{currency} {min_f:,.0f} - {max_f:,.0f} {interval}".strip()
    if min_f:
        return f"{currency} {min_f:,.0f}+ {interval}".strip()
    return "Not specified"


def save_jobs_json(jobs: list[dict], output_path: str = "output/jobs.json") -> None:
    """Save jobs list to JSON in our standard format."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"jobs": jobs}, indent=2, default=str), encoding="utf-8")
