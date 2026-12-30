"""Run the same review and scoring pipeline inside a browser worker."""

from io import BytesIO
import json

from pypdf import PdfReader, apply_configuration

from core.orchestrator import Orchestrator
from core.report import InvalidUpload, MAX_JOB_TEXT, parse_review, preview_report, report, validate_pdf
from engine import MAX_PDF_PAGES, role_skill_requirements


def read_pdf(data, label):
    validate_pdf(data, label)
    try:
        with BytesIO(data) as stream, apply_configuration(
            zlib_maximum_output_length=16_000_000,
            stream_decoding_work_maximum_length=32_000_000,
        ):
            reader = PdfReader(stream)
            if len(reader.pages) > MAX_PDF_PAGES:
                raise InvalidUpload(f"{label} must have {MAX_PDF_PAGES} pages or fewer.")
            pages = []
            for page in reader.pages:
                pages.append(page.extract_text())
                if sum(map(len, pages)) > 200_000:
                    raise InvalidUpload(f"Too much text in {label.lower()}. Try a shorter PDF.")
            text = "\n\n".join(pages)
    except InvalidUpload:
        raise
    except Exception as exc:
        raise InvalidUpload(f"Could not read {label.lower()}. Use an unlocked, text-based PDF.") from exc
    if not text.strip():
        raise InvalidUpload(f"No text found in {label.lower()}. Use a PDF with selectable text.")
    return text


def preview(resume, job, description, role):
    if role not in role_skill_requirements:
        raise InvalidUpload("Select a supported target role.")
    if job is not None:
        if resume == job:
            raise InvalidUpload("Upload a different PDF for the job description.")
        description = read_pdf(job, "Job description")
    if len(description) > MAX_JOB_TEXT:
        raise InvalidUpload("Job description must be 16,000 characters or fewer.")
    return Orchestrator().preview_text(read_pdf(resume, "Resume"), description.strip(), role)


class BrowserAnalysis:
    """One instance per review. Only the response fields leave the worker."""

    def __init__(self):
        self.state = None

    def handle(self, resume, job, description, role, review):
        try:
            if review is None:
                self.state = preview(bytes(resume), bytes(job) if job is not None else None, description, role)
                result = preview_report(self.state)
            else:
                result = report(Orchestrator().analyze(
                    self.state, include_ai=False, review=parse_review(review)
                ))
                self.state = None
        except InvalidUpload as error:
            result = {"error": str(error)}
        return json.dumps(result)
