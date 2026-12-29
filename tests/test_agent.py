import asyncio
import os
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import main
from agent import Plan, ScrapingAgent
from browser_tools import BrowserManager


@pytest.fixture(autouse=True)
def config(monkeypatch):
    for key in ["SCRAPER_TOKEN", "GEMINI_MODEL", "GEMINI_API_KEY"]:
        monkeypatch.setenv(key, "test")
    monkeypatch.setenv("SCRAPER_HOSTS", "example.com")
    main.jobs.clear()


def test_contract():
    with pytest.raises(ValidationError):
        Plan.model_validate({"action": "answer", "python_code": "untrusted"})


def test_jobs(monkeypatch):
    monkeypatch.setattr(ScrapingAgent, "run", AsyncMock(return_value="Example"))
    with TestClient(main.app) as client:
        assert client.get("/jobs").status_code == 401
        client.headers["X-API-Key"] = "test"
        for url in ["https://different.example", "http://example.com"]:
            assert client.post("/scrape", json={"goal": "title", "url": url}).status_code == 422
        job = client.post("/scrape", json={"goal": "title", "url": "https://example.com"}).json()
        assert client.get("/status/" + job["job_id"]).json()["result"] == "Example"
        assert client.delete("/jobs").status_code == 200


def test_failed_startup(monkeypatch):
    monkeypatch.setattr(ScrapingAgent, "run", AsyncMock(side_effect=RuntimeError("private")))
    job = {"goal": "title", "url": "https://example.com", "steps": []}
    asyncio.run(main.run_agent_job(job))
    assert job["status"] == "FAILED" and job["error"] == "RuntimeError"


@pytest.mark.parametrize(
    "plan,expected",
    [
        (Plan(action="follow", index=0), RuntimeError),
        (Plan(action="answer", quote="wrong"), ValueError),
    ],
)
def test_bounds_and_cleanup(plan, expected):
    browser = AsyncMock()
    browser.__aenter__.return_value.read.return_value = {
        "text": "title",
        "links": [{"url": "https://example.com/b"}],
    }
    agent = ScrapingAgent(
        "goal",
        "https://example.com",
        planner=AsyncMock(return_value=plan),
        browser_factory=lambda: browser,
        max_steps=1,
    )
    with pytest.raises(expected):
        asyncio.run(agent.run())
    browser.__aexit__.assert_awaited_once()


@pytest.mark.skipif(os.getenv("RUN_BROWSER_TEST") != "1", reason="Requires Chromium")
def test_browser_no_network():
    class FixtureBrowser(BrowserManager):
        async def read(self, url):
            markup = (
                '<a href="https://example.com/b">Details</a><a href="https://other.example/">Offsite</a>'
                if url.endswith("/a")
                else "<h1>Price is $14</h1>"
            )
            await self.page.set_content(markup)
            return await self.snapshot(url)

    async def decide(goal, page):
        if page["links"]:
            assert len(page["links"]) == 1
            return Plan(action="follow", index=0)
        return Plan(action="answer", quote="$14")

    result = asyncio.run(
        ScrapingAgent(
            "price",
            "https://example.com/a",
            planner=decide,
            browser_factory=FixtureBrowser,
        ).run()
    )
    assert result == "$14"


def test_busy_and_in_progress_jobs():
    main.jobs.update({"first": {"status": "PENDING"}, "second": {"status": "RUNNING"}})
    with TestClient(main.app) as client:
        client.headers["X-API-Key"] = "test"
        assert client.delete("/jobs").status_code == 409
        assert client.delete("/jobs/first").status_code == 409
        assert (
            client.post(
                "/scrape", json={"goal": "title", "url": "https://example.com/"}
            ).status_code
            == 429
        )


@pytest.mark.skipif(os.getenv("RUN_BROWSER_TEST") != "1", reason="Requires Chromium")
def test_static_navigation_without_network(monkeypatch):
    seen = []

    async def serve_fixture(self, route):
        # Use real Chromium navigation and intercept before issuing network I/O.
        seen.append(route.request.url)
        await route.fulfill(
            status=200,
            content_type="text/html",
            body="<p>Tea costs $4</p><script>document.body.innerText='changed'</script>",
        )

    monkeypatch.setattr(BrowserManager, "_route", serve_fixture)
    response = asyncio.run(
        ScrapingAgent(
            "quote the price",
            "https://example.com",
            planner=AsyncMock(return_value=Plan(action="answer", quote="$4")),
        ).run()
    )
    assert response == "$4" and len(seen) == 1
