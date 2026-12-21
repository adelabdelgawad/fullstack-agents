"""Read an authorized page in a fresh session. Emit one bounded JSON result."""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen


def fetch(engine, url, timeout, marker):
    if engine == "http":
        with urlopen(url, timeout=timeout) as response:
            if response.headers.get_content_type() != "text/plain":
                raise ValueError("render required")
            data = response.read(1_000_001)
            if len(data) > 1_000_000:
                raise ValueError("oversize response")
            return data.decode(response.headers.get_content_charset() or "utf-8")
    if engine == "moli":
        binary = shutil.which("moli") or str(Path.home() / ".local/bin/moli")
        return subprocess.run(
            [binary, "fetch", "--fail", "--dump", "markdown", url],
            capture_output=True, timeout=timeout, check=True, encoding="utf-8",
        ).stdout
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        python = Path.home() / ".local/share/fsa-browser/bin/python"
        if not python.exists() or Path(sys.prefix) == python.parent.parent:
            raise
        result = subprocess.run(
            [str(python), __file__, url, "--engine", "chromium", "--timeout", str(timeout),
             "--limit", "1000000", "--expect=" + marker], capture_output=True, timeout=3 * timeout + 5,
            check=True, encoding="utf-8",
        )
        return json.loads(result.stdout)['text']
    with sync_playwright() as pw:
        browser = pw.chromium.launch(timeout=timeout * 1000)
        try:
            page = browser.new_page()
            response = page.goto(url, timeout=timeout * 1000)
            if not response or not response.ok:
                raise ValueError("navigation failed")
            if marker:
                page.wait_for_function("text => document.body?.innerText.includes(text)",
                                       arg=marker, timeout=timeout * 1000)
            return page.locator("body").inner_text(timeout=timeout * 1000)
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--engine", choices=["auto", "http", "moli", "chromium"], default="auto")
    parser.add_argument("--expect", default="")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--limit", type=int, default=6000)
    args = parser.parse_args()
    url = urlsplit(args.url)
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
        parser.error("use an HTTP(S) URL without embedded credentials")
    if not 1 <= args.limit <= 1000000 or not 1 <= args.timeout <= 120:
        parser.error("limit must be 1..1000000 and timeout 1..120 seconds")
    if len(args.expect) > args.limit:
        parser.error("marker must fit within limit")
    engines = ["http", "moli", "chromium"] if args.engine == "auto" else [args.engine]
    attempts = []
    for engine in engines:
        start = time.monotonic()
        attempt = {"engine": engine}
        attempts.append(attempt)
        try:
            content = fetch(engine, args.url, args.timeout, args.expect).strip()
            if not content or args.expect not in content:
                attempt["error"] = "empty or missing marker"
                continue
        except Exception as error:
            attempt["error"] = type(error).__name__
            continue
        finally:
            attempt["ms"] = round((time.monotonic() - start) * 1000)
        offset = min(max(0, len(content) - args.limit), max(0, content.find(args.expect) - (args.limit - len(args.expect)) // 4))
        print(json.dumps(dict(engine=engine, attempts=attempts, chars=len(content),
                              truncated=len(content) > args.limit, text=content[offset:offset + args.limit])))
        return 0
    print(json.dumps(dict(engine=None, attempts=attempts)))
    return 1


if __name__ == "__main__":
    sys.exit(main())
