"""Pydantic models for structured I/O across the agent pipeline."""

from pydantic import BaseModel, Field


class UserProfile(BaseModel):
    """Parsed resume information."""

    name: str = Field(description="Candidate's full name")
    resume_text: str = Field(description="Raw text extracted from resume")
    target_location: str = Field(default="Remote", description="Preferred job location")
    workplace_type: str = Field(default="Remote", description="Remote, On-Site, or Hybrid")


class JobListing(BaseModel):
    """A single job listing from Dice.com."""

    title: str = Field(description="Job title")
    company: str = Field(description="Company name")
    location: str = Field(description="Job location")
    summary: str = Field(default="", description="Job description summary")
    url: str = Field(default="", description="Link to full job posting")
    employment_type: str = Field(default="", description="Full-time, contract, etc.")
    salary: str = Field(default="", description="Salary range if available")


class SkillsAnalysis(BaseModel):
    """Skill gap analysis for a candidate against a job listing."""

    job_title: str = Field(description="Target job title")
    company: str = Field(description="Target company")
    matching_skills: list[str] = Field(description="Skills the candidate already has")
    missing_skills: list[str] = Field(description="Skills the candidate lacks")
    match_score: int = Field(description="Match percentage 0-100")
    recommendations: list[str] = Field(description="Suggestions to improve candidacy")


class TailoredResume(BaseModel):
    """A resume tailored for a specific job."""

    job_title: str = Field(description="Target job title")
    company: str = Field(description="Target company")
    content: str = Field(description="Full tailored resume in Markdown")


class CoverLetter(BaseModel):
    """A cover letter for a specific job."""

    job_title: str = Field(description="Target job title")
    company: str = Field(description="Target company")
    content: str = Field(description="Full cover letter in Markdown")


class InterviewPrep(BaseModel):
    """Interview preparation guide for a specific job."""

    job_title: str = Field(description="Target job title")
    company: str = Field(description="Target company")
    content: str = Field(description="Full interview prep guide in Markdown")
