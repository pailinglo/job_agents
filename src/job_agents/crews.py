"""Standalone crew functions for the job hunting pipeline.

Each function creates and runs a single-step crew, returning the raw output.
These are used by both the CLI (main.py) and the Streamlit web UI (app.py).
"""

import json
import re
from pathlib import Path

import yaml
from crewai import Agent, Crew, LLM, Process, Task
from crewai.mcp import MCPServerHTTP

from job_agents.tools.resume_reader import ResumeReaderTool

# ── Constants ──────────────────────────────────────────────

DICE_MCP_URL = "https://mcp.dice.com/mcp"
DICE_MCP = MCPServerHTTP(url=DICE_MCP_URL)

# LLM for MCP tool calls (search step) — Anthropic handles Dice MCP's anyOf schemas
LLM_MCP = LLM(model="anthropic/claude-haiku-4-5-20251001", max_tokens=8192)
# LLM for all other steps
LLM_DEFAULT = LLM(model="openai/gpt-4o-mini", max_tokens=8192)

CONFIG_DIR = Path(__file__).parent / "config"
OUTPUT_DIR = Path("output")


# ── Helpers ────────────────────────────────────────────────

def _load_yaml(filename: str) -> dict:
    with open(CONFIG_DIR / filename, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _format_config(config: dict, inputs: dict) -> dict:
    """Interpolate {placeholders} in YAML config values."""
    formatted = {}
    for key, value in config.items():
        if isinstance(value, str):
            formatted[key] = value.format(**inputs)
        else:
            formatted[key] = value
    return formatted


def _save_json(filename: str, data) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / filename
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return path


def _load_json(filename: str):
    path = OUTPUT_DIR / filename
    if not path.exists():
        raise FileNotFoundError(
            f"Required intermediate file not found: {path}\n"
            f"Run the previous step first."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_jobs_from_raw(raw: str) -> list[dict]:
    """Parse individual job entries from the LLM's markdown output."""
    jobs = []
    entries = re.split(r'###\s+\**\d+\.\s*', raw)
    field_map = {
        "company": ["Company"],
        "location": ["Location"],
        "employment_type": ["Employment Type"],
        "salary": ["Salary Range", "Salary"],
        "summary": ["Job Summary", "Summary"],
        "url": ["Job URL", "URL", "Details URL"],
        "posted_date": ["Posted Date", "Posted", "Date Posted"],
    }
    for entry in entries[1:]:
        lines = entry.strip().split('\n')
        job = {"title": re.sub(r'\*+$', '', lines[0]).strip()}
        for line in lines[1:]:
            cleaned = re.sub(r'^[-*]\s+', '', line.strip())
            for field_key, labels in field_map.items():
                for label in labels:
                    pattern = f"**{label}:**"
                    if pattern in cleaned:
                        value = cleaned.split(":**", 1)[1].strip()
                        value = re.sub(r'\*+$', '', value).strip()
                        job[field_key] = value
                        break
        if "company" in job:
            jobs.append(job)
    return jobs


def _load_jobs_text(filename: str = "jobs.json") -> str:
    """Load jobs data as text, handling both structured and raw formats."""
    data = _load_json(filename)
    if "jobs" in data and isinstance(data["jobs"], list):
        return json.dumps(data["jobs"], indent=2)
    return data["raw_output"]


# ── Step 1a: Dice MCP Search ──────────────────────────────

def run_search(inputs: dict) -> dict:
    """Search Dice.com via MCP. Returns {"jobs": [...], "raw_output": str}."""
    agents_config = _load_yaml("agents.yaml")
    tasks_config = _load_yaml("tasks.yaml")
    agent_cfg = _format_config(agents_config["job_searcher"], inputs)
    task_cfg = _format_config(tasks_config["search_jobs_task"], inputs)

    agent = Agent(
        role=agent_cfg["role"],
        goal=agent_cfg["goal"],
        backstory=agent_cfg["backstory"],
        verbose=True,
        llm=LLM_MCP,
        mcps=[DICE_MCP],
    )
    task = Task(
        description=task_cfg["description"],
        expected_output=task_cfg["expected_output"],
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=True)
    result = crew.kickoff()
    raw = result.raw

    jobs = _parse_jobs_from_raw(raw)
    data = {"jobs": jobs, "raw_output": raw}
    path = _save_json("jobs.json", data)
    print(f"\nJob search results saved to {path} ({len(jobs)} jobs)")
    return data


# ── Step 1b: JobSpy Search ────────────────────────────────

def run_search_jobspy(
    search_terms: list[str],
    location: str = "Remote",
    max_jobs: int = 20,
    hours_old: int | None = None,
    is_remote: bool = True,
) -> dict:
    """Search Indeed/Glassdoor via JobSpy. Returns {"jobs": [...]}."""
    from job_agents.tools.jobspy_search import save_jobs_json, search_jobs_jobspy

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
    return {"jobs": unique_jobs}


# ── Step 2: Analyze ───────────────────────────────────────

def run_analyze(inputs: dict, resume_text: str, jobs_data: str | None = None) -> str:
    """Analyze skill gaps. Returns raw analysis text."""
    if jobs_data is None:
        jobs_data = _load_jobs_text()

    agents_config = _load_yaml("agents.yaml")
    tasks_config = _load_yaml("tasks.yaml")
    agent_cfg = _format_config(agents_config["skills_analyzer"], inputs)
    task_cfg = _format_config(tasks_config["analyze_skills_task"], inputs)

    resume_tool = ResumeReaderTool(resume_text=resume_text)
    agent = Agent(
        role=agent_cfg["role"],
        goal=agent_cfg["goal"],
        backstory=agent_cfg["backstory"],
        verbose=True,
        tools=[resume_tool],
        llm=LLM_DEFAULT,
    )
    description = task_cfg["description"] + f"\n\nJob listings from previous step:\n{jobs_data}"
    task = Task(
        description=description,
        expected_output=task_cfg["expected_output"],
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=True)
    result = crew.kickoff()
    raw = result.raw

    _save_json("analysis.json", {"raw_output": raw})
    print(f"\nSkills analysis saved to output/analysis.json")
    return raw


# ── Step 3: Tailor Resumes ────────────────────────────────

def run_tailor(
    inputs: dict,
    resume_text: str,
    jobs_data: str | None = None,
    analysis_data: str | None = None,
) -> str:
    """Create tailored resumes. Returns raw markdown."""
    if jobs_data is None:
        jobs_data = _load_jobs_text()
    if analysis_data is None:
        analysis_data = _load_json("analysis.json")["raw_output"]

    agents_config = _load_yaml("agents.yaml")
    tasks_config = _load_yaml("tasks.yaml")
    agent_cfg = _format_config(agents_config["resume_tailor"], inputs)
    task_cfg = _format_config(tasks_config["tailor_resumes_task"], inputs)

    resume_tool = ResumeReaderTool(resume_text=resume_text)
    agent = Agent(
        role=agent_cfg["role"],
        goal=agent_cfg["goal"],
        backstory=agent_cfg["backstory"],
        verbose=True,
        tools=[resume_tool],
        llm=LLM_DEFAULT,
    )
    description = (
        task_cfg["description"]
        + f"\n\nJob listings:\n{jobs_data}"
        + f"\n\nSkills analysis:\n{analysis_data}"
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "tailored_resumes").mkdir(parents=True, exist_ok=True)

    task = Task(
        description=description,
        expected_output=task_cfg["expected_output"],
        agent=agent,
        output_file="output/tailored_resumes/resumes.md",
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=True)
    result = crew.kickoff()
    raw = result.raw
    print(f"\nTailored resumes saved to output/tailored_resumes/resumes.md")
    return raw


# ── Step 4: Cover Letters ─────────────────────────────────

def run_cover_letter(
    inputs: dict,
    resume_text: str,
    jobs_data: str | None = None,
    analysis_data: str | None = None,
    resumes_data: str | None = None,
) -> str:
    """Write cover letters. Returns raw markdown."""
    if jobs_data is None:
        jobs_data = _load_jobs_text()
    if analysis_data is None:
        analysis_data = _load_json("analysis.json")["raw_output"]
    if resumes_data is None:
        resumes_path = OUTPUT_DIR / "tailored_resumes" / "resumes.md"
        if not resumes_path.exists():
            raise FileNotFoundError(
                f"Required file not found: {resumes_path}\nRun the 'tailor' step first."
            )
        resumes_data = resumes_path.read_text(encoding="utf-8")

    agents_config = _load_yaml("agents.yaml")
    tasks_config = _load_yaml("tasks.yaml")
    agent_cfg = _format_config(agents_config["cover_letter_writer"], inputs)
    task_cfg = _format_config(tasks_config["write_cover_letters_task"], inputs)

    resume_tool = ResumeReaderTool(resume_text=resume_text)
    agent = Agent(
        role=agent_cfg["role"],
        goal=agent_cfg["goal"],
        backstory=agent_cfg["backstory"],
        verbose=True,
        tools=[resume_tool],
        llm=LLM_DEFAULT,
    )
    description = (
        task_cfg["description"]
        + f"\n\nJob listings:\n{jobs_data}"
        + f"\n\nSkills analysis:\n{analysis_data}"
        + f"\n\nTailored resumes:\n{resumes_data}"
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "cover_letters").mkdir(parents=True, exist_ok=True)

    task = Task(
        description=description,
        expected_output=task_cfg["expected_output"],
        agent=agent,
        output_file="output/cover_letters/cover_letters.md",
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=True)
    result = crew.kickoff()
    raw = result.raw
    print(f"\nCover letters saved to output/cover_letters/cover_letters.md")
    return raw


# ── Step 5: Interview Prep ────────────────────────────────

def run_interview(
    inputs: dict,
    resume_text: str,
    jobs_data: str | None = None,
    analysis_data: str | None = None,
    resumes_data: str | None = None,
    cover_letters_data: str | None = None,
) -> str:
    """Create interview prep guides. Returns raw markdown."""
    if jobs_data is None:
        jobs_data = _load_jobs_text()
    if analysis_data is None:
        analysis_data = _load_json("analysis.json")["raw_output"]
    if resumes_data is None:
        resumes_path = OUTPUT_DIR / "tailored_resumes" / "resumes.md"
        if not resumes_path.exists():
            raise FileNotFoundError(
                f"Required file not found: {resumes_path}\nRun the 'tailor' step first."
            )
        resumes_data = resumes_path.read_text(encoding="utf-8")
    if cover_letters_data is None:
        cl_path = OUTPUT_DIR / "cover_letters" / "cover_letters.md"
        if not cl_path.exists():
            raise FileNotFoundError(
                f"Required file not found: {cl_path}\nRun the 'cover-letter' step first."
            )
        cover_letters_data = cl_path.read_text(encoding="utf-8")

    agents_config = _load_yaml("agents.yaml")
    tasks_config = _load_yaml("tasks.yaml")
    agent_cfg = _format_config(agents_config["interview_coach"], inputs)
    task_cfg = _format_config(tasks_config["prepare_interviews_task"], inputs)

    resume_tool = ResumeReaderTool(resume_text=resume_text)
    agent = Agent(
        role=agent_cfg["role"],
        goal=agent_cfg["goal"],
        backstory=agent_cfg["backstory"],
        verbose=True,
        tools=[resume_tool],
        llm=LLM_DEFAULT,
    )
    description = (
        task_cfg["description"]
        + f"\n\nJob listings:\n{jobs_data}"
        + f"\n\nSkills analysis:\n{analysis_data}"
        + f"\n\nTailored resumes:\n{resumes_data}"
        + f"\n\nCover letters:\n{cover_letters_data}"
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "interview_prep").mkdir(parents=True, exist_ok=True)

    task = Task(
        description=description,
        expected_output=task_cfg["expected_output"],
        agent=agent,
        output_file="output/interview_prep/interview_guides.md",
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=True)
    result = crew.kickoff()
    raw = result.raw
    print(f"\nInterview guides saved to output/interview_prep/interview_guides.md")
    return raw
