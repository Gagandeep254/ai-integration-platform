from dataclasses import replace

from aiplatform.models import AppLaunchRequest, LaunchKitRequest
from aiplatform.tools import summarize_app, summarize_blog, summarize_email, summarize_linkedin
from aiplatform.workflows import (
    add_workflows,
    app_launch,
    article_brief,
    article_subject,
    launch_kit,
    summarize_workflow,
)
from tests.fakes import blog_post, build_result, email_set, fake_tools, post_set


def noop(_):
    return None


def test_every_tool_result_becomes_the_same_summary():
    blog = summarize_blog(blog_post())
    assert blog.title.startswith("Python Virtual") and blog.text_format == "markdown"
    assert blog.text.startswith("# Python Virtual") and blog.stats["Sections"] == "3"
    assert blog.score is None and blog.ready is None  # no report: never claim a score
    post = summarize_linkedin(post_set())
    assert post.title == "Most Python bugs I fixed this year were not bugs."
    assert "#Python" in post.text and post.stats["Hashtags"] == "#Python #Programming"
    email = summarize_email(email_set())
    assert email.text.startswith("Subject: New article") and "Hi there," in email.text
    app = summarize_app(build_result())
    assert (app.score, app.ready, app.text_format) == (94, True, "python")
    assert app.stats["Buttons tested"] == "2/2"


def test_launch_kit_hands_the_article_to_the_next_tools():
    tools, calls = fake_tools()
    req = LaunchKitRequest(topic="Python virtual environments", audience="students",
                           email_to="my students", sender_name="Gagandeep")
    result = launch_kit(tools, req, noop)
    assert [s.tool for s in result.steps] == ["blog", "linkedin", "email"]
    assert all(s.ok for s in result.steps)
    blog_req, post_req, email_req = calls["blog"][0], calls["linkedin"][0], calls["email"][0]
    assert blog_req.topic == "Python virtual environments" and blog_req.audience == "students"
    assert post_req.source_text.startswith("Article title: Python Virtual Environments")
    assert "Python Virtual Environments" in post_req.idea and post_req.variations == 1
    assert "my students" in email_req.purpose and email_req.email_type == "announcement"
    assert email_req.points[0].startswith("Learn what virtual environments")
    assert email_req.points[1:] == ["It covers What a Virtual Environment Is",
                                    "It covers Creating One With venv"]
    assert email_req.sender_name == "Gagandeep"


def test_a_failed_step_does_not_lose_the_others():
    tools, calls = fake_tools(fail={"linkedin"})
    result = launch_kit(tools, LaunchKitRequest(topic="Python virtual environments"), noop)
    assert [s.ok for s in result.steps] == [True, False, True]
    assert "all providers failed" in result.step("linkedin").error
    summary = summarize_workflow(result)
    assert summary.ready is False and summary.stats["Steps finished"] == "2/3"
    assert "## LinkedIn post\n\nFailed:" in summary.text


def test_without_a_blog_post_nothing_else_runs():
    tools, calls = fake_tools(fail={"blog"})
    result = launch_kit(tools, LaunchKitRequest(topic="Python virtual environments"), noop)
    assert len(result.steps) == 1 and not calls["linkedin"] and not calls["email"]
    assert summarize_workflow(result).title == "Workflow failed"


def test_app_launch_describes_the_tested_app_in_the_post():
    tools, calls = fake_tools()
    result = app_launch(tools, AppLaunchRequest(idea="A habit tracker",
                                                features=["add a habit"]), noop)
    assert all(s.ok for s in result.steps)
    assert calls["app"][0].features == ["add a habit"]
    source = calls["linkedin"][0].source_text
    assert "App: Habit Tracker" in source and "- streak count" in source
    assert "2 button(s) clicked, no errors" in source


def test_workflow_summary_combines_every_step():
    tools, _ = fake_tools()
    summary = summarize_workflow(launch_kit(tools, LaunchKitRequest(topic="Python venv"), noop))
    assert summary.title.startswith("Python Virtual")
    assert summary.text.index("## Blog post") < summary.text.index("## LinkedIn post") \
        < summary.text.index("## Announcement email")
    assert summary.score is None  # the fake results carry no reports
    registry = add_workflows(tools)
    assert registry["launch-kit"].kind == "workflow" and registry["blog"].kind == "tool"


def test_post_gets_a_brief_of_the_article_not_its_body():
    brief = article_brief(blog_post())
    assert brief.startswith("Article title: Python Virtual Environments")
    assert "- Creating One With venv" in brief and brief.endswith("\n\nUse one per project.")
    assert "Run python -m venv." not in brief  # section bodies stay out


def test_email_subject_always_names_the_article():
    title = "Advanced Python Virtual Environments: Beyond the Basics"
    instruction = "Tell my newsletter subscribers about my new article"
    expected = "New article: Advanced Python Virtual Environments"
    assert article_subject(instruction, title) == expected
    kept = "Python virtual environments, explained"
    assert article_subject(kept, title) == kept


def test_launch_kit_fixes_a_subject_that_misses_the_article():
    tools, _ = fake_tools()
    tools["email"] = replace(tools["email"],
                             run=lambda req, p: email_set("Tell my subscribers about it"))
    result = launch_kit(tools, LaunchKitRequest(topic="Python virtual environments"), noop)
    email = result.step("email").result["emails"][0]
    assert email["subject"] == "New article: Python Virtual Environments"
    assert email["subject_alternatives"][0] == "Tell my subscribers about it"
    assert result.step("email").summary.text.startswith("Subject: New article: Python")
