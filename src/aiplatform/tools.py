"""The four tools behind one interface.

Each tool is its own package (installed from its GitHub repository), so the platform
never copies their code: it builds the tool's request model, runs its agent with a
progress callback, and turns the result into a common Summary.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from aiplatform.models import Summary

Progress = Callable[[str], None]


@dataclass(frozen=True)
class Tool:
    key: str
    name: str
    icon: str
    description: str
    request_model: type[BaseModel]
    run: Callable[[Any, Progress], BaseModel]
    summarize: Callable[[Any], Summary]
    title_of: Callable[[Any], str]
    kind: str = "tool"  # or "workflow"
    minutes: str = "2-5"  # typical time with a small local model


def _score(report: Any, field: str = "score") -> int | None:
    return getattr(report, field, None) if report is not None else None


# -- blog --------------------------------------------------------------------------------


def run_blog(req: Any, progress: Progress) -> BaseModel:
    from blog_agent.agent import BlogAgent
    from blog_agent.llm import build_llm

    return BlogAgent(build_llm(), progress=progress).run(req)


def summarize_blog(post: Any) -> Summary:
    report = post.report
    stats = {"Words": str(post.word_count), "Sections": str(len(post.sections)),
             "Primary keyword": post.primary_keyword}
    if report is not None:
        stats["SEO score"] = f"{report.seo_score}/100"
        stats["Reading time"] = f"{report.reading_minutes} min"
    return Summary(tool="blog", title=post.title, score=_score(report, "quality_score"),
                   ready=None if report is None else report.quality_passed and report.seo_passed,
                   text=post.markdown, text_format="markdown", stats=stats)


# -- LinkedIn ----------------------------------------------------------------------------


def run_linkedin(req: Any, progress: Progress) -> BaseModel:
    from post_agent.agent import PostAgent
    from post_agent.llm import build_llm

    return PostAgent(build_llm(), progress=progress).run(req)


def summarize_linkedin(result: Any) -> Summary:
    post = result.posts[result.best]
    hook = post.text.strip().splitlines()[0] if post.text.strip() else "LinkedIn post"
    return Summary(tool="linkedin", title=hook[:120], score=_score(post.report),
                   ready=None if post.report is None else post.report.passed,
                   text=post.full_text, stats={
                       "Variations": str(len(result.posts)),
                       "Characters": str(len(post.full_text)),
                       "Hashtags": " ".join(post.hashtags) or "none",
                       "Format": post.post_format})


# -- email -------------------------------------------------------------------------------


def run_email(req: Any, progress: Progress) -> BaseModel:
    from email_agent.agent import EmailAgent
    from email_agent.llm import build_llm

    return EmailAgent(build_llm(), progress=progress).run(req)


def summarize_email(result: Any) -> Summary:
    email = result.emails[result.best]
    return Summary(tool="email", title=email.subject, score=_score(email.report),
                   ready=None if email.report is None else email.report.passed,
                   text=f"Subject: {email.subject}\n\n{email.text}", stats={
                       "Variations": str(len(result.emails)),
                       "Words": str(email.word_count),
                       "Type": result.email_type or "auto"})


# -- app builder -------------------------------------------------------------------------


def run_app(req: Any, progress: Progress) -> BaseModel:
    from app_builder.agent import AppBuilder
    from app_builder.llm import build_llm

    return AppBuilder(build_llm(), progress=progress).build(req)


def summarize_app(result: Any) -> Summary:
    report = result.report
    run = report.test_run
    return Summary(tool="app", title=result.spec.title, score=report.score,
                   ready=report.passed, text=result.code, text_format="python", stats={
                       "Lines": str(result.lines),
                       "Buttons tested": f"{run.clicked}/{len(run.buttons)}",
                       "Errors in final run": str(len(run.errors)),
                       "Requirements": ", ".join(result.requirements.split())})


def default_tools() -> dict[str, Tool]:
    """The four tools, with their request models imported from their own packages."""
    from app_builder.models import BuildRequest
    from blog_agent.models import BlogRequest
    from email_agent.models import EmailRequest
    from post_agent.models import PostRequest

    return {
        "blog": Tool("blog", "Blog Writing Agent", "📝",
                     "SEO-ready blog posts on target length, with an editor review",
                     BlogRequest, run_blog, summarize_blog, lambda r: r.topic,
                     minutes="5-10"),
        "linkedin": Tool("linkedin", "LinkedIn Post Generator", "💼",
                         "Posts with the hook before 'see more' and the right length",
                         PostRequest, run_linkedin, summarize_linkedin, lambda r: r.idea),
        "email": Tool("email", "AI Email Generator", "✉️",
                      "Ready-to-send emails that cover every key point",
                      EmailRequest, run_email, summarize_email, lambda r: r.purpose),
        "app": Tool("app", "AI App Builder", "🛠️",
                    "Working Streamlit apps, run headless with every button clicked",
                    BuildRequest, run_app, summarize_app, lambda r: r.idea, minutes="4-8"),
    }
