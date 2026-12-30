"""Exercise the published bundle with fictional PDFs and offline test openings."""

import argparse
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from tests.test_skills import _positioned_pdf


def posting(number, skills):
    url = f"https://jobs.ashbyhq.com/example/12345678-1234-1234-1234-{number:012d}"
    return {
        "company": "Example",
        "title": f"Developer {number}",
        "skills": skills,
        "location": "Bengaluru, India",
        "workplace": "Hybrid",
        "job_url": url,
        "apply_url": url + "/application",
    }


def check(page, origin):
    errors, requests = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: requests.append((request.method, request.url)))
    job = posting(1, ["python", "git", "sql"])
    feed = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "jobs": [
            posting(2, ["sql", "aws"]), job, posting(3, ["docker", "linux"]),
            {**job, "apply_url": "https://example.invalid/application"},
        ],
        "sources": ["example"],
        "unavailable": [],
    }
    page.route("**/openings.json", lambda route: route.fulfill(json=feed))
    find = page.locator
    for viewport in ({"width": 1280, "height": 960}, {"width": 375, "height": 740}, {"width": 320, "height": 568}):
        page.set_viewport_size(viewport)
        page.goto(origin)
        expect(find("#resumeInput")).to_be_visible()
        expect(find("#jdFile")).to_be_visible()
        expect(find("#resumeInput")).to_be_in_viewport(ratio=1)
        expect(find("#jdFile")).to_be_in_viewport(ratio=1)
        expect(find('#descriptionMode [name="descriptionMode"][value="pdf"]')).to_be_checked()
        expect(find("#coverageNumber")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    find('#descriptionMode [value="role"]').check()
    expect(find("#jdFile")).to_be_disabled()
    expect(find("#jdText")).to_be_disabled()
    expect(find("#jdRole")).to_be_visible()
    find('#descriptionMode [value="pdf"]').check()
    page.set_viewport_size({"width": 1280, "height": 960})
    find("#tryDemo").click()
    expect(find("#coverageNumber")).to_have_text("67%")
    find(".openings-prompt button").click()
    expect(find(".opening-card")).to_have_count(2)
    expect(find(".opening-card").first).to_contain_text("Developer 1")
    expect(find(".opening-links .primary").first).to_have_attribute("href", job["apply_url"])
    find("#openingLocation").fill("London")
    expect(find(".opening-card")).to_have_count(0)
    find("#openingLocation").fill("India")
    expect(find(".opening-card")).to_have_count(2)

    def review():
        find("#analyze").click()
        expect(find("#skillReview")).to_be_visible(timeout=90000)

    def score(expected):
        find("#scoreReviewed").click()
        expect(find("#overview")).to_be_visible()
        expect(find("#coverageNumber")).to_have_text(expected)

    find("#newAnalysis").click()
    expect(find("#resumeInput")).to_be_visible()
    expect(find("#jdFile")).to_be_visible()
    expect(find("#coverageNumber")).to_be_hidden()
    find("#resumeInput").set_input_files("examples/demo_resume.pdf")
    find('#descriptionMode [name="descriptionMode"][value="pdf"]').check()
    find("#jdFile").set_input_files("examples/demo_resume.pdf")
    find("#analyze").click()
    expect(find("#requestError")).to_contain_text("different PDF", timeout=90000)
    find("#jdFile").set_input_files({
        "name": "fictional.pdf", "mimeType": "application/pdf",
        "buffer": _positioned_pdf([(30, 730, "Required: SQL and Docker."), (30, 710, "Preferred: Git.")]).read(),
    })
    expect(find("#resumeName")).to_have_text("demo_resume.pdf")
    expect(find("#jdName")).to_have_text("fictional.pdf")
    review()
    expect(find("#reviewJobSkills")).to_contain_text("Required: SQL and Docker.")
    page.get_by_role("checkbox", name="SQL", exact=True).uncheck()
    find("#resumeSkillToAdd").select_option("docker")
    find("#addResumeSkill").click()
    score("50%")
    find(".nav-button[data-section=jobs]").click()
    expect(find("#selectedJobSummary")).to_contain_text("1 of 2 required")
    find(".nav-button[data-section=openings]").click()
    expect(find(".opening-card")).to_have_count(2)
    expect(find("#openingCards")).to_contain_text("Developer 3")
    expect(find("#openingCards")).not_to_contain_text("Developer 2")
    expect(find(".opening-match").first).not_to_contain_text("SQL")

    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    find("#newAnalysis").click()
    expect(find("#resumeInput")).to_be_visible()
    assert find("#resumeInput").evaluate("input => input.files[0].name") == "demo_resume.pdf"
    assert find("#jdFile").evaluate("input => input.files[0].name") == "fictional.pdf"
    find('#descriptionMode [name="descriptionMode"][value="paste"]').check()
    find("#jdText").fill("Required: SQL. Docker is a plus.")
    review()
    find("#cancelReview").click()
    expect(find("#resumeInput")).to_be_visible()
    expect(find("#coverageNumber")).to_be_hidden()
    expect(find("#jdText")).to_have_value("Required: SQL. Docker is a plus.")
    assert find("#resumeInput").evaluate("input => input.files[0].name") == "demo_resume.pdf"
    review()
    score("100%")
    find("#resetDemo").click()
    expect(find("#resumeInput")).to_be_visible()
    expect(find("#jdFile")).to_be_visible()
    expect(find("#coverageNumber")).to_be_hidden()
    expect(find("#resumeInput")).to_have_value("")
    expect(find("#jdFile")).to_have_value("")
    expect(find("#jdText")).to_have_value("")
    expect(find('#descriptionMode [name="descriptionMode"][value="pdf"]')).to_be_checked()
    assert not errors, errors
    for method, url in requests:
        assert method == "GET" and url.startswith(origin) and not urlsplit(url).query, url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    handler = partial(SimpleHTTPRequestHandler, directory=args.directory)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as playwright:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        try:
            check(browser.new_page(), f"http://127.0.0.1:{server.server_port}/")
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
