"""Resolve references from a single assistant reply inside dashboard workspaces."""
import hashlib
import os
from pathlib import Path
import re
import stat
from urllib.parse import unquote

# Prefer link destinations (including escaped spaces) and inline code over bare paths.
REFERENCE = re.compile(
    r'\[[^\]\n]*\]\(([^)\n]+)\)|`([^`\n]+)`|'
    r'(?<![\w/.:~-])((?:~|\.{1,2})?/?[\w.@+-]+(?:/[\w.@+-]+)*(?![\w/]))'
)
PRIVATE = {".git", ".ssh", ".aws", ".gnupg", ".netrc", ".npmrc", ".pypirc",
           ".kube", ".docker", ".git-credentials", ".htpasswd", "id_ecdsa", "credentials.json", "id_rsa", "id_ed25519", "dashboard.token"}


def reply_id(message):
    return hashlib.sha256(message["text"].encode()).hexdigest()


def references(text):
    for match in REFERENCE.finditer(text):
        link, code, bare = match.groups()
        raw = unquote(link.strip("<>")) if link else code or bare
        if "://" in raw or "\0" in raw or len(raw) > 4096:
            continue
        name = re.sub(r'(?::\d+(?::\d+)?|#.*)$', '', raw.rstrip('.'))
        if name and (link or code or "/" in name or "." in name or name in ("Makefile", "Dockerfile")):
            yield name


def files(text, roots, cwd):
    trusted = list(dict.fromkeys(Path(p).resolve() for p in roots if p))
    bases = trusted.copy()
    if cwd and any(Path(cwd).resolve().is_relative_to(root) for root in bases):
        bases.insert(0, Path(cwd).resolve())
    result = {}
    for name in list(dict.fromkeys(references(text)))[:512]:
        raw = Path(name)
        if name.startswith("~/"):
            raw = Path.home() / name[2:]
        for base in bases:
            path = Path(os.path.abspath(base / raw))
            root = next((r for r in trusted if path.is_relative_to(r)), None)
            if not root or path == root:
                continue
            parts = path.relative_to(root).parts
            if any(p.lower() in PRIVATE or p.lower().startswith((".env", "secrets.")) or
                   p.lower().endswith((".key", ".pem", ".token", ".p12")) for p in parts):
                continue
            try:
                if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
                    continue
            except (OSError, RuntimeError):
                continue
            result[str(path)] = (root, parts)
            break
    return result


def read_file(root, parts, limit):
    if os.name == "nt":
        path = root.joinpath(*parts)
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError
        with path.open("rb") as stream:
            return read_text(stream, limit)
    # Walk from the trusted directory without following a swapped symlink or blocking on a FIFO.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts:
            child = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            os.close(fd)
            fd = child
        if not stat.S_ISREG(os.fstat(fd).st_mode) or os.fstat(fd).st_nlink != 1:
            raise ValueError
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            return read_text(stream, limit)
    finally:
        os.close(fd)

def read_text(stream, limit):
    data = stream.read(limit + 1)
    if len(data) > limit or b'\0' in data:
        raise ValueError
    return data.decode("utf-8")
