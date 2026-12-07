# AI Integration Platform

[![CI](https://github.com/Gagandeep254/ai-integration-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Gagandeep254/ai-integration-platform/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B)
![License](https://img.shields.io/badge/license-MIT-green)

My four AI tools in one place, and the workflows that connect them: one topic becomes a
blog post, a LinkedIn post that promotes it, and an email that announces it.

This is the last project in my AI tools series. Each tool started as its own repository
with its own agent, checks and tests:

| Tool | What it makes |
|---|---|
| [Blog Writing Agent](https://github.com/Gagandeep254/blog-writing-agent) | SEO-ready blog posts on target length, with an editor review |
| [LinkedIn Post Generator](https://github.com/Gagandeep254/linkedin-post-generator) | Posts with the hook before "see more" and the right length |
| [Email Generator](https://github.com/Gagandeep254/email-generator) | Ready-to-send emails that cover every key point |
| [App Builder](https://github.com/Gagandeep254/app-builder) | Streamlit apps that are run headless with every button clicked |

The platform doesn't copy any of that code. It installs the four tools from their
repositories as packages and adds what none of them has on its own: workflows that pass
one tool's output to the next, a job queue so a twenty-minute workflow doesn't block
anything, a history of every result, and one API and one web app for all of it.

Everything runs on your own machine with [Ollama](https://ollama.com), so no API key is
needed. A free Groq or Gemini key works too.

## Screenshots

From the web app on my laptop with `qwen2.5:1.5b` through Ollama. The history shows a real Content Launch Kit run: all three steps finished in about ten minutes with an average score of 91/100.

![Home: the four tools, the two workflows and the job stats](docs/images/home.png)

| The Content Launch Kit form | A finished job in the history |
|---|---|
| ![Content Launch Kit](docs/images/launch-kit.png) | ![History](docs/images/history.png) |

## Workflows

**Content Launch Kit**: one topic in, three pieces out.

```mermaid
flowchart LR
    T[Topic] --> B[Blog Writing Agent<br/>article]
    B -- the article as source --> L[LinkedIn Post Generator<br/>post promoting it]
    B -- title, summary, headings --> E[Email Generator<br/>announcement email]
```

The LinkedIn post is written *from the article*, so it promotes what the post actually
says, and the email's key points come from the article's summary and headings.

**App Launch**: an app idea in, a tested app and a LinkedIn post about it out. The post
is based on what was really built: the features, the size of the app, and how many
buttons the automatic test clicked.

If a step fails (a provider times out, say), it's recorded and the steps that don't
depend on it still run, so a finished blog post is never thrown away because the email
step failed.

## What else it does

- **Background jobs.** Jobs run one at a time in a background thread, since a local model
  can only work on one request at a time anyway. The web app and the API stay responsive,
  and progress messages from each agent show up live.
- **History.** Every job, with its request, progress, result and score, is saved in SQLite
  (part of Python, nothing to install). Unfinished jobs are marked as interrupted after a
  restart instead of hanging forever.
- **One view of every result.** Each tool's result becomes the same summary: title, score,
  ready or not, the text, and a few stats. Workflows combine their steps' summaries.
- **Each tool's own validation.** Requests are checked by the tool's own request model,
  so the platform accepts exactly what the tool accepts.

## Getting started

```bash
git clone https://github.com/Gagandeep254/ai-integration-platform.git
cd ai-integration-platform
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"         # also installs the four tools from GitHub

copy .env.example .env          # macOS/Linux: cp .env.example .env
```

To run it locally with Ollama:

```bash
ollama pull qwen2.5:1.5b
```

```env
OLLAMA_MODEL=qwen2.5:1.5b
LLM_PROVIDERS=ollama
LLM_TIMEOUT_SECONDS=300
```

| How to use it | Command |
|---|---|
| Web app | `streamlit run app/streamlit_app.py` and open http://localhost:8501 |
| REST API | `aiplatform-api`, docs at http://localhost:8000/docs |
| Command line | `aiplatform run launch-kit '{"topic": "Python virtual environments"}'` |
| History | `aiplatform history`, then `aiplatform show JOB_ID` |
| Docker | `docker compose up --build` (UI on 8501, API on 8000) |

The web app has a home dashboard (jobs finished, average score, recent jobs), a page for
each tool and workflow, and a history page where any past result can be opened again.
Results can be downloaded as Markdown, text or Python, and an app as a ready-to-run zip.

## API

```bash
# queue a workflow
curl -X POST http://localhost:8000/jobs/launch-kit \
  -H "Content-Type: application/json" \
  -d '{"topic": "Python virtual environments", "sender_name": "Your Name"}'

# poll it
curl http://localhost:8000/jobs/JOB_ID
```

| Endpoint | What it does |
|---|---|
| `GET /tools` | the tools and workflows, with each one's request schema |
| `POST /tools/{key}/run` | run and wait for the result |
| `POST /jobs/{key}` | queue a job and return at once (202) |
| `GET /jobs` | the history, newest first (`?tool=blog&limit=20`) |
| `GET /jobs/{id}` | progress while it runs, then the summary and the full result |
| `DELETE /jobs/{id}` | remove a job from the history |
| `GET /stats` | job counts by state |

Tool keys: `blog`, `linkedin`, `email`, `app`, `launch-kit`, `app-launch`. Each takes the
same request body as that tool's own API.

## Project structure

```
ai-integration-platform/
├── src/aiplatform/
│   ├── tools.py          # the four tools behind one interface, result summaries
│   ├── workflows.py      # Content Launch Kit and App Launch
│   ├── runner.py         # the platform: registry, job queue, history
│   ├── store.py          # SQLite job history
│   ├── models.py         # jobs, summaries, workflow requests
│   ├── api.py            # FastAPI app
│   └── cli.py            # command line
├── app/streamlit_app.py  # web app
├── tests/                # pytest suite, no API key needed
├── Dockerfile, docker-compose.yml
└── .github/workflows/ci.yml
```

## Tests

```bash
pytest -q
ruff check src tests app
```

There are 24 tests. The tools have their own test suites in their repositories, so these
focus on the platform: that each workflow passes the right data to the next tool, that a
failing step doesn't lose the others, that jobs queue, finish, fail cleanly and survive a
restart, and that the API and every page of the web app work. They use the tools' real
result models with fake runs, so no model is needed. CI runs them on Python 3.11 to 3.13.

## Limitations

- With a small local model on a CPU, the Content Launch Kit takes 10 to 25 minutes (my
  last two runs took 24 and 10 minutes, and both scored 91/100). A free Groq key brings that down to a
  minute or two.
- Jobs run one at a time. That's right for one local model, but a hosted setup with
  several users would want a real queue (Redis or Celery) instead of a thread.
- The web app and the API can share one history file, but each process only runs its own
  jobs, and restarting one marks the other's running jobs as interrupted.

## Author

**Gagandeep Kaur**, AI/ML Engineer · [GitHub](https://github.com/Gagandeep254) ·
[LinkedIn](https://www.linkedin.com/in/gagandeep-kaur-ai)

## License

[MIT](LICENSE)
