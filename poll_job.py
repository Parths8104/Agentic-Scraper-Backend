"""Submit and poll a job, or poll an existing ID."""

import argparse
import os
import time

import requests
from dotenv import load_dotenv


def run(url=None, goal=None, job_id=None):
    load_dotenv()
    root = "http://127.0.0.1:8000"
    with requests.Session() as session:
        session.headers["X-API-Key"] = os.environ["SCRAPER_TOKEN"]
        if job_id is None:
            r = session.post(root + "/scrape", json={"url": url, "goal": goal}, timeout=8)
            r.raise_for_status()
            job_id = r.json()["job_id"]
        for _ in range(55):
            r = session.get(root + "/status/" + job_id, timeout=8)
            r.raise_for_status()
            job = r.json()
            if job["status"] == "COMPLETED":
                print(job["result"])
                return
            if job["status"] == "FAILED":
                raise SystemExit(job["error"])
            time.sleep(2)
    raise SystemExit("Timed out")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("id", nargs="?")
    parser.add_argument("--url")
    parser.add_argument("--goal")
    args = parser.parse_args()
    if not args.id and not (args.url and args.goal):
        parser.error("Provide an ID or --url and --goal")
    run(args.url, args.goal, args.id)
