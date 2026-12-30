"""Read public Ashby postings. No applicant information enters this module."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from gzip import GzipFile
from http.client import HTTPException
from io import BytesIO
import json
import re
from threading import Lock
from time import monotonic
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zlib import error as CompressionError

from engine import detect_skills


# The board slug also identifies the employer in both outbound links.
BOARDS = {
    "sarvam": "Sarvam",
    "composio": "Composio",
    "supabase": "Supabase",
    "linear": "Linear",
    "posthog": "PostHog",
    "elevenlabs": "ElevenLabs",
    "n8n": "n8n",
    "perplexity": "Perplexity",
    "ramp": "Ramp",
    "notion": "Notion",
}
MAX_RESPONSE = 6 * 1024 * 1024
TITLE = re.compile(
    r"\b(?:engineer(?:ing)?|scientist|developer|analyst|analytics|programmer|"
    r"data science|machine learning|technical staff|devops|sre|architect|researcher)\b", re.I
)
JOB_URL = re.compile(
    r"https://jobs\.ashbyhq\.com/([A-Za-z0-9_-]+)/"
    r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}"
)


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _read_board(slug):
    request = Request(
        "https://api.ashbyhq.com/posting-api/job-board/" + slug,
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "CareerLaunchAI/1.0 (+https://github.com/madhav1431-create/career-launch-ai)",
        },
    )
    deadline = monotonic() + 10
    with build_opener(_NoRedirects).open(request, timeout=5) as response:
        raw = bytearray()
        while len(raw) <= MAX_RESPONSE:
            if monotonic() > deadline:
                raise TimeoutError("Board took too long to download")
            chunk = response.read1(64 * 1024)
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("Oversized jobs feed")
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            with GzipFile(fileobj=BytesIO(raw)) as stream:
                raw = stream.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Oversized jobs feed")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise ValueError("Unexpected jobs feed")
    return data["jobs"]


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _location(post):
    address = post.get("address")
    if isinstance(address, dict) and isinstance(address.get("postalAddress"), dict):
        address = address["postalAddress"]
    country = _text(address.get("addressCountry")) if isinstance(address, dict) else ""
    place = _text(post.get("location"))
    if country and country.casefold() not in place.casefold():
        place = ", ".join(filter(None, [place, country]))
    return place[:140]


def _opening(slug, post):
    if not isinstance(post, dict) or post.get("isListed") is not True:
        return None
    title = _text(post.get("title"))[:180]
    url = _text(post.get("jobUrl"))
    link = JOB_URL.fullmatch(url)
    if (not link or link[1].lower() != slug or post.get("applyUrl") != url + "/application"
            or not TITLE.search(title)):
        return None
    locations = [_location(post)]
    secondary = post.get("secondaryLocations")
    if isinstance(secondary, list):
        locations.extend(_location(item) for item in secondary[:6] if isinstance(item, dict))
    published = _text(post.get("publishedAt"))
    try:
        date = datetime.fromisoformat(published)
        if not date.tzinfo:
            return None
        published = date.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        return None
    mentions = detect_skills(_text(post.get("descriptionPlain"))[:24_000])
    if len(mentions) < 2:
        return None
    workplace = _text(post.get("workplaceType"))
    contract = _text(post.get("employmentType"))
    return {
        "title": title,
        "company": BOARDS[slug],
        "location": " · ".join(dict.fromkeys(filter(None, locations))),
        "workplace": {"OnSite": "On-site", "Hybrid": "Hybrid", "Remote": "Remote"}.get(workplace, ""),
        "employment_type": {"FullTime": "Full-time", "PartTime": "Part-time"}.get(contract, contract[:40]),
        "published_at": published,
        "job_url": url,
        "apply_url": post["applyUrl"],
        "skills": mentions,
    }


def _board_jobs(slug):
    try:
        posts = _read_board(slug)
    except (HTTPException, OSError, ValueError, RecursionError, EOFError, CompressionError):
        return None
    jobs = {}
    for post in posts[:500]:
        job = _opening(slug, post)
        if job:
            jobs[job["job_url"]] = job
    return sorted(jobs.values(), key=lambda job: job["published_at"], reverse=True)[:50]


def fetch_openings():
    jobs, sources, unavailable = [], [], []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for slug, group in zip(BOARDS, pool.map(_board_jobs, BOARDS)):
            if group is None:
                unavailable.append(slug)
            else:
                sources.append(slug)
                jobs.extend(group)
    return {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "sources": sources,
        "unavailable": unavailable,
        "jobs": jobs,
    }


class OpeningsCache:
    """Share one public feed per Flask process, even on simultaneous requests."""

    def __init__(self):
        self._lock = Lock()
        self._data = None
        self._expires = 0

    def get(self):
        with self._lock:
            if self._data is None or monotonic() >= self._expires:
                self._data = fetch_openings()
                self._expires = monotonic() + (900 if self._data["jobs"] else 60)
            return self._data
