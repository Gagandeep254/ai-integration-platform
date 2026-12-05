"""Streamlit UI for the AI Integration Platform.  Run:  streamlit run app/streamlit_app.py"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any, get_args

import streamlit as st
from pydantic import ValidationError

from aiplatform.models import Job
from aiplatform.runner import Platform
from aiplatform.store import JobStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

st.set_page_config(page_title="AI Integration Platform", page_icon="🧩", layout="wide")

STATE_ICON = {"queued": "⏳", "running": "🔄", "done": "✅", "failed": "❌"}


@st.cache_resource
def _platform(db: str) -> Platform:
    return Platform(store=JobStore(db))


def get_platform() -> Platform:
    """One platform per history file, so the job queue survives reruns."""
    return _platform(os.environ.get("AIPLATFORM_DB", "data/history.db"))


def choices(model: Any, field: str) -> list[str]:
    return list(get_args(model.model_fields[field].annotation))


def lines(text: str, limit: int = 10) -> list[str]:
    return [x.strip() for x in text.splitlines() if x.strip()][:limit]


def providers() -> list[str]:
    from app_builder.config import provider_specs

    return [f"{s.name} · {s.model or 'auto model'}" for s in provider_specs()]


# -- forms: one per tool, each builds that tool's own request ----------------------------


def form_blog(model: Any) -> dict[str, Any] | None:
    with st.form("blog"):
        topic = st.text_input("Topic", placeholder="Python virtual environments for beginners")
        c1, c2, c3 = st.columns(3)
        audience = c1.text_input("Audience", value="beginners")
        tone = c2.selectbox("Tone", choices(model, "tone"))
        words = c3.slider("Target words", 400, 3000, 1200, step=100)
        keywords = st.text_input("Keywords (comma separated, optional)")
        review = st.checkbox("Editor review", value=True)
        if st.form_submit_button("Write the blog post", type="primary"):
            return {"topic": topic, "audience": audience, "tone": tone, "target_words": words,
                    "keywords": [k.strip() for k in keywords.split(",") if k.strip()],
                    "review": review}
    return None


def form_linkedin(model: Any) -> dict[str, Any] | None:
    with st.form("linkedin"):
        idea = st.text_area("What is the post about?", height=80,
                            placeholder="What I learned building my first AI agent")
        source = st.text_area("Article or notes to base it on (optional)", height=100)
        c1, c2, c3, c4 = st.columns(4)
        audience = c1.text_input("Audience", value="professionals")
        tone = c2.selectbox("Tone", choices(model, "tone"))
        length = c3.selectbox("Length", choices(model, "length"), index=1)
        variations = c4.select_slider("Variations", [1, 2, 3], value=2)
        if st.form_submit_button("Write the post", type="primary"):
            return {"idea": idea, "source_text": source, "audience": audience, "tone": tone,
                    "length": length, "variations": variations}
    return None


def form_email(model: Any) -> dict[str, Any] | None:
    with st.form("email"):
        purpose = st.text_input("What should the email achieve?",
                                placeholder="Ask Sarah for a 20-minute call about the budget")
        points = st.text_area("Key points (one per line)", height=100)
        c1, c2, c3 = st.columns(3)
        recipient = c1.text_input("Recipient name")
        sender = c2.text_input("Your name")
        email_type = c3.selectbox("Type", choices(model, "email_type"))
        c4, c5, c6 = st.columns(3)
        tone = c4.selectbox("Tone", choices(model, "tone"), index=1)
        length = c5.selectbox("Length", choices(model, "length"), index=1)
        variations = c6.select_slider("Variations", [1, 2, 3], value=2)
        if st.form_submit_button("Write the email", type="primary"):
            return {"purpose": purpose, "points": lines(points), "recipient_name": recipient,
                    "sender_name": sender, "email_type": email_type, "tone": tone,
                    "length": length, "variations": variations}
    return None


def form_app(model: Any) -> dict[str, Any] | None:
    with st.form("app"):
        idea = st.text_area("What should the app do?", height=80,
                            placeholder="A habit tracker where I can tick off daily habits")
        features = st.text_area("Features it must have (one per line)", height=100)
        c1, c2 = st.columns(2)
        rounds = c1.slider("Repair rounds", 0, 6, 3)
        review = c2.checkbox("AI code review", value=True)
        if st.form_submit_button("Build the app", type="primary"):
            return {"idea": idea, "features": lines(features, 8), "fix_rounds": rounds,
                    "review": review}
    return None


def form_launch_kit(model: Any) -> dict[str, Any] | None:
    st.info("Writes a blog post, then a LinkedIn post based on that article, then an email "
            "that announces it.")
    with st.form("launch-kit"):
        topic = st.text_input("Topic", placeholder="Retrieval-augmented generation explained")
        c1, c2 = st.columns(2)
        audience = c1.text_input("Audience", value="beginners")
        words = c2.slider("Blog length (words)", 400, 3000, 900, step=100)
        keywords = st.text_input("Keywords (comma separated, optional)")
        c3, c4 = st.columns(2)
        email_to = c3.text_input("Email goes to", value="my newsletter subscribers")
        sender = c4.text_input("Your name")
        if st.form_submit_button("Create the launch kit", type="primary"):
            return {"topic": topic, "audience": audience, "target_words": words,
                    "keywords": [k.strip() for k in keywords.split(",") if k.strip()],
                    "email_to": email_to, "sender_name": sender}
    return None


def form_app_launch(model: Any) -> dict[str, Any] | None:
    st.info("Builds and tests the app, then writes a LinkedIn post about it.")
    with st.form("app-launch"):
        idea = st.text_area("What should the app do?", height=80)
        features = st.text_area("Features it must have (one per line)", height=100)
        if st.form_submit_button("Build and announce", type="primary"):
            return {"idea": idea, "features": lines(features, 8)}
    return None


FORMS = {"blog": form_blog, "linkedin": form_linkedin, "email": form_email, "app": form_app,
         "launch-kit": form_launch_kit, "app-launch": form_app_launch}


# -- showing jobs -----------------------------------------------------------------------


def show_summary(job: Job, key: str) -> None:
    s = job.summary
    m1, m2, m3 = st.columns(3)
    m1.metric("Score", f"{s.score}/100" if s.score is not None else "–")
    m2.metric("Status", "Ready" if s.ready else "Needs work" if s.ready is not None else "–")
    m3.metric("Time", f"{job.seconds:.0f}s" if job.seconds is not None else "–")
    if s.stats:
        st.caption(" · ".join(f"**{k}:** {v}" for k, v in s.stats.items()))
    if s.text_format == "markdown":
        with st.container(border=True):
            st.markdown(s.text)
    else:
        st.code(s.text, language="python" if s.text_format == "python" else None,
                wrap_lines=s.text_format == "text")
    extension = {"markdown": "md", "python": "py", "text": "txt"}[s.text_format]
    b1, b2 = st.columns(2)
    b1.download_button(f"Download .{extension}", s.text, file_name=f"{job.tool}.{extension}",
                       key=f"dl-{key}")
    if job.tool == "app" and job.result:
        from app_builder.models import BuildResult

        result = BuildResult.model_validate(job.result)
        b2.download_button("Download project (.zip)", result.zip_bytes(),
                           file_name=f"{result.folder}.zip", mime="application/zip",
                           key=f"zip-{key}")


def show_job(job: Job, key: str) -> None:
    tool = get_platform().tools.get(job.tool)
    name = f"{tool.icon} {tool.name}" if tool else job.tool
    st.markdown(f"**{name}**: {job.title}  \n{STATE_ICON[job.state]} {job.state}")
    if job.progress:
        with st.expander("Progress", expanded=job.state == "running"):
            st.markdown("\n".join(f"- {p.message}" for p in job.progress[-25:]))
    if job.state == "failed":
        st.error(job.error)
    elif job.state == "done" and job.summary:
        show_summary(job, key)


@st.fragment(run_every=2)
def live_job(job_id: str) -> None:
    """Refreshes every two seconds until the job has finished."""
    job = get_platform().get(job_id)
    if job is None:
        return
    show_job(job, f"live-{job_id}")
    if job.state in {"done", "failed"} and st.session_state.get("finished") != job_id:
        st.session_state["finished"] = job_id
        st.rerun()  # one full rerun stops the timer


def finished_job(job_id: str) -> None:
    job = get_platform().get(job_id)
    if job is not None:
        show_job(job, f"done-{job_id}")


def show_active(tool_key: str) -> None:
    job_id = st.session_state.get(f"job-{tool_key}")
    if not job_id:
        return
    st.divider()
    job = get_platform().get(job_id)
    if job is not None and job.state in {"queued", "running"}:
        live_job(job_id)
    else:
        finished_job(job_id)


# -- pages ------------------------------------------------------------------------------


def page_home() -> None:
    platform = get_platform()
    st.title("🧩 AI Integration Platform")
    st.caption("Four AI tools and the workflows that connect them. Everything runs in the "
               "background, one job at a time, and every result is kept in the history.")
    jobs = platform.history(limit=200)
    done = [j for j in jobs if j.state == "done"]
    scores = [j.summary.score for j in done if j.summary and j.summary.score is not None]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Jobs finished", len(done))
    m2.metric("Ready to use", sum(1 for j in done if j.summary and j.summary.ready))
    m3.metric("Average score", f"{sum(scores) / len(scores):.0f}" if scores else "–")
    m4.metric("Running or queued", sum(1 for j in jobs if j.state in {"queued", "running"}))

    for kind, heading in (("tool", "Tools"), ("workflow", "Workflows")):
        st.subheader(heading)
        items = [t for t in platform.tools.values() if t.kind == kind]
        for col, tool in zip(st.columns(len(items)), items, strict=True):
            with col.container(border=True):
                st.markdown(f"### {tool.icon}\n**{tool.name}**")
                st.caption(f"{tool.description} · about {tool.minutes} min")
                st.button("Open", key=f"open-{tool.key}", on_click=st.session_state.update,
                          kwargs={"page": tool.key})

    if jobs:
        st.subheader("Recent jobs")
        rows = [{"": STATE_ICON[j.state], "Tool": j.tool, "Title": j.title[:70],
                 "Score": j.summary.score if j.summary else None,
                 "When": datetime.fromtimestamp(j.created).strftime("%d %b %H:%M")}
                for j in jobs[:8]]
        st.dataframe(rows, hide_index=True, use_container_width=True)


def page_tool(key: str) -> None:
    platform = get_platform()
    tool = platform.tools[key]
    st.title(f"{tool.icon} {tool.name}")
    st.caption(f"{tool.description}. Usually takes about {tool.minutes} minutes with a "
               "small local model.")
    payload = FORMS[key](tool.request_model)
    if payload is not None:
        try:
            job = platform.submit(key, payload)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                 for e in exc.errors())
            st.warning(f"Please check the form: {problems}")
        else:
            st.session_state[f"job-{key}"] = job.id
            st.session_state.pop("finished", None)
    show_active(key)


def page_history() -> None:
    platform = get_platform()
    st.title("🗂️ History")
    filter_options = ["all", *platform.tools]
    selected = st.selectbox("Tool", filter_options,
                            format_func=lambda k: "All tools" if k == "all"
                            else platform.tools[k].name)
    jobs = platform.history(tool=None if selected == "all" else selected, limit=100)
    if not jobs:
        st.info("Nothing here yet.")
        return
    labels = {j.id: f"{STATE_ICON[j.state]} {datetime.fromtimestamp(j.created):%d %b %H:%M}"
                    f" · {j.tool} · {j.title[:60]}" for j in jobs}
    job_id = st.radio("Jobs", list(labels), format_func=labels.get, label_visibility="collapsed")
    st.divider()
    job = platform.get(job_id)
    if job is not None and job.state in {"queued", "running"}:
        live_job(job_id)
    elif job is not None:
        show_job(job, f"history-{job_id}")
        if st.button("Delete from history", key=f"del-{job_id}"):
            platform.store.delete(job_id)
            st.rerun()


PAGES = {"home": "🏠 Home", "blog": "📝 Blog", "linkedin": "💼 LinkedIn", "email": "✉️ Email",
         "app": "🛠️ App Builder", "launch-kit": "🚀 Content Launch Kit",
         "app-launch": "📣 App Launch", "history": "🗂️ History"}

with st.sidebar:
    st.header("AI Integration Platform")
    page = st.radio("Go to", list(PAGES), format_func=PAGES.get, key="page",
                    label_visibility="collapsed")
    st.divider()
    configured = providers()
    if configured:
        st.caption("LLM providers, tried in order:")
        for line in configured:
            st.caption(f"✅ {line}")
    else:
        st.error("No provider configured. Copy `.env.example` to `.env` and set "
                 "`OLLAMA_MODEL` (local) or a Groq / Gemini key.")

if page == "home":
    page_home()
elif page == "history":
    page_history()
else:
    page_tool(page)
