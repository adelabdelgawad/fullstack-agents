"""Skills and docs take language and image versions from the project: no new pins, no removed APIs, no stale index."""
import re
import unittest

from dispatch_support import SCRIPTS

PLUGIN = SCRIPTS.parent
REPO = PLUGIN.parent.parent
IMAGE = re.compile(r"(?:\bimage:\s*|^\s*FROM\s+(?:--platform=\S+\s+)?|\bCOPY\s+--from=)"
                   r"[\"']?((?:\$\{[^}]*\}|[^\s\"'},])+)", re.M)
FRAMEWORK = (r"React|Next\.?js|Axum|SQLx|Tokio|Node(?:\.js)?|Python|Rust|FastAPI|Pydantic|SQLAlchemy|Celery|Django|Tailwind"
             r"|TypeScript|PostgreSQL|Postgres|Redis")
BANNED = {
    "a literal Rust edition": re.compile(r"--edition[ =]20\d\d|^\s*edition\s*=\s*[\"']20\d\d", re.M),
    "a numeric toolchain channel": re.compile(r"^\s*channel\s*=\s*[\"']\d", re.M),
    "an obsolete compose version key": re.compile(r"(?:^\s*|''')version:\s*['\"]?\d", re.M),
    "a pinned dependency": re.compile(r"^\s*[\w.\[\]-]+==\d"
                                      r"|^\s*(?!version\b)[\w-]+\s*=\s*(?:\{\s*version\s*=\s*)?\"[\^~=]?\d+\.\d[\d.]*\"", re.M),
    "a framework version that is not a minimum": re.compile(
        rf"(?<!since )(?<!Since )\b(?:{FRAMEWORK}) v?\d+(?:\.\d+)*(?![\d.]*(?:\+| or newer| and later| style))"),
    "datetime.utcnow": re.compile(r"\butcnow\b"),
    "a pydantic class Config": re.compile(r"^\s+class Config:", re.M),
}


def image_pins(text):
    """Images whose tag carries a literal version or floats on `latest`; ${VARIABLE} counts only by its default."""
    for ref in IMAGE.findall(text):
        tag = re.sub(r"\$\{\w+(?::?-([^}]*)|[^}]*)\}", r"\1", ref).rpartition("/")[2].partition(":")[2]
        if re.search(r"\d|^latest", tag):
            yield ref


def problems(text):
    return [f"image {ref}" for ref in image_pins(text)] + [name for name, rx in BANNED.items() if rx.search(text)]


def shipped_files():
    for root in (PLUGIN / "skills", PLUGIN / "agents", PLUGIN / "commands", PLUGIN / "hooks"):
        yield from (p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                    and not p.name.endswith(".test.sh"))
    yield from (REPO / "docs/skills.md", REPO / "docs/getting-started.md", REPO / "README.md")


class EcosystemVersionTests(unittest.TestCase):
    def test_no_hard_coded_versions(self):
        files = list(shipped_files())
        self.assertGreater(len(files), 100)
        for path in files:
            with self.subTest(file=str(path.relative_to(REPO))):
                self.assertEqual(problems(path.read_text(errors="replace")), [])

    def test_the_scan_catches_each_kind_of_pin(self):
        for text in ("    image: postgres:16-alpine\n", "FROM python:3.13-slim AS base\n", "FROM x.io/dotnet/sdk:8.0\n",
                     "  image: grafana/grafana:latest\n", "rustfmt --edition 2021 x.rs\n", 'edition = "2021"\n',
                     'channel = "1.83.0"\n', "version: '3.8'\n", "    template = '''version: '3.8'\n",
                     "datetime.utcnow()\n", "    class Config:\n", "FROM postgres:${V:-16}\n", "COPY --from=x.io/uv:0.5 /uv /bin/\n",
                     "- image: postgres:16\n", "{image: postgres:16}\n", 'axum = "0.8"\n', 'axum = { version = "0.8" }\n',
                     "fastapi==0.95.0\n", "with React 19.\n", "Axum 0.8 handlers\n", "  version: '3.8'\n"):
            with self.subTest(text=text):
                self.assertTrue(problems(text))

    def test_the_scan_accepts_project_versions(self):
        for text in ("  image: postgres:${POSTGRES_VERSION:?set in .env}-alpine\n", "FROM base AS production\n",
                     "FROM python:${PYTHON_VERSION}-slim AS base\n", "class Config(Base):\n", '    version="1.0.0",\n', "edition.workspace = true\n",
                     "image: localhost:5000/app:${TAG}\n", "COPY --from=builder /app /app\n", "since Axum 0.8 the path\n",
                     "Next.js 15+ requires\n", "Python 3.11 or newer\n"):
            with self.subTest(text=text):
                self.assertEqual(problems(text), [])

    def test_skill_guide_indexes_point_at_their_headings(self):
        for skill in sorted((PLUGIN / "skills").glob("*/SKILL.md")):
            guide = skill.parent / "references/skill-guide.md"
            entries = re.findall(r"^- Line (\d+): (.*)$", skill.read_text(), re.M)
            if not entries or not guide.exists():
                continue
            lines = guide.read_text().splitlines()
            for number, title in entries:
                with self.subTest(skill=skill.parent.name, title=title):
                    self.assertEqual(lines[int(number) - 1], f"## {title.strip()}")


if __name__ == "__main__":
    unittest.main()
