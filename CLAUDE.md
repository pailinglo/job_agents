# Job Agents — Multi-Agent Job Hunting System

## Overview
CrewAI-powered multi-agent pipeline that searches for jobs, analyzes skill gaps, tailors resumes, writes cover letters, and prepares interview guides. Supports **two search sources** (Dice MCP and JobSpy for Indeed/Glassdoor) and **step-by-step execution** so you can review and edit intermediate results between steps.

## Architecture
- **Framework:** CrewAI with per-step crew classes + CrewAI Flow for auto-chaining
- **Web UI:** Streamlit app (`app.py`) with interactive job review and one-click pipeline execution
- **LLMs:** Anthropic Haiku (`claude-haiku-4-5`) for Dice search step, OpenAI (`gpt-4o-mini`) for all other steps
- **API Keys:** `ANTHROPIC_API_KEY` (Dice search), `OPENAI_API_KEY` (analyze/tailor/cover-letter/interview)
- **MCP:** Dice.com job search at `https://mcp.dice.com/mcp` (HTTP streamable transport)
- **Pipeline:** 5 sequential agents, each runnable independently
- **Shared Functions:** `crews.py` provides standalone functions used by both CLI and Streamlit UI
- **Flow:** `flow.py` uses CrewAI Flow to auto-chain steps 3-5 (tailor → cover letter → interview)

## Agents (Sequential)
1. **Job Searcher** (`SearchCrew`) — queries Dice MCP `search_jobs` tool → saves `output/jobs.json`
   - **Alt: JobSpy search** (`search-jobspy` step) — scrapes Indeed + Glassdoor via `python-jobspy`, returns **full job descriptions** → saves `output/jobs.json`
2. **Skills Analyzer** (`AnalyzeCrew`) — compares resume skills to job requirements → saves `output/analysis.json`
3. **Resume Tailor** (`TailorCrew`) — creates targeted resumes per job → saves `output/tailored_resumes/resumes.md`
4. **Cover Letter Writer** (`CoverLetterCrew`) — writes personalized cover letters → saves `output/cover_letters/cover_letters.md`
5. **Interview Coach** (`InterviewCrew`) — builds interview prep guides → saves `output/interview_prep/interview_guides.md`

## Key Files
- `src/job_agents/crew.py` — 5 crew classes (SearchCrew, AnalyzeCrew, TailorCrew, CoverLetterCrew, InterviewCrew) — CLI backward compat
- `src/job_agents/crews.py` — Standalone functions (run_search, run_analyze, run_tailor, etc.) used by both CLI and web UI
- `src/job_agents/flow.py` — CrewAI Flow class that auto-chains steps 3-5
- `src/job_agents/app.py` — Streamlit web UI
- `src/job_agents/main.py` — CLI entry point (argparse) with `--step` and `--ui` flags
- `src/job_agents/resume_parser.py` — .docx text extraction
- `src/job_agents/tools/resume_reader.py` — CrewAI `BaseTool`
- `src/job_agents/tools/jobspy_search.py` — JobSpy wrapper (Indeed + Glassdoor scraper)
- `src/job_agents/config/agents.yaml` — agent definitions
- `src/job_agents/config/tasks.yaml` — task definitions

## Web UI (Streamlit)

### Launch
```bash
streamlit run src/job_agents/app.py
# OR via CLI:
python -m job_agents.main --ui
```

### Web UI Workflow
1. **Upload & Configure** — Upload resume (.docx/.txt), choose search source (JobSpy or Dice), set search terms, location, and filters in the sidebar
2. **Search** — Click "Run Search" to find matching jobs
3. **Review Jobs** — Interactive table with checkboxes; uncheck jobs you don't want, then click "Continue to Analysis"
4. **Review Analysis** — Skills gap analysis displayed as formatted markdown; click "Run Remaining Steps" when ready
5. **Auto-Run** — Steps 3-5 (tailor resumes, cover letters, interview prep) run automatically via CrewAI Flow
6. **Results** — View output in tabs (Tailored Resumes / Cover Letters / Interview Prep) with download buttons

## CLI Usage

### Step-by-Step (Recommended)
Run one step at a time, review/edit intermediate files between steps:

```bash
# Step 1a: Search via Dice MCP (brief summaries)
python -m job_agents.main input/resume.docx --step search --location "Remote"

# Step 1b: OR search via JobSpy — Indeed + Glassdoor (full descriptions)
python -m job_agents.main input/resume.docx --step search-jobspy --location "Washington DC" --search-terms ".NET Developer" "AI Engineer"

# With posted-days filter (1, 3, or 7 days)
python -m job_agents.main input/resume.docx --step search-jobspy --location "Washington DC" --posted-days 7

# >>> Review output/jobs.json and remove unwanted jobs <<<

# Step 2: Analyze skills against the (pruned) jobs → output/analysis.json
python -m job_agents.main input/resume.docx --step analyze

# Step 3: Tailor resumes for top matches → output/tailored_resumes/resumes.md
python -m job_agents.main input/resume.docx --step tailor --top-n 3

# Step 4: Write cover letters → output/cover_letters/cover_letters.md
python -m job_agents.main input/resume.docx --step cover-letter

# Step 5: Interview prep → output/interview_prep/interview_guides.md
python -m job_agents.main input/resume.docx --step interview
```

### Full Pipeline (All at Once)
```bash
python -m job_agents.main input/resume.docx --step all --location "Remote" --top-n 3
```

### Using a Custom Jobs File
Supply a hand-edited or external jobs JSON to any step:
```bash
python -m job_agents.main input/resume.docx --step analyze --jobs-file my_jobs.json
```

### CLI Options
| Flag | Default | Description |
|------|---------|-------------|
| `--ui` | — | Launch Streamlit web UI instead of CLI pipeline |
| `--step` | `all` | `search`, `search-jobspy`, `analyze`, `tailor`, `cover-letter`, `interview`, or `all` |
| `--jobs-file` | — | Path to custom jobs JSON (overrides `output/jobs.json`) |
| `--location` | `Remote` | Target job location |
| `--workplace-type` | `Remote` | `Remote`, `On-Site`, or `Hybrid` |
| `--max-jobs` | `20` | Max job listings to fetch in search step |
| `--top-n` | `3` | Number of top matches for steps 3-5 |
| `--posted-days` | — | Only jobs posted within N days (any integer; Dice rounds to 1/3/7) |
| `--search-terms` | `Software Developer` | Custom keywords for `search-jobspy` (space-separated) |
| `--name` | `Candidate` | Candidate name |

## Intermediate Files (output/)
- `output/jobs.json` — Job listings from step 1 (editable — prune before step 2)
- `output/analysis.json` — Skills analysis from step 2
- `output/tailored_resumes/resumes.md` — Tailored resumes from step 3
- `output/cover_letters/cover_letters.md` — Cover letters from step 4
- `output/interview_prep/interview_guides.md` — Interview guides from step 5

## Dev Commands
```bash
pip install -e .                    # Install in dev mode
pip install streamlit               # Required for web UI
python -m job_agents.main --help    # Show CLI options
streamlit run src/job_agents/app.py # Launch web UI directly
python -m job_agents.main --ui      # Launch web UI via CLI
```
