"""Workflows: tools that hand their output to the next tool.

Content Launch Kit:  topic -> blog post -> LinkedIn post based on the article
                                        -> announcement email for the article
App Launch:          idea  -> tested app -> LinkedIn post that shows it off

A failing step is recorded and the steps that do not depend on it still run, so one
provider hiccup does not throw away a finished blog post.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from statistics import mean
from typing import Any

from email_agent import checks as email_checks

from aiplatform.models import (
    AppLaunchRequest,
    LaunchKitRequest,
    StepResult,
    Summary,
    WorkflowResult,
)
from aiplatform.tools import Progress, Tool

log = logging.getLogger(__name__)
LABELS = {"blog": "Blog post", "linkedin": "LinkedIn post", "email": "Announcement email",
          "app": "App"}


def article_brief(blog: Any) -> str:
    """What the LinkedIn writer gets: the article's point, not its body. Given the whole
    article, a small model copies its headings and code into the post; a promotion post
    only needs the title, the summary, the opening, what it covers and how it ends."""
    return "\n".join([
        f"Article title: {blog.title}", f"Summary: {blog.meta_description}", "",
        f"Opening: {blog.intro}", "", "What it covers:",
        *(f"- {s.heading}" for s in blog.sections), "", blog.conclusion,
    ])


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 3}


def article_subject(current: str, title: str) -> str:
    """Keep the email's subject when it names the article; otherwise a plain one that
    does (a small model sometimes turns the instruction itself into the subject)."""
    short = title.split(":")[0].strip()
    if len(_words(current) & _words(short)) >= min(2, len(_words(short))):
        return current
    for subject in (f"New article: {short}", f"New article: {title}", short, title):
        if not email_checks.subject_problems(subject):
            return subject
    return current


def _step(tools: dict[str, Tool], key: str, request: Any, progress: Progress,
          label: str, adjust: Callable[[Any], Any] | None = None) -> tuple[StepResult, Any]:
    tool = tools[key]
    try:
        result = tool.run(request, lambda m: progress(f"{label}: {m}"))
        if adjust is not None:
            result = adjust(result)
    except Exception as exc:  # any provider or agent failure ends this step only
        log.warning("%s step failed: %s", key, exc)
        progress(f"{label}: failed ({exc})")
        return StepResult(tool=key, ok=False, error=str(exc)[:500]), None
    summary = tool.summarize(result)
    return StepResult(tool=key, ok=True, summary=summary,
                      result=result.model_dump(mode="json")), result


def launch_kit(tools: dict[str, Tool], req: LaunchKitRequest,
               progress: Progress) -> WorkflowResult:
    steps: list[StepResult] = []
    progress("Step 1 of 3: writing the blog post")
    blog_req = tools["blog"].request_model(
        topic=req.topic, audience=req.audience, keywords=req.keywords,
        target_words=req.target_words, review=req.review)
    step, blog = _step(tools, "blog", blog_req, progress, "Blog")
    steps.append(step)
    if blog is None:
        return WorkflowResult(workflow="launch-kit", steps=steps)

    headings = [s.heading for s in blog.sections][:2]
    progress("Step 2 of 3: LinkedIn post based on the article")
    post_req = tools["linkedin"].request_model(
        idea=f"I just published a new article: {blog.title}",
        source_text=article_brief(blog)[:12000], audience=req.audience, variations=1,
        review=req.review)
    steps.append(_step(tools, "linkedin", post_req, progress, "LinkedIn")[0])

    progress("Step 3 of 3: announcement email")
    email_req = tools["email"].request_model(
        purpose=f'Tell {req.email_to} about my new article "{blog.title}" and invite '
                "them to read it",
        points=[blog.meta_description, *(f"It covers {h}" for h in headings)],
        email_type="announcement", recipient_role=req.email_to,
        sender_name=req.sender_name, length="short", variations=1, review=req.review)
    def name_the_article(emails: Any) -> Any:
        for email in emails.emails:
            subject = article_subject(email.subject, blog.title)
            if subject != email.subject:
                email.subject_alternatives = [email.subject, *email.subject_alternatives]
                email.subject = subject
        return emails

    steps.append(_step(tools, "email", email_req, progress, "Email", name_the_article)[0])
    return WorkflowResult(workflow="launch-kit", steps=steps)


def app_launch(tools: dict[str, Tool], req: AppLaunchRequest,
               progress: Progress) -> WorkflowResult:
    steps: list[StepResult] = []
    progress("Step 1 of 2: building and testing the app")
    app_req = tools["app"].request_model(idea=req.idea, features=req.features,
                                         fix_rounds=req.fix_rounds, review=req.review)
    step, app = _step(tools, "app", app_req, progress, "App")
    steps.append(step)
    if app is None:
        return WorkflowResult(workflow="app-launch", steps=steps)

    run = app.report.test_run
    facts = "\n".join([
        f"App: {app.spec.title}", f"What it does: {app.spec.summary}",
        "Features:", *(f"- {f.name}" for f in app.spec.features),
        f"Built with Python and Streamlit, {app.lines} lines of code.",
        f"Tested automatically: {run.clicked} button(s) clicked, "
        f"{'no errors' if not run.errors else f'{len(run.errors)} error(s) left'}.",
    ])
    progress("Step 2 of 2: LinkedIn post about the app")
    post_req = tools["linkedin"].request_model(
        idea=f"I built {app.spec.title}: {app.spec.summary}", source_text=facts,
        variations=1, review=req.review)
    steps.append(_step(tools, "linkedin", post_req, progress, "LinkedIn")[0])
    return WorkflowResult(workflow="app-launch", steps=steps)


def summarize_workflow(result: WorkflowResult) -> Summary:
    done = [s for s in result.steps if s.ok and s.summary]
    scores = [s.summary.score for s in done if s.summary.score is not None]
    first = done[0].summary if done else None
    parts = []
    for step in result.steps:
        label = LABELS.get(step.tool, step.tool)
        if not step.ok:
            parts.append(f"## {label}\n\nFailed: {step.error}")
            continue
        s = step.summary
        body = s.text if s.text_format == "markdown" else \
            f"```{'python' if s.text_format == 'python' else 'text'}\n{s.text}\n```"
        parts.append(f"## {label} ({s.score if s.score is not None else '–'}/100)\n\n{body}")
    expected = {"launch-kit": 3, "app-launch": 2}.get(result.workflow, len(result.steps))
    return Summary(
        tool=result.workflow, title=first.title if first else "Workflow failed",
        score=round(mean(scores)) if scores else None,
        ready=len(done) == expected and all(s.summary.ready for s in done),
        text="\n\n".join(parts), text_format="markdown",
        stats={"Steps finished": f"{len(done)}/{expected}",
               **{LABELS.get(s.tool, s.tool): (f"{s.summary.score}/100" if s.ok and
                                               s.summary.score is not None else
                                               "failed" if not s.ok else "–")
                  for s in result.steps}})


def add_workflows(tools: dict[str, Tool]) -> dict[str, Tool]:
    """The tools plus the workflows that chain them (bound to these same tools)."""
    out = dict(tools)
    out["launch-kit"] = Tool(
        "launch-kit", "Content Launch Kit", "🚀",
        "One topic: a blog post, a LinkedIn post that promotes it and an announcement "
        "email", LaunchKitRequest, lambda req, p: launch_kit(tools, req, p),
        summarize_workflow, lambda r: r.topic, kind="workflow", minutes="10-20")
    out["app-launch"] = Tool(
        "app-launch", "App Launch", "📣",
        "An app idea: a tested app and a LinkedIn post that shows it off",
        AppLaunchRequest, lambda req, p: app_launch(tools, req, p), summarize_workflow,
        lambda r: r.idea, kind="workflow", minutes="6-12")
    return out
