"""Real result objects from each tool's own package, and fake runs that return them.

The tools themselves are tested in their own repositories; here the point is that the
platform passes the right requests between them and handles their results and failures.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app_builder.models import AppSpec, BuildReport, BuildResult, Feature, TestRun
from blog_agent.models import BlogPost, Section
from email_agent.models import Email, EmailRequest, EmailSet
from post_agent.models import Post, PostRequest, PostSet

from aiplatform.tools import Tool, default_tools


def blog_post(title: str = "Python Virtual Environments: A Beginner's Guide") -> BlogPost:
    return BlogPost(
        title=title, meta_description="Learn what virtual environments are and how to use "
                                      "them to keep every project's packages separate.",
        slug="python-virtual-environments", primary_keyword="python virtual environments",
        intro="Every Python project needs its own packages.",
        sections=[Section(heading="What a Virtual Environment Is", content="It is a folder."),
                  Section(heading="Creating One With venv", content="Run python -m venv."),
                  Section(heading="Common Mistakes", content="Forgetting to activate it.")],
        conclusion="Use one per project.", target_words=900)


def post_set(text: str = "Most Python bugs I fixed this year were not bugs.") -> PostSet:
    return PostSet(request=PostRequest(idea="An idea"), posts=[
        Post(angle="story", post_format="story", text=text + "\n\nThey were packages.",
             hashtags=["#Python", "#Programming"])])


def email_set(subject: str = "New article: Python virtual environments") -> EmailSet:
    return EmailSet(request=EmailRequest(purpose="Announce my article"), emails=[
        Email(approach="direct", subject=subject, greeting="Hi there,",
              body="I just published a guide to virtual environments.\n\nGive it a read?",
              sign_off="Best,\nGagandeep")], email_type="announcement")


def build_result(title: str = "Habit Tracker") -> BuildResult:
    return BuildResult(
        spec=AppSpec(title=title, summary="Track daily habits and streaks.",
                     features=[Feature(name="add a habit"), Feature(name="streak count")]),
        code="import streamlit as st\nst.title('Habit Tracker')\n",
        requirements="streamlit>=1.38\n", readme="# Habit Tracker\n",
        report=BuildReport(score=94, passed=True, explanation="ok", checks=[],
                           test_run=TestRun(ran=True, buttons=["Add", "Reset"], clicked=2)))


RESULTS = {"blog": blog_post, "linkedin": post_set, "email": email_set, "app": build_result}


def fake_tools(fail: set[str] | None = None) -> tuple[dict[str, Tool], dict[str, list[Any]]]:
    """The real tool registry with fake runs. Returns the tools and the requests each one
    received; tools named in `fail` raise like a provider outage would."""
    calls: dict[str, list[Any]] = {key: [] for key in RESULTS}
    tools = {}
    for key, tool in default_tools().items():
        def run(req: Any, progress: Any, key: str = key) -> Any:
            calls[key].append(req)
            progress(f"{key} working")
            if fail and key in fail:
                raise RuntimeError(f"all providers failed for {key}")
            return RESULTS[key]()
        tools[key] = replace(tool, run=run)
    return tools, calls
