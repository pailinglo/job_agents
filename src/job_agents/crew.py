"""CrewAI crew definitions for the step-by-step job hunting pipeline.

Each step has its own crew class that can run independently, loading/saving
intermediate results as JSON files in output/.
"""

import json
from pathlib import Path

import yaml
from crewai import Agent, Crew, LLM, Process, Task

from job_agents.tools.resume_reader import ResumeReaderTool

DICE_MCP_URL = "https://mcp.dice.com/mcp"

LLM_MODEL = LLM(
    model="anthropic/claude-sonnet-4-5-20250929",
    max_tokens=8192,
)

CONFIG_DIR = Path(__file__).parent / "config"
OUTPUT_DIR = Path("output")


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


# ── Step 1: Search ──────────────────────────────────────────


class SearchCrew:
    """Searches Dice.com for job listings."""

    def __init__(self, inputs: dict):
        self.inputs = inputs
        agents_config = _load_yaml("agents.yaml")
        tasks_config = _load_yaml("tasks.yaml")
        self.agent_config = _format_config(agents_config["job_searcher"], inputs)
        self.task_config = _format_config(tasks_config["search_jobs_task"], inputs)

    def kickoff(self) -> str:
        agent = Agent(
            role=self.agent_config["role"],
            goal=self.agent_config["goal"],
            backstory=self.agent_config["backstory"],
            verbose=True,
            llm=LLM_MODEL,
        )

        task = Task(
            description=self.task_config["description"],
            expected_output=self.task_config["expected_output"],
            agent=agent,
        )

        crew = Crew(
            agents=[agent],
            tasks=[task],
            process=Process.sequential,
            verbose=True,
            mcp_server_params=[
                {
                    "url": DICE_MCP_URL,
                    "transport": "streamable-http",
                }
            ],
            mcp_connect_timeout=60,
        )

        result = crew.kickoff()
        raw = result.raw

        # Save raw output for next step
        path = _save_json("jobs.json", {"raw_output": raw})
        print(f"\nJob search results saved to {path}")
        print("Review and edit this file before running the next step.")
        return raw


# ── Step 2: Analyze ─────────────────────────────────────────


class AnalyzeCrew:
    """Analyzes skill gaps between resume and job listings."""

    def __init__(self, inputs: dict, resume_text: str, jobs_data: str | None = None):
        self.inputs = inputs
        self.resume_tool = ResumeReaderTool(resume_text=resume_text)
        self.jobs_data = jobs_data
        agents_config = _load_yaml("agents.yaml")
        tasks_config = _load_yaml("tasks.yaml")
        self.agent_config = _format_config(agents_config["skills_analyzer"], inputs)
        self.task_config = _format_config(tasks_config["analyze_skills_task"], inputs)

    def kickoff(self) -> str:
        # Load jobs from file if not passed in memory
        if self.jobs_data is None:
            jobs = _load_json("jobs.json")
            self.jobs_data = jobs["raw_output"]

        agent = Agent(
            role=self.agent_config["role"],
            goal=self.agent_config["goal"],
            backstory=self.agent_config["backstory"],
            verbose=True,
            tools=[self.resume_tool],
            llm=LLM_MODEL,
        )

        description = (
            self.task_config["description"]
            + f"\n\nJob listings from previous step:\n{self.jobs_data}"
        )

        task = Task(
            description=description,
            expected_output=self.task_config["expected_output"],
            agent=agent,
        )

        crew = Crew(
            agents=[agent],
            tasks=[task],
            process=Process.sequential,
            verbose=True,
        )

        result = crew.kickoff()
        raw = result.raw

        path = _save_json("analysis.json", {"raw_output": raw})
        print(f"\nSkills analysis saved to {path}")
        return raw


# ── Step 3: Tailor Resumes ──────────────────────────────────


class TailorCrew:
    """Creates tailored resumes for top job matches."""

    def __init__(
        self,
        inputs: dict,
        resume_text: str,
        jobs_data: str | None = None,
        analysis_data: str | None = None,
    ):
        self.inputs = inputs
        self.resume_tool = ResumeReaderTool(resume_text=resume_text)
        self.jobs_data = jobs_data
        self.analysis_data = analysis_data
        agents_config = _load_yaml("agents.yaml")
        tasks_config = _load_yaml("tasks.yaml")
        self.agent_config = _format_config(agents_config["resume_tailor"], inputs)
        self.task_config = _format_config(tasks_config["tailor_resumes_task"], inputs)

    def kickoff(self) -> str:
        if self.jobs_data is None:
            self.jobs_data = _load_json("jobs.json")["raw_output"]
        if self.analysis_data is None:
            self.analysis_data = _load_json("analysis.json")["raw_output"]

        agent = Agent(
            role=self.agent_config["role"],
            goal=self.agent_config["goal"],
            backstory=self.agent_config["backstory"],
            verbose=True,
            tools=[self.resume_tool],
            llm=LLM_MODEL,
        )

        description = (
            self.task_config["description"]
            + f"\n\nJob listings:\n{self.jobs_data}"
            + f"\n\nSkills analysis:\n{self.analysis_data}"
        )

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "tailored_resumes").mkdir(parents=True, exist_ok=True)

        task = Task(
            description=description,
            expected_output=self.task_config["expected_output"],
            agent=agent,
            output_file="output/tailored_resumes/resumes.md",
        )

        crew = Crew(
            agents=[agent],
            tasks=[task],
            process=Process.sequential,
            verbose=True,
        )

        result = crew.kickoff()
        raw = result.raw
        print(f"\nTailored resumes saved to output/tailored_resumes/resumes.md")
        return raw


# ── Step 4: Cover Letters ───────────────────────────────────


class CoverLetterCrew:
    """Writes personalized cover letters for top job matches."""

    def __init__(
        self,
        inputs: dict,
        resume_text: str,
        jobs_data: str | None = None,
        analysis_data: str | None = None,
        resumes_data: str | None = None,
    ):
        self.inputs = inputs
        self.resume_tool = ResumeReaderTool(resume_text=resume_text)
        self.jobs_data = jobs_data
        self.analysis_data = analysis_data
        self.resumes_data = resumes_data
        agents_config = _load_yaml("agents.yaml")
        tasks_config = _load_yaml("tasks.yaml")
        self.agent_config = _format_config(agents_config["cover_letter_writer"], inputs)
        self.task_config = _format_config(tasks_config["write_cover_letters_task"], inputs)

    def kickoff(self) -> str:
        if self.jobs_data is None:
            self.jobs_data = _load_json("jobs.json")["raw_output"]
        if self.analysis_data is None:
            self.analysis_data = _load_json("analysis.json")["raw_output"]
        if self.resumes_data is None:
            resumes_path = OUTPUT_DIR / "tailored_resumes" / "resumes.md"
            if not resumes_path.exists():
                raise FileNotFoundError(
                    f"Required file not found: {resumes_path}\n"
                    f"Run the 'tailor' step first."
                )
            self.resumes_data = resumes_path.read_text(encoding="utf-8")

        agent = Agent(
            role=self.agent_config["role"],
            goal=self.agent_config["goal"],
            backstory=self.agent_config["backstory"],
            verbose=True,
            tools=[self.resume_tool],
            llm=LLM_MODEL,
        )

        description = (
            self.task_config["description"]
            + f"\n\nJob listings:\n{self.jobs_data}"
            + f"\n\nSkills analysis:\n{self.analysis_data}"
            + f"\n\nTailored resumes:\n{self.resumes_data}"
        )

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "cover_letters").mkdir(parents=True, exist_ok=True)

        task = Task(
            description=description,
            expected_output=self.task_config["expected_output"],
            agent=agent,
            output_file="output/cover_letters/cover_letters.md",
        )

        crew = Crew(
            agents=[agent],
            tasks=[task],
            process=Process.sequential,
            verbose=True,
        )

        result = crew.kickoff()
        raw = result.raw
        print(f"\nCover letters saved to output/cover_letters/cover_letters.md")
        return raw


# ── Step 5: Interview Prep ──────────────────────────────────


class InterviewCrew:
    """Creates interview preparation guides for top job matches."""

    def __init__(
        self,
        inputs: dict,
        resume_text: str,
        jobs_data: str | None = None,
        analysis_data: str | None = None,
        resumes_data: str | None = None,
        cover_letters_data: str | None = None,
    ):
        self.inputs = inputs
        self.resume_tool = ResumeReaderTool(resume_text=resume_text)
        self.jobs_data = jobs_data
        self.analysis_data = analysis_data
        self.resumes_data = resumes_data
        self.cover_letters_data = cover_letters_data
        agents_config = _load_yaml("agents.yaml")
        tasks_config = _load_yaml("tasks.yaml")
        self.agent_config = _format_config(agents_config["interview_coach"], inputs)
        self.task_config = _format_config(tasks_config["prepare_interviews_task"], inputs)

    def kickoff(self) -> str:
        if self.jobs_data is None:
            self.jobs_data = _load_json("jobs.json")["raw_output"]
        if self.analysis_data is None:
            self.analysis_data = _load_json("analysis.json")["raw_output"]
        if self.resumes_data is None:
            resumes_path = OUTPUT_DIR / "tailored_resumes" / "resumes.md"
            if not resumes_path.exists():
                raise FileNotFoundError(
                    f"Required file not found: {resumes_path}\n"
                    f"Run the 'tailor' step first."
                )
            self.resumes_data = resumes_path.read_text(encoding="utf-8")
        if self.cover_letters_data is None:
            cl_path = OUTPUT_DIR / "cover_letters" / "cover_letters.md"
            if not cl_path.exists():
                raise FileNotFoundError(
                    f"Required file not found: {cl_path}\n"
                    f"Run the 'cover-letter' step first."
                )
            self.cover_letters_data = cl_path.read_text(encoding="utf-8")

        agent = Agent(
            role=self.agent_config["role"],
            goal=self.agent_config["goal"],
            backstory=self.agent_config["backstory"],
            verbose=True,
            tools=[self.resume_tool],
            llm=LLM_MODEL,
        )

        description = (
            self.task_config["description"]
            + f"\n\nJob listings:\n{self.jobs_data}"
            + f"\n\nSkills analysis:\n{self.analysis_data}"
            + f"\n\nTailored resumes:\n{self.resumes_data}"
            + f"\n\nCover letters:\n{self.cover_letters_data}"
        )

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "interview_prep").mkdir(parents=True, exist_ok=True)

        task = Task(
            description=description,
            expected_output=self.task_config["expected_output"],
            agent=agent,
            output_file="output/interview_prep/interview_guides.md",
        )

        crew = Crew(
            agents=[agent],
            tasks=[task],
            process=Process.sequential,
            verbose=True,
        )

        result = crew.kickoff()
        raw = result.raw
        print(f"\nInterview guides saved to output/interview_prep/interview_guides.md")
        return raw
