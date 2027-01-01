"""Disk thresholds and the note an expensive command gets when its filesystem is near them.

The limits are the ones the host's own disk guards use, with the same environment names."""
import json
import os
import time
from pathlib import Path

GIB = 1024 ** 3
DOCKER_ROOT = "/var/lib/docker"


def _limit(name, default):
    try:
        return float(os.environ.get(f"KC_AGENT_DISK_{name}", default))
    except ValueError:
        return float(default)


def docker_roots():
    """Where Docker stores images, layers and volumes. Asked once a day: with the containerd store there are two places."""
    import resource_docker
    import resource_store
    cache = resource_store.state_dir() / "docker-roots.json"
    try:
        known = json.loads(cache.read_text())
        if time.time() - known["at"] < 86400:
            return known["roots"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        code, out, _ = resource_docker.run("docker", "info", "--format", "{{.DockerRootDir}}", timeout=2)
    except resource_docker.Unavailable:
        code, out = 1, ""
    roots = [root for root in dict.fromkeys([out or DOCKER_ROOT, "/var/lib/containerd"]) if os.path.isdir(root)] or [DOCKER_ROOT]
    if not code:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            cache.write_text(json.dumps({"at": time.time(), "roots": roots}))
        except OSError:
            pass
    return roots


def data_of(container):
    """Host directories a container's mounts store in; [] when it has none or Docker does not say."""
    import resource_docker
    try:
        item = resource_docker.Docker(timeout=2).one("container", container)
    except resource_docker.Unavailable:
        return []
    return [mount["Source"] for mount in (item or {}).get("Mounts") or [] if mount.get("Source") and mount.get("RW")]


def level(used_percent, free_gib):
    if used_percent >= _limit("STOP_PERCENT", 75) or free_gib < _limit("STOP_FREE_GIB", 50):
        return "STOP"
    if used_percent >= _limit("WARN_PERCENT", 65) or free_gib < _limit("WARN_FREE_GIB", 100):
        return "WARN"
    return "OK"


def _existing(path):
    path = Path(path)
    return next((p for p in (path, *path.parents) if p.exists()), Path("/"))


def volume(path):
    """Use of the filesystem holding `path` (or its nearest existing parent)."""
    place = _existing(path)
    stat = os.statvfs(place)
    used, free = (stat.f_blocks - stat.f_bfree) * stat.f_frsize, stat.f_bavail * stat.f_frsize
    percent = -(-100 * used // (used + free)) if used + free else 0
    mount = place.resolve()
    while not os.path.ismount(mount):
        mount = mount.parent
    return {"mount": str(mount), "used_percent": percent, "free_gib": round(free / GIB, 1),
            "total_gib": round((used + free) / GIB, 1), "level": level(percent, free / GIB)}


def volumes(paths):
    found = {}
    for path in paths:
        row = volume(path)
        found[row["mount"]] = row
    return list(found.values())


def describe(row):
    return f"{row['mount']} is {row['used_percent']}% used with {row['free_gib']:g} GiB free ({row['level']})"


def note(rows):
    """Advice for the tightest filesystem, or '' when all are below the limits."""
    tight = [row for row in rows if row["level"] != "OK"]
    if not tight:
        return ""
    worst = max(tight, key=lambda row: (row["level"] == "STOP", -row["free_gib"]))
    advice = ("At STOP the project's own disk guard refuses large builds: never bypass it. Reuse an existing resource or choose "
              "a smaller one; if neither works, tell the user what fills the disk (fsa-resource review, fsa-hygiene) and "
              "recommend a cleanup before creating more." if worst["level"] == "STOP" else
              "Reuse an existing worktree, build directory, stack or image when isolation allows it.")
    return f"[fullstack-agents] Disk: {'; '.join(map(describe, tight))}. {advice}"
