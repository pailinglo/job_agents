"""CLI entry point for the job hunting agent pipeline."""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Multi-agent job hunting system powered by CrewAI and Dice.com",
    )
    parser.add_argument(
        "resume",
        nargs="?",
        default=None,
        help="Path to resume file (.docx or .txt)",
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Launch the Streamlit web UI instead of running CLI pipeline",
    )
    parser.add_argument(
        "--step",
        default="all",
        choices=["search", "search-jobspy", "analyze", "tailor", "cover-letter", "interview", "all"],
        help="Which pipeline step to run (default: all)",
    )
    parser.add_argument(
        "--jobs-file",
        default=None,
        help="Path to a custom/edited jobs JSON file (overrides output/jobs.json)",
    )
    parser.add_argument(
        "--location",
        default="Remote",
        help="Target job location (default: Remote)",
    )
    parser.add_argument(
        "--workplace-type",
        default="Remote",
        choices=["Remote", "On-Site", "Hybrid"],
        help="Workplace type filter (default: Remote)",
    )
    parser.add_argument(
        "--max-jobs",
        type=int,
        default=20,
        help="Maximum number of job listings to fetch (default: 20)",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=3,
        help="Number of top matches for resumes/letters/prep (default: 3)",
    )
    parser.add_argument(
        "--posted-days",
        type=int,
        default=None,
        help="Only show jobs posted within this many days (any integer; Dice maps to nearest 1/3/7)",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="Candidate name (auto-detected from resume if omitted)",
    )
    parser.add_argument(
        "--search-terms",
        nargs="*",
        default=None,
        help="Custom search keywords for search-jobspy step (e.g. '.NET Developer' 'AI Engineer')",
    )

    args = parser.parse_args()

    # Launch Streamlit web UI if --ui flag is set
    if args.ui:
        import subprocess
        app_path = Path(__file__).parent / "app.py"
        sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", str(app_path)]))

    # Validate resume path
    if args.resume is None:
        parser.error("the following arguments are required: resume (or use --ui for web interface)")

    resume_path = Path(args.resume)
    if not resume_path.exists():
        print(f"Error: Resume file not found: {resume_path}")
        sys.exit(1)

    # Parse resume
    from job_agents.resume_parser import parse_resume

    print(f"Parsing resume: {resume_path}")
    resume_text = parse_resume(str(resume_path))
    print(f"Extracted {len(resume_text)} characters from resume")

    # Create output directories
    for subdir in ["tailored_resumes", "cover_letters", "interview_prep"]:
        (Path("output") / subdir).mkdir(parents=True, exist_ok=True)

    # Map --posted-days to the Dice API posted_date enum (nearest valid value)
    posted_days = ""
    if args.posted_days is not None:
        if args.posted_days <= 1:
            posted_days = "ONE"
        elif args.posted_days <= 3:
            posted_days = "THREE"
        else:
            posted_days = "SEVEN"

    inputs = {
        "name": args.name or "Candidate",
        "location": args.location,
        "workplace_type": args.workplace_type,
        "max_jobs": str(args.max_jobs),
        "top_n": str(args.top_n),
        "posted_days": posted_days,
        "resume_text": resume_text,
    }

    # Load custom jobs file if provided
    jobs_from_file = None
    if args.jobs_file:
        jobs_path = Path(args.jobs_file)
        if not jobs_path.exists():
            print(f"Error: Jobs file not found: {jobs_path}")
            sys.exit(1)
        data = json.loads(jobs_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "jobs" in data:
            jobs_from_file = json.dumps(data["jobs"], indent=2)
        elif isinstance(data, dict) and "raw_output" in data:
            jobs_from_file = data["raw_output"]
        else:
            jobs_from_file = json.dumps(data)
        print(f"Loaded jobs from {jobs_path}")

    step = args.step

    if step == "all":
        _run_all(inputs, resume_text, jobs_from_file)
    elif step == "search":
        _run_search(inputs)
    elif step == "search-jobspy":
        _run_search_jobspy(inputs, args)
    elif step == "analyze":
        _run_analyze(inputs, resume_text, jobs_from_file)
    elif step == "tailor":
        _run_tailor(inputs, resume_text, jobs_from_file)
    elif step == "cover-letter":
        _run_cover_letter(inputs, resume_text, jobs_from_file)
    elif step == "interview":
        _run_interview(inputs, resume_text, jobs_from_file)


def _run_search(inputs: dict):
    from job_agents.crew import SearchCrew

    print(f"\n=== Step 1: Searching for jobs ===")
    print(f"  Location: {inputs['location']}")
    print(f"  Workplace: {inputs['workplace_type']}")
    print(f"  Max jobs: {inputs['max_jobs']}")
    print()

    crew = SearchCrew(inputs=inputs)
    crew.kickoff()

    print("\n" + "=" * 60)
    print("Search complete! Review output/jobs.json")
    print("Edit it to keep only the jobs you want, then run:")
    print("  python -m job_agents.main <resume> --step analyze")
    print("=" * 60)


def _run_search_jobspy(inputs: dict, args):
    from job_agents.tools.jobspy_search import save_jobs_json, search_jobs_jobspy

    search_terms = args.search_terms or ["Software Developer"]
    location = inputs["location"]
    max_jobs = int(inputs["max_jobs"])

    # Map posted_days to hours_old
    hours_old = None
    if args.posted_days:
        hours_old = args.posted_days * 24

    is_remote = inputs.get("workplace_type", "Remote") == "Remote"

    print(f"\n=== Step 1: Searching jobs via JobSpy (Indeed + Glassdoor) ===")
    print(f"  Search terms: {search_terms}")
    print(f"  Location: {location}")
    print(f"  Max jobs per term: {max_jobs}")
    if hours_old:
        print(f"  Posted within: {args.posted_days} day(s)")
    print()

    all_jobs: list[dict] = []
    for term in search_terms:
        print(f"  Searching: '{term}' ...")
        jobs = search_jobs_jobspy(
            search_term=term,
            location=location,
            max_jobs=max_jobs,
            hours_old=hours_old,
            is_remote=is_remote,
        )
        print(f"    Found {len(jobs)} jobs")
        all_jobs.extend(jobs)

    # Deduplicate by URL
    seen_urls: set[str] = set()
    unique_jobs: list[dict] = []
    for job in all_jobs:
        url = job.get("url", "")
        if url and url in seen_urls:
            continue
        if url:
            seen_urls.add(url)
        unique_jobs.append(job)

    save_jobs_json(unique_jobs)

    print(f"\n  Total unique jobs saved: {len(unique_jobs)}")
    print("\n" + "=" * 60)
    print("Search complete! Review output/jobs.json")
    print("Edit it to keep only the jobs you want, then run:")
    print("  python -m job_agents.main <resume> --step analyze")
    print("=" * 60)


def _run_analyze(inputs: dict, resume_text: str, jobs_data: str | None = None):
    from job_agents.crew import AnalyzeCrew

    print(f"\n=== Step 2: Analyzing skills ===")
    print()

    crew = AnalyzeCrew(inputs=inputs, resume_text=resume_text, jobs_data=jobs_data)
    crew.kickoff()

    print("\n" + "=" * 60)
    print("Analysis complete! Review output/analysis.json")
    print("Then run: python -m job_agents.main <resume> --step tailor")
    print("=" * 60)


def _run_tailor(inputs: dict, resume_text: str, jobs_data: str | None = None):
    from job_agents.crew import TailorCrew

    print(f"\n=== Step 3: Tailoring resumes ===")
    print()

    crew = TailorCrew(inputs=inputs, resume_text=resume_text, jobs_data=jobs_data)
    crew.kickoff()

    print("\n" + "=" * 60)
    print("Resumes complete! See output/tailored_resumes/resumes.md")
    print("Then run: python -m job_agents.main <resume> --step cover-letter")
    print("=" * 60)


def _run_cover_letter(inputs: dict, resume_text: str, jobs_data: str | None = None):
    from job_agents.crew import CoverLetterCrew

    print(f"\n=== Step 4: Writing cover letters ===")
    print()

    crew = CoverLetterCrew(inputs=inputs, resume_text=resume_text, jobs_data=jobs_data)
    crew.kickoff()

    print("\n" + "=" * 60)
    print("Cover letters complete! See output/cover_letters/cover_letters.md")
    print("Then run: python -m job_agents.main <resume> --step interview")
    print("=" * 60)


def _run_interview(inputs: dict, resume_text: str, jobs_data: str | None = None):
    from job_agents.crew import InterviewCrew

    print(f"\n=== Step 5: Preparing interview guides ===")
    print()

    crew = InterviewCrew(inputs=inputs, resume_text=resume_text, jobs_data=jobs_data)
    crew.kickoff()

    print("\n" + "=" * 60)
    print("Interview prep complete! See output/interview_prep/interview_guides.md")
    print("=" * 60)


def _run_all(inputs: dict, resume_text: str, jobs_data: str | None = None):
    from job_agents.crew import (
        AnalyzeCrew,
        CoverLetterCrew,
        InterviewCrew,
        SearchCrew,
        TailorCrew,
    )

    print(f"\nStarting full job hunting pipeline...")
    print(f"  Location: {inputs['location']}")
    print(f"  Workplace: {inputs['workplace_type']}")
    print(f"  Max jobs: {inputs['max_jobs']}")
    print(f"  Top N: {inputs['top_n']}")
    print()

    # Step 1: Search
    if jobs_data is None:
        print("=== Step 1/5: Searching for jobs ===")
        jobs_data = SearchCrew(inputs=inputs).kickoff()
    else:
        print("=== Step 1/5: Using provided jobs data ===")

    # Step 2: Analyze
    print("\n=== Step 2/5: Analyzing skills ===")
    analysis_data = AnalyzeCrew(
        inputs=inputs, resume_text=resume_text, jobs_data=jobs_data
    ).kickoff()

    # Step 3: Tailor resumes
    print("\n=== Step 3/5: Tailoring resumes ===")
    resumes_data = TailorCrew(
        inputs=inputs,
        resume_text=resume_text,
        jobs_data=jobs_data,
        analysis_data=analysis_data,
    ).kickoff()

    # Step 4: Cover letters
    print("\n=== Step 4/5: Writing cover letters ===")
    cover_letters_data = CoverLetterCrew(
        inputs=inputs,
        resume_text=resume_text,
        jobs_data=jobs_data,
        analysis_data=analysis_data,
        resumes_data=resumes_data,
    ).kickoff()

    # Step 5: Interview prep
    print("\n=== Step 5/5: Preparing interview guides ===")
    InterviewCrew(
        inputs=inputs,
        resume_text=resume_text,
        jobs_data=jobs_data,
        analysis_data=analysis_data,
        resumes_data=resumes_data,
        cover_letters_data=cover_letters_data,
    ).kickoff()

    print("\n" + "=" * 60)
    print("Pipeline complete! Check the output/ directory:")
    print("  output/jobs.json")
    print("  output/analysis.json")
    print("  output/tailored_resumes/resumes.md")
    print("  output/cover_letters/cover_letters.md")
    print("  output/interview_prep/interview_guides.md")
    print("=" * 60)


if __name__ == "__main__":
    main()
