"""Build the static assessment landing page from sanitized release evidence."""

import argparse
import json
import re
from html import escape
from pathlib import Path
from shutil import copyfile
from string import Template
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
REPO_PATTERN = re.compile(r"https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+")


def demo_link(url: str) -> str:
    if not url:
        return '<a class="button primary" href="#preview">See dashboard preview</a>'
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+run\.app", parsed.netloc)
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use the root HTTPS URL of the Cloud Run demo service.")
    return f'<a class="button primary" href="{escape(url, quote=True)}">Open dashboard demo</a>'


def build_site(output: Path, repository: str, demo_url: str = "") -> None:
    if not REPO_PATTERN.fullmatch(repository):
        raise ValueError("Use a GitHub repository HTTPS URL without a trailing slash.")
    evidence_path = ROOT / "output" / "validation" / "final_release_benchmark.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    if evidence["mode"] != "httpx_mock_transport" or evidence["failed_checks"] or evidence["real_phone_calls"]:
        raise ValueError("The landing page requires passing synthetic benchmark evidence.")

    template = Template((ROOT / "site" / "index.html").read_text(encoding="utf-8"))
    html = template.substitute(
        repository=escape(repository, quote=True), demo_action=demo_link(demo_url),
        dispatched=int(evidence["unique_contacts_dispatched"]),
        eligible=int(evidence["eligible_synthetic_contacts"]),
        concurrent=int(evidence["peak_concurrent_http_requests"]),
        duplicates=int(evidence["duplicate_requests"]),
    )
    outputs = {"index.html", "styles.css", "dashboard.png", "benchmark.json"}
    if output.exists() and any(child.name not in outputs or child.is_symlink() for child in output.iterdir()):
        raise ValueError("Use a dedicated Pages output directory.")
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(html, encoding="utf-8")
    copyfile(ROOT / "site" / "styles.css", output / "styles.css")
    copyfile(ROOT / "docs" / "images" / "dashboard-simulation.png", output / "dashboard.png")
    copyfile(evidence_path, output / "benchmark.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repository-url", required=True)
    parser.add_argument("--demo-url", default="")
    args = parser.parse_args()
    try:
        build_site(args.output, args.repository_url, args.demo_url)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
