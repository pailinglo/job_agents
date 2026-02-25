"""Streamlit web UI for the Job Agents pipeline.

Launch with:  streamlit run src/job_agents/app.py
"""

import json
import tempfile
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(page_title="Job Agents", page_icon="📋", layout="wide")

# ── Session state defaults ─────────────────────────────────

_DEFAULTS = {
    "step": 0,            # 0=welcome, 1=jobs table, 2=analysis, 3=running, 4=results
    "resume_text": "",
    "resume_filename": "",
    "jobs_data": [],       # list of job dicts
    "jobs_raw": "",        # raw output from Dice search (if applicable)
    "analysis_md": "",
    "resumes_md": "",
    "cover_letters_md": "",
    "interview_md": "",
    "inputs": {},
    "error": "",
}
for key, default in _DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = default


# ── Sidebar controls ──────────────────────────────────────

st.sidebar.title("Job Agents")
st.sidebar.markdown("---")

uploaded_file = st.sidebar.file_uploader(
    "Upload Resume (.docx or .txt)", type=["docx", "txt"]
)

search_source = st.sidebar.radio(
    "Search Source",
    ["JobSpy (Indeed + Glassdoor)", "Dice MCP"],
    index=0,
)

search_terms_input = st.sidebar.text_input(
    "Search Terms (comma-separated)",
    value=".NET software engineer",
    help="For JobSpy: separate multiple terms with commas",
)

location = st.sidebar.text_input("Location", value="Washington DC")
workplace_type = st.sidebar.selectbox(
    "Workplace Type", ["Remote", "On-Site", "Hybrid"], index=2,
)
max_jobs = st.sidebar.number_input("Max Jobs", min_value=1, max_value=100, value=50)
posted_days = st.sidebar.number_input(
    "Posted Within (days)", min_value=0, max_value=90, value=0,
    help="0 = no filter"
)
top_n = st.sidebar.number_input("Top N Matches", min_value=1, max_value=50, value=20)
candidate_name = st.sidebar.text_input("Candidate Name", value="Pai-Ling Lo")

run_search_btn = st.sidebar.button("Run Search", type="primary", use_container_width=True)


# ── Helper: parse resume from upload ───────────────────────

def _parse_uploaded_resume(uploaded) -> str:
    """Save uploaded file to temp dir and parse it."""
    from job_agents.resume_parser import parse_resume

    suffix = Path(uploaded.name).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded.getvalue())
        tmp_path = tmp.name
    return parse_resume(tmp_path)


# ── Helper: build inputs dict ─────────────────────────────

def _build_inputs() -> dict:
    # Map posted_days to Dice enum
    pd_val = ""
    if posted_days and posted_days > 0:
        if posted_days <= 1:
            pd_val = "ONE"
        elif posted_days <= 3:
            pd_val = "THREE"
        else:
            pd_val = "SEVEN"

    return {
        "name": candidate_name or "Candidate",
        "location": location,
        "workplace_type": workplace_type,
        "max_jobs": str(max_jobs),
        "top_n": str(top_n),
        "posted_days": pd_val,
        "resume_text": st.session_state.resume_text,
    }


# ── Step 0: Welcome ───────────────────────────────────────

if st.session_state.step == 0:
    st.title("Job Agents — Multi-Agent Job Hunting System")
    st.markdown(
        """
        **How it works:**
        1. Upload your resume and configure search parameters in the sidebar
        2. Click **Run Search** to find matching jobs
        3. Review the jobs table — uncheck jobs you don't want
        4. Click **Continue to Analysis** to analyze skill gaps
        5. Review the analysis, then click **Run Remaining Steps** to auto-generate
           tailored resumes, cover letters, and interview prep guides
        """
    )
    if st.session_state.error:
        st.error(st.session_state.error)
        st.session_state.error = ""


# ── Handle "Run Search" button ─────────────────────────────

if run_search_btn:
    st.session_state.error = ""

    if not uploaded_file:
        st.session_state.error = "Please upload a resume file first."
        st.session_state.step = 0
        st.rerun()

    # Parse resume
    try:
        resume_text = _parse_uploaded_resume(uploaded_file)
        st.session_state.resume_text = resume_text
        st.session_state.resume_filename = uploaded_file.name
    except Exception as e:
        st.session_state.error = f"Failed to parse resume: {e}"
        st.session_state.step = 0
        st.rerun()

    st.session_state.inputs = _build_inputs()

    # Run search
    if search_source == "Dice MCP":
        with st.spinner("Searching Dice.com via MCP..."):
            try:
                from job_agents.crews import run_search

                data = run_search(st.session_state.inputs)
                st.session_state.jobs_data = data.get("jobs", [])
                st.session_state.jobs_raw = data.get("raw_output", "")
            except Exception as e:
                st.session_state.error = f"Search failed: {e}"
                st.session_state.step = 0
                st.rerun()
    else:
        # JobSpy
        terms = [t.strip() for t in search_terms_input.split(",") if t.strip()]
        if not terms:
            terms = ["Software Developer"]
        hours_old = posted_days * 24 if posted_days and posted_days > 0 else None
        is_remote = workplace_type == "Remote"

        with st.spinner(f"Searching Indeed + Glassdoor for: {', '.join(terms)}..."):
            try:
                from job_agents.crews import run_search_jobspy

                data = run_search_jobspy(
                    search_terms=terms,
                    location=location,
                    max_jobs=max_jobs,
                    hours_old=hours_old,
                    is_remote=is_remote,
                )
                st.session_state.jobs_data = data.get("jobs", [])
                st.session_state.jobs_raw = ""
            except Exception as e:
                st.session_state.error = f"Search failed: {e}"
                st.session_state.step = 0
                st.rerun()

    if not st.session_state.jobs_data:
        st.session_state.error = "No jobs found. Try different search terms."
        st.session_state.step = 0
        st.rerun()

    st.session_state.step = 1
    st.rerun()


# ── Step 1: Jobs table ────────────────────────────────────

if st.session_state.step == 1:
    st.title("Step 1: Review Job Results")
    st.markdown(
        f"Found **{len(st.session_state.jobs_data)}** jobs. "
        "Uncheck the **Keep** column to remove jobs you're not interested in."
    )

    # Build dataframe-like list with a "Keep" column
    display_jobs = []
    for job in st.session_state.jobs_data:
        display_jobs.append({
            "Keep": True,
            "Title": job.get("title", ""),
            "Company": job.get("company", ""),
            "Location": job.get("location", ""),
            "Salary": job.get("salary", ""),
            "Type": job.get("employment_type", ""),
            "Posted": job.get("posted_date", ""),
            "URL": job.get("url", ""),
        })

    column_config = {
        "Keep": st.column_config.CheckboxColumn("Keep", default=True),
        "URL": st.column_config.LinkColumn("URL", display_text="Link"),
    }

    edited = st.data_editor(
        display_jobs,
        column_config=column_config,
        use_container_width=True,
        num_rows="fixed",
        hide_index=True,
    )

    col1, col2 = st.columns([1, 5])
    with col1:
        if st.button("Continue to Analysis", type="primary"):
            # Filter kept jobs
            kept_indices = [i for i, row in enumerate(edited) if row.get("Keep", True)]
            kept_jobs = [st.session_state.jobs_data[i] for i in kept_indices]

            if not kept_jobs:
                st.error("Please keep at least one job.")
            else:
                st.session_state.jobs_data = kept_jobs
                st.session_state.step = 2
                st.rerun()

    with col2:
        if st.button("Start Over"):
            for key, default in _DEFAULTS.items():
                st.session_state[key] = default
            st.rerun()


# ── Step 2: Analysis ──────────────────────────────────────

if st.session_state.step == 2:
    st.title("Step 2: Skills Analysis")

    if not st.session_state.analysis_md:
        jobs_text = json.dumps(st.session_state.jobs_data, indent=2)
        inputs = _build_inputs()

        with st.status("Analyzing skills...", expanded=True) as status:
            st.write("Comparing your resume against the selected jobs...")
            try:
                from job_agents.crews import run_analyze

                analysis = run_analyze(
                    inputs=inputs,
                    resume_text=st.session_state.resume_text,
                    jobs_data=jobs_text,
                )
                st.session_state.analysis_md = analysis
                st.session_state.inputs = inputs
                status.update(label="Analysis complete!", state="complete")
            except Exception as e:
                status.update(label="Analysis failed", state="error")
                st.error(f"Analysis failed: {e}")
                st.stop()

    import re

    st.markdown("### Analysis Results")
    st.markdown(
        "Review the analysis below. **Check the jobs** you want to keep for "
        "resume tailoring, cover letters, and interview prep. "
        "All jobs are **unchecked** by default."
    )
    st.markdown("---")

    analysis_text = st.session_state.analysis_md

    # Split analysis into per-job sections at numbered headers
    # Matches lines like "## 1.", "### 1.", "## **1.", "### **1." etc.
    section_pattern = r'(?:^|\n)(?=#{2,3}\s+\**\d+\.)'
    parts = re.split(section_pattern, analysis_text)

    kept_section_indices = set()

    if len(parts) >= 2:
        # First part is preamble/intro — show without checkbox
        if parts[0].strip():
            st.markdown(parts[0])

        for sec_idx, section in enumerate(parts[1:]):
            # Extract header text for the checkbox label
            first_line = section.strip().split('\n')[0]
            header_label = first_line.lstrip('#').strip().strip('*').strip()

            checked = st.checkbox(
                header_label, value=False, key=f"analysis_keep_{sec_idx}"
            )
            # Show the full section content
            st.markdown(section)
            st.markdown("---")

            if checked:
                kept_section_indices.add(sec_idx)

        # Match checked sections back to jobs_data by title/company
        def _match_sections_to_jobs():
            """Map checked analysis sections to jobs in jobs_data."""
            matched = set()
            for sec_idx in kept_section_indices:
                section_lower = parts[1 + sec_idx].lower()
                for j, job in enumerate(st.session_state.jobs_data):
                    if j in matched:
                        continue
                    title = job.get("title", "").lower()
                    company = job.get("company", "").lower()
                    if (title and title in section_lower) or (
                        company and company in section_lower
                    ):
                        matched.add(j)
                        break
            return matched

    else:
        # Could not split — show full analysis + per-job checkboxes as fallback
        st.markdown(analysis_text)
        st.markdown("---")
        st.markdown("**Select jobs to keep:**")
        for i, job in enumerate(st.session_state.jobs_data):
            title = job.get("title", "Unknown")
            company = job.get("company", "Unknown")
            if st.checkbox(
                f"{title} at {company}", value=False, key=f"analysis_keep_{i}"
            ):
                kept_section_indices.add(i)

        def _match_sections_to_jobs():
            return kept_section_indices

    col1, col2 = st.columns([1, 5])
    with col1:
        if st.button("Run Remaining Steps", type="primary"):
            matched_indices = _match_sections_to_jobs()
            if matched_indices:
                kept_jobs = [
                    st.session_state.jobs_data[i] for i in sorted(matched_indices)
                ]
            else:
                # If matching failed but sections were checked, keep all checked
                # section indices mapped positionally to jobs_data
                kept_jobs = [
                    st.session_state.jobs_data[i]
                    for i in sorted(kept_section_indices)
                    if i < len(st.session_state.jobs_data)
                ]
            if not kept_jobs:
                st.error("Please check at least one job to continue.")
            else:
                st.session_state.jobs_data = kept_jobs
                st.session_state.step = 3
                st.rerun()
    with col2:
        if st.button("Back to Jobs"):
            st.session_state.analysis_md = ""
            st.session_state.step = 1
            st.rerun()


# ── Step 3: Auto-run tailor → cover letter → interview ────

if st.session_state.step == 3:
    st.title("Step 3-5: Generating Documents")

    jobs_text = json.dumps(st.session_state.jobs_data, indent=2)
    inputs = st.session_state.inputs
    resume_text = st.session_state.resume_text
    analysis_data = st.session_state.analysis_md

    from job_agents.flow import JobAgentsAutoFlow

    # Run the flow
    with st.status("Running remaining steps...", expanded=True) as status:
        try:
            st.write("Step 3/5: Tailoring resumes...")
            flow = JobAgentsAutoFlow(
                inputs=inputs,
                resume_text=resume_text,
                jobs_data=jobs_text,
                analysis_data=analysis_data,
            )

            # We run the flow which chains tailor → cover letter → interview
            flow.kickoff()

            st.write("Step 4/5: Writing cover letters...")
            st.write("Step 5/5: Preparing interview guides...")

            st.session_state.resumes_md = flow.state.resumes_md
            st.session_state.cover_letters_md = flow.state.cover_letters_md
            st.session_state.interview_md = flow.state.interview_guides_md

            status.update(label="All steps complete!", state="complete")
        except Exception as e:
            status.update(label="Failed", state="error")
            st.error(f"Error during auto-run: {e}")
            st.stop()

    st.session_state.step = 4
    st.rerun()


# ── Step 4: Results ───────────────────────────────────────

if st.session_state.step == 4:
    st.title("Results")

    tab_resumes, tab_letters, tab_interview = st.tabs(
        ["Tailored Resumes", "Cover Letters", "Interview Prep"]
    )

    with tab_resumes:
        st.markdown(st.session_state.resumes_md)
        st.download_button(
            "Download Resumes (Markdown)",
            data=st.session_state.resumes_md,
            file_name="tailored_resumes.md",
            mime="text/markdown",
        )

    with tab_letters:
        st.markdown(st.session_state.cover_letters_md)
        st.download_button(
            "Download Cover Letters (Markdown)",
            data=st.session_state.cover_letters_md,
            file_name="cover_letters.md",
            mime="text/markdown",
        )

    with tab_interview:
        st.markdown(st.session_state.interview_md)
        st.download_button(
            "Download Interview Guides (Markdown)",
            data=st.session_state.interview_md,
            file_name="interview_guides.md",
            mime="text/markdown",
        )

    st.markdown("---")
    if st.button("Start New Search", type="primary"):
        for key, default in _DEFAULTS.items():
            st.session_state[key] = default
        st.rerun()
