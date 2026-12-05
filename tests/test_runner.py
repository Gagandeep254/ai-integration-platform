import pytest
from pydantic import ValidationError

from aiplatform.runner import Platform, UnknownTool
from aiplatform.store import JobStore
from tests.fakes import fake_tools


def platform(tmp_path=None, fail=None):
    tools, calls = fake_tools(fail)
    store = JobStore(tmp_path / "jobs.db" if tmp_path else ":memory:")
    return Platform(tools=tools, store=store), calls


def test_queued_job_runs_in_the_background_and_is_saved():
    p, calls = platform()
    job = p.submit("blog", {"topic": "Python virtual environments"})
    assert job.state == "queued"
    done = p.wait(job.id, timeout=10)
    assert done.state == "done" and done.summary.title.startswith("Python Virtual")
    assert done.result["slug"] == "python-virtual-environments"
    assert [line.message for line in done.progress] == ["blog working"]
    assert done.seconds is not None and calls["blog"][0].topic == job.title


def test_failed_job_records_the_error_and_the_platform_keeps_working():
    p, _ = platform(fail={"email"})
    failed = p.run_now("email", {"purpose": "Ask for a meeting"})
    assert failed.state == "failed" and "all providers failed" in failed.error
    assert p.run_now("linkedin", {"idea": "Something I learned"}).state == "done"


def test_workflow_runs_as_one_job():
    p, calls = platform()
    job = p.run_now("launch-kit", {"topic": "Python virtual environments"})
    assert job.state == "done" and len(job.result["steps"]) == 3
    assert [line.message for line in job.progress][:2] == [
        "Step 1 of 3: writing the blog post", "Blog: blog working"]


def test_requests_are_validated_by_each_tools_own_model():
    p, _ = platform()
    with pytest.raises(ValidationError):
        p.submit("blog", {"topic": "x"})  # BlogRequest: at least 3 characters
    with pytest.raises(ValidationError):
        p.submit("app", {"idea": "A todo app", "fix_rounds": 99})
    with pytest.raises(UnknownTool):
        p.submit("video", {})
    assert p.history() == []


def test_history_survives_a_restart_and_unfinished_jobs_are_marked(tmp_path):
    p, _ = platform(tmp_path)
    p.run_now("blog", {"topic": "Python virtual environments"})
    stuck = p._new_job("email", {"purpose": "Ask for a meeting"})  # never ran
    p.shutdown()
    reopened = JobStore(tmp_path / "jobs.db")
    jobs = {j.tool: j for j in reopened.list()}
    assert jobs["blog"].state == "done"
    assert jobs["email"].state == "failed" and "restarted" in jobs["email"].error
    assert reopened.stats() == {"done": 1, "failed": 1}
    assert reopened.delete(stuck.id) and reopened.get(stuck.id) is None


def test_history_filters_by_tool_newest_first():
    p, _ = platform()
    for topic in ("First topic here", "Second topic here"):
        p.run_now("blog", {"topic": topic})
    p.run_now("email", {"purpose": "Ask for a meeting"})
    assert [j.title for j in p.history(tool="blog")] == ["Second topic here",
                                                         "First topic here"]
    assert len(p.history(limit=2)) == 2
