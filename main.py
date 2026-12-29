"""Local, single-worker job API."""

import asyncio
import os
from secrets import compare_digest
from uuid import uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from agent import ScrapingAgent
from browser_tools import allowed


def authorize(x_api_key: str | None = Header(None)):
    token = os.getenv("SCRAPER_TOKEN")
    if not token or not compare_digest(token.encode(), (x_api_key or "").encode()):
        raise HTTPException(401, "Set the server token and send X-API-Key")


app = FastAPI(title="Page extraction", dependencies=[Depends(authorize)])
jobs = {}
ACTIVE = {"PENDING", "RUNNING"}


class ScrapeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    url: str = Field(min_length=1, max_length=2048)
    goal: str = Field(min_length=1, max_length=1000)


async def run_agent_job(job):
    async def track(step):
        job["steps"].append(step)

    job["status"] = "RUNNING"
    try:
        agent = ScrapingAgent(goal=job["goal"], url=job["url"], on_step=track)
        job["result"] = await asyncio.wait_for(agent.run(), timeout=90)
        job["status"] = "COMPLETED"
    except asyncio.CancelledError:
        job.update(status="FAILED", error="Cancelled")
        raise
    except Exception as e:
        job.update(status="FAILED", error=type(e).__name__)


@app.post("/scrape", status_code=202)
async def create_scrape_job(request: ScrapeRequest, background_tasks: BackgroundTasks):
    if not allowed(request.url):
        raise HTTPException(422, "Choose an allowed HTTPS host")
    if not os.getenv("GEMINI_API_KEY") or not os.getenv("GEMINI_MODEL"):
        raise HTTPException(503, "Provider configuration missing")
    if sum(j["status"] in ACTIVE for j in jobs.values()) >= 2:
        raise HTTPException(429, "Busy")
    if len(jobs) >= 100:
        oldest = next(k for k, v in jobs.items() if v["status"] not in ACTIVE)
        del jobs[oldest]
    key = str(uuid4())
    jobs[key] = {
        "id": key,
        "status": "PENDING",
        "url": request.url,
        "goal": request.goal,
        "steps": [],
        "result": None,
        "error": None,
    }
    background_tasks.add_task(run_agent_job, jobs[key])
    return {"job_id": key, "status": "PENDING"}


@app.get("/status/{job_id}")
async def get_job_status(job_id: str):
    if job_id not in jobs:
        raise HTTPException(404, "Job not found")
    return jobs[job_id]


@app.get("/jobs")
async def list_jobs():
    return list(jobs.values())


@app.delete("/jobs")
async def clear_jobs():
    if any(j["status"] in ACTIVE for j in jobs.values()):
        raise HTTPException(409, "Active jobs")
    jobs.clear()
    return {"message": "Jobs cleared"}


@app.delete("/jobs/{job_id}")
async def delete_job(job_id: str):
    if (await get_job_status(job_id))["status"] in ACTIVE:
        raise HTTPException(409, "Active job")
    del jobs[job_id]
    return {"message": "Job deleted"}
