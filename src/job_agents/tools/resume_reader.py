"""Custom CrewAI tool that provides resume text to agents."""

from crewai.tools import BaseTool


class ResumeReaderTool(BaseTool):
    """Tool that returns the candidate's resume text.

    The resume text is pre-loaded during crew setup and stored
    on this tool instance. Agents call this tool to access the
    candidate's resume content.
    """

    name: str = "Read Resume"
    description: str = (
        "Returns the full text of the candidate's resume. "
        "Use this tool to access the candidate's skills, experience, "
        "education, and other qualifications."
    )
    resume_text: str = ""

    def _run(self) -> str:
        if not self.resume_text:
            return "Error: No resume text loaded."
        return self.resume_text
