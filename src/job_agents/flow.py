"""CrewAI Flow for auto-chaining steps 3-5 (tailor → cover letter → interview).

Steps 1 (search) and 2 (analyze) are run separately with human review in between.
Once the user approves the analysis, this Flow runs the remaining steps automatically.
"""

from pydantic import BaseModel
from crewai.flow.flow import Flow, listen, start

from job_agents.crews import run_cover_letter, run_interview, run_tailor


class AutoRunState(BaseModel):
    """State passed through the auto-run flow (steps 3-5)."""

    inputs: dict = {}
    resume_text: str = ""
    jobs_data: str = ""
    analysis_data: str = ""
    resumes_md: str = ""
    cover_letters_md: str = ""
    interview_guides_md: str = ""
    current_step: str = ""


class JobAgentsAutoFlow(Flow[AutoRunState]):
    """Chains tailor → cover letter → interview automatically."""

    @start()
    def tailor_resumes(self):
        self.state.current_step = "tailor"
        self.state.resumes_md = run_tailor(
            inputs=self.state.inputs,
            resume_text=self.state.resume_text,
            jobs_data=self.state.jobs_data,
            analysis_data=self.state.analysis_data,
        )
        return self.state.resumes_md

    @listen(tailor_resumes)
    def write_cover_letters(self, _):
        self.state.current_step = "cover_letter"
        self.state.cover_letters_md = run_cover_letter(
            inputs=self.state.inputs,
            resume_text=self.state.resume_text,
            jobs_data=self.state.jobs_data,
            analysis_data=self.state.analysis_data,
            resumes_data=self.state.resumes_md,
        )
        return self.state.cover_letters_md

    @listen(write_cover_letters)
    def prepare_interviews(self, _):
        self.state.current_step = "interview"
        self.state.interview_guides_md = run_interview(
            inputs=self.state.inputs,
            resume_text=self.state.resume_text,
            jobs_data=self.state.jobs_data,
            analysis_data=self.state.analysis_data,
            resumes_data=self.state.resumes_md,
            cover_letters_data=self.state.cover_letters_md,
        )
        self.state.current_step = "complete"
        return self.state.interview_guides_md
