"""Package only the public analysis code and pinned browser dependencies for Pages."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import shutil
import tarfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
PYODIDE = (
    "https://registry.npmjs.org/pyodide/-/pyodide-314.0.8.tgz",
    "9a52704e0ae5b07aaacb8e4fed9f1658e8024694a078695ea45ac79dee4cefcb",
)
PYPDF = (
    "https://files.pythonhosted.org/packages/22/9e/d1dfa9f3fe72390050fff365c34137aab93f9d46771046fdd33ba0281ada/pypdf-7.4.2-py3-none-any.whl",
    "50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7",
)
RUNTIME_FILES = (
    "pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip",
)
APP_FILES = (
    "engine.py", "core/__init__.py", "core/report.py", "core/orchestrator.py",
    "core/state.py", "core/job_recommendations.py", "agents/__init__.py",
    "agents/base_agent.py", "agents/career_strategist.py", "agents/hiring_simulation.py",
    "agents/interview_coach.py", "agents/learning_planner.py", "agents/match_agent.py",
    "agents/practice_projects.py", "agents/resume_agent.py", "agents/skill_gap_agent.py",
)


def _download(url, digest):
    with urlopen(url, timeout=90) as stream:
        data = stream.read(12 * 1024 * 1024)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected browser dependency: {url}")
    return BytesIO(data)


def build_browser_bundle(output_dir):
    runtime = output_dir / "runtime"
    runtime.mkdir(exist_ok=True)
    with tarfile.open(fileobj=_download(*PYODIDE), mode="r:gz") as archive:
        for name in RUNTIME_FILES:
            (runtime / name).write_bytes(archive.extractfile("package/" + name).read())
    with ZipFile(output_dir / "analysis.zip", "w", ZIP_DEFLATED) as bundle:
        for name in APP_FILES:
            bundle.write(ROOT / name, name)
        bundle.write(ROOT / "scripts/browser_analysis.py", "browser_analysis.py")
        with ZipFile(_download(*PYPDF)) as pdf:
            for name in pdf.namelist():
                if name.startswith("pypdf/") or name.endswith("/licenses/LICENSE"):
                    bundle.writestr(name, pdf.read(name))
    shutil.copyfile(ROOT / "scripts/analysis-worker.js", output_dir / "analysis-worker.js")
