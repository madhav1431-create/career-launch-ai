from io import BytesIO
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge

from core.openings import OpeningsCache
from core.orchestrator import Orchestrator
from core.report import (
    InvalidUpload, MAX_JOB_TEXT, MAX_PDF_BYTES, parse_review, preview_report, report, validate_pdf,
)
from engine import UnreadablePDFError, extract_text_from_pdf, role_skill_requirements


load_dotenv()
ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * MAX_PDF_BYTES + 64 * 1024
app.config["MAX_FORM_PARTS"] = 10
allowed_origins = [
    origin.strip()
    for origin in os.getenv("CAREERLAUNCH_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
if allowed_origins:
    CORS(app, resources={r"/(?:analyze|preview|openings)$": {"origins": allowed_origins}})


openings_cache = OpeningsCache()


@app.get("/openings")
def openings():
    return jsonify(openings_cache.get())


def read_pdf_upload(upload, label):
    return validate_pdf(upload.stream.read(MAX_PDF_BYTES + 1), label)


@app.after_request
def set_response_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.endpoint in {"preview", "analyze", "demo"}:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify(error="Upload is too large. Use PDFs of 8 MB or smaller."), 413


@app.errorhandler(InvalidUpload)
def invalid_upload(error):
    return jsonify(error=str(error)), 400


@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


def preview_upload(orchestrator):
    resume = request.files.get("resume")
    if not resume or not resume.filename:
        raise InvalidUpload("Upload your resume as a PDF.")

    target_role = request.form.get("target_role", "Data Scientist").strip()
    if target_role not in role_skill_requirements:
        raise InvalidUpload("Select a supported target role.")

    job_text = request.form.get("jd_text", "").strip()
    job_file = request.files.get("jd_file")
    resume_data = read_pdf_upload(resume, "Resume")
    if job_file and job_file.filename:
        job_data = read_pdf_upload(job_file, "Job description")
        if resume_data == job_data:
            raise InvalidUpload("Upload a different PDF for the job description.")
        try:
            with BytesIO(job_data) as job_stream:
                job_text = extract_text_from_pdf(job_stream, preserve_case=True)
        except UnreadablePDFError as error:
            raise InvalidUpload(f"Could not read the job description. {error}") from error

    if len(job_text) > MAX_JOB_TEXT:
        raise InvalidUpload("Job description must be 16,000 characters or fewer.")
    try:
        with BytesIO(resume_data) as resume_stream:
            return orchestrator.preview(resume_stream, job_text, target_role)
    except UnreadablePDFError as error:
        raise InvalidUpload(f"Resume upload failed. {error}") from error


@app.post("/preview")
def preview():
    state = preview_upload(Orchestrator())
    return jsonify(preview_report(state))


@app.post("/analyze")
def analyze():
    review = parse_review(request.form.get("review"))
    orchestrator = Orchestrator()
    state = preview_upload(orchestrator)
    return jsonify(report(orchestrator.analyze(state, review=review)))


@app.post("/demo")
def demo():
    job_text = (EXAMPLES / "demo_job_description.txt").read_text(encoding="utf-8")
    state = Orchestrator().run(
        EXAMPLES / "demo_resume.pdf", job_text, "Data Analyst", include_ai=False
    )
    return jsonify(report(state, demo=True))


@app.get("/health")
def health():
    return jsonify(status="CareerLaunch AI is running")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
