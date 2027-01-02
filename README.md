# CareerLaunch AI

[![Tests](https://github.com/madhav1431-create/career-launch-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/madhav1431-create/career-launch-ai/actions/workflows/tests.yml) [MIT License](LICENSE)

CareerLaunch AI compares your resume with a job description, explains skill gaps and finds real openings with direct links to employers' application forms.

- [**Open the free dashboard**](https://madhav1431-create.github.io/career-launch-ai/). Upload your resume and a job description or select **View sample report** to try it with fictional data. Your files stay in your browser.
- [**Get the CareerLaunch AI skill on Agensi**](https://www.agensi.io/skills/careerlaunch-ai-resume-match-and-skill-gap-analysis) **($5 one-time purchase)**. Review skill gaps and practice interview questions with an AI agent that can run Python 3.11+. Paid job searches require your approval and cost extra.

![Home screen with the resume and job description upload areas](screenshots/uploads.png)

## Try the dashboard

1. Choose your target role and select **Upload resume PDF**.
2. Select **Upload job description PDF**, **Paste text** or **Role checklist**.
3. Select **Review detected skills**, confirm the evidence and choose **Score reviewed skills**.
4. Use **Compare job fit** to review the target job or **Browse job openings** to find employers hiring for related skills. Filter by role, company, location or remote work.

![Employer job cards with skill overlaps, job details and application links](screenshots/openings.png)

### Run locally

Install Python 3.11 or newer, then run these commands from a clone of this repository. A virtual environment is recommended.

```bash
python -m pip install -r requirements.txt
python api.py
```

Open [localhost:5000](http://127.0.0.1:5000) and select **View sample report** to analyze a [fictional resume](examples/demo_resume.pdf) against a [sample Data Analyst job](examples/demo_job_description.txt). The demo runs without credentials. [Preview the dashboard](screenshots/dashboard.png).

For optional Groq-generated coaching, copy `.env.example` to `.env` and set `GROQ_API_KEY`. The rule-based workflow also works when the provider is unavailable.

## How the dashboard works

- **Skill evidence.** The app detects whole skills and common aliases. It separates text columns when a PDF has a consistent gap between them and recognizes common denials of experience across wrapped lines. The review screen shows the original evidence and lets you correct the results.
- **Role coverage.** Required skills drive the main score. Preferred skills have a separate coverage figure. The built-in role checklists treat each skill as required.
- **Jobs to explore.** Compare the selected job with your reviewed resume, then compare other role checklists alongside it. Each role shows matched and missing skills and links to search for openings on LinkedIn and Indeed. You can add your preferred location to those searches. [See the comparison](screenshots/jobs.png).
- **Priority actions.** The overview shows up to three gaps with the requirement, resume evidence when available, and a small project linked to its learning step. Each project lists what to produce and how to check the result.
- **Practice hiring review.** ATS, recruiter, hiring manager, and technical panel views each show a concern, its supporting evidence, and a practical next step. [See the practice review](screenshots/hiring.png).
- **Learning and interview prep.** A prerequisite-aware roadmap orders the skill gaps and gives each one a project brief. Interview questions help you practice explaining the work.

The seven stages share request-local state. Resume evidence feeds role matching and gap analysis, then the learning planner, career strategist, interview coach, and practice hiring review. The dashboard includes the actual run log.

### Compare before applying

The job-fit view uses the same required and preferred skills you confirmed during review. It shows any quoted requirements for experience, education, location, or work authorization as items to check before applying. Role suggestions use built-in skill checklists. Read the requirements in each actual posting when you open the search results.

### Job openings

The dashboard reads [public Ashby postings](https://developers.ashbyhq.com/docs/public-job-posting-api) from [ten selected employer boards](core/openings.py). Each card links to the full listing and the employer's application form. You decide whether to apply and submit your application on the employer's site.

- The feed includes up to 50 recently published technical openings per board with at least two recognized skills and a matching pair of listing and application links. Employers may close a job between refreshes.
- Matching and filtering run in your browser. Listings need at least one skill you confirmed. More shared skills rank first, followed by the share of detected skills matched and listing date. These counts include optional skills and cannot establish eligibility.
- The public site schedules a refresh every six hours. Flask fetches listings on demand and caches the public feed for 15 minutes. The dashboard shows the refresh time, flags unavailable boards and hides feeds older than 48 hours. Resume analysis works independently of the job feed.

### Upload handling

PDFs are limited to 8 MB and 20 pages each. Job descriptions can contain up to 16,000 characters. Choose PDFs with selectable text.

**Public site.** The first review loads [Pyodide](https://github.com/pyodide/pyodide/releases/tag/314.0.8) and [pypdf](https://pypdf.readthedocs.io/) from the same site. A browser worker runs the shared Python review and scoring code with AI disabled. Files, extracted text and skills stay in the browser. From a report, choose **Upload resume & job description** to change a file or **Clear files and start over** to reset the form.

**Local Flask app.** Flask reads PDFs with pdfplumber, processes each upload within its request and sends analysis responses with `Cache-Control: no-store`. The two PDF readers can extract text in different orders on complex layouts. Check the evidence before scoring. With Groq enabled, the app sends the target role and structured skill context. The PDF and source lines stay in the application.

`python api.py` is for local development. To host the Flask app, serve `api:app` through a production WSGI server. The dashboard and API share an origin by default. Set `CAREERLAUNCH_ALLOWED_ORIGINS` to a comma-separated list only if you serve a separate frontend.

## PyTorch model experiment

The Streamlit demo uses a separate Siamese Transformer checkpoint for resume–job similarity and skill extraction. It has its own synthetic sample and displays similarity separately from skill coverage.

```bash
python -m pip install -r requirements-model.txt
python -m streamlit run app/model_streamlit_app.py
python -m training.benchmark --details
```

The [benchmark cases](training/benchmark_cases.json) contain 15 hand-labeled synthetic resumes and five job descriptions. The benchmark measures skill extraction precision, recall, and F1, plus how often each method orders candidates by the labeled skill coverage. Treat the results as a small diagnostic for this sample.

| Method | Precision | Recall | F1 | Correct candidate order |
| --- | ---: | ---: | ---: | ---: |
| Flask keyword matcher | 98.0% | 92.6% | 95.2% | 14/15 |
| Streamlit keyword baseline | 94.4% | 94.4% | 94.4% | 15/15 |
| Streamlit checkpoint + keywords | 22.4% | 94.4% | 36.2% | 14/15 |

The checkpoint added false positives and matched the Streamlit keyword baseline on recall for this sample. The model remains experimental.

## Held-out scoring benchmark

The [held-out cases](training/benchmark_context_cases.json) label 24 fictional resumes and eight job descriptions. The runner creates single-column, two-column, and two-page PDFs and reads them through the app. Both scoring methods use the same skill vocabulary and extracted text.

```bash
python -m pip install -r requirements.txt "PyMuPDF>=1.24,<2"
python -m training.benchmark_context --details
```

| Measure | Whole-term keywords | Context-aware scoring |
| --- | ---: | ---: |
| Positive resume evidence F1 | 84.5% | 97.9% |
| Required-skill classification F1 | 73.3% | 100.0% |
| Preferred-skill classification F1 | 0.0% | 96.8% |
| Mean absolute error in required coverage | 26.8 pp | 1.4 pp |
| Correct candidate order | 14/20 | 20/20 |

Context-aware scoring identified 96% of explicit denials in this sample. Two-page PDFs had the lowest positive-evidence F1 at 91.4%.

### Tricky resumes

The [fresh cases](training/benchmark_context_stress_cases.json) cover 18 fictional resumes and six job descriptions. They include multi-page and two-column layouts, wrapped denials, and sentences that contrast one skill with another. Compare the current app with the previous version using the same labeled inputs.

```bash
git worktree add --detach ../careerlaunch-before 38948c7
python -m training.benchmark_context --cases training/benchmark_context_stress_cases.json --baseline-checkout ../careerlaunch-before
```

| Measure | Previous version | Current version |
| --- | ---: | ---: |
| Positive resume evidence F1 | 94.0% | 100.0% |
| Explicit denials found | 73.1% | 100.0% |
| Two-column evidence F1 | 90.9% | 100.0% |
| Two-page evidence F1 | 88.9% | 100.0% |
| Mean absolute error in required coverage | 7.3 pp | 0.0 pp |

This is a small synthetic regression set. It exposed a missed “no exposure to” phrasing that was fixed during development.

## Run tests

```bash
python -m unittest discover -s tests -v
```

To check the public build with Chrome installed, run the following commands. Building downloads pinned browser dependencies and public listings. The browser test uses fictional PDFs and controlled job examples.

```bash
python -m pip install playwright==1.66.1
python -m scripts.build_demo _site
python -m tests.browser_smoke _site --channel chrome
```

Built by [Madhav Mittal](https://github.com/madhav1431-create) for the Microsoft Agents League Hackathon. Released under the [MIT License](LICENSE).
