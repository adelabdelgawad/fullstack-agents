"""Disk thresholds and the note an expensive command gets when its filesystem is near them.

The limits are the ones the host's own disk guards use, with the same environment names. Their free space in GiB is meant for a large filesystem; a small one
and one in memory get the same share of their own size instead. KC_AGENT_DISK_OVERRIDES sets the limits of one filesystem."""
import json
import math
import os
import re
import time
from pathlib import Path

GIB = 1024 ** 3
DOCKER_ROOT = "/var/lib/docker"
DEFAULTS = {"STOP_PERCENT": 75, "STOP_FREE_GIB": 50, "WARN_PERCENT": 65, "WARN_FREE_GIB": 100}
LARGE_GIB = 100  # from this capacity on the free space in GiB counts as it is
MEMORY = {"tmpfs", "ramfs"}


def _limit(name):
    try:
        value = float(os.environ.get(f"KC_AGENT_DISK_{name}", DEFAULTS[name]))
    except ValueError:
        value = math.nan
    return value if math.isfinite(value) else float(DEFAULTS[name])


def overrides():
    """({mount: {limit: number}}, what is wrong with the setting): `KC_AGENT_DISK_OVERRIDES={"/tmp": {"STOP_PERCENT": 90, "STOP_FREE_GIB": 1}}`.
    A wrong entry is left out, so the ordinary limits of its filesystem stay."""
    try:
        given = json.loads(os.environ.get("KC_AGENT_DISK_OVERRIDES") or "{}")
    except ValueError:
        given = None
    if not isinstance(given, dict):
        return {}, "KC_AGENT_DISK_OVERRIDES is not a JSON object and is ignored"
    good = {mount: own for mount, own in given.items() if isinstance(own, dict) and own.keys() <= DEFAULTS.keys()
            and all(type(value) in (int, float) and 0 <= value < math.inf for value in own.values())}
    wrong = sorted(given.keys() - good.keys())
    return good, f"KC_AGENT_DISK_OVERRIDES has no valid limits for {', '.join(wrong)}: ignored there" if wrong else ""


def limits(mount, total_gib, small):
    """{level: (used percent, free GiB)} of one filesystem."""
    own, found = overrides()[0].get(mount, {}), {}
    for name in ("STOP", "WARN"):
        percent, free = own.get(f"{name}_PERCENT", _limit(f"{name}_PERCENT")), _limit(f"{name}_FREE_GIB")
        if small:
            free = min(free, max(0, 100 - percent) / 100 * total_gib)
        found[name] = percent, own.get(f"{name}_FREE_GIB", free)
    return found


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


def _mounts(container, docker):
    """{folder: host folder} of what a container may write to outside of itself; None when there is no such container."""
    item = docker.one("container", container)
    if item is None and re.fullmatch(r"[0-9a-f]+", container):
        item = next((each for each in docker.containers if each["Id"].startswith(container)), None)
    return None if item is None else {mount.get("Destination", ""): mount["Source"] for mount in item.get("Mounts") or []
                                      if mount.get("Source") and mount.get("RW")}


def data_of(place):
    """Host directories behind `container` (all its mounts) or `container:/path` (the mounts that may hold it, and Docker's own where it may lie outside of them);
    [] when Docker does not say."""
    import resource_containers
    import resource_docker
    container, _, path = place.partition(":")
    try:
        mounts = _mounts(container, resource_docker.Docker(timeout=2)) or {}
    except resource_docker.Unavailable:
        return []
    if not path:
        return list(mounts.values())
    held, outside = resource_containers.holders(path, mounts)
    return [*held, *(docker_roots() if outside else [])]


def borrowed(place, docker):
    """Host directories that may hold a file of a container with `--volumes-from`; `place`: [path, its own mounts, the other containers] as JSON.
    Raises Unavailable when the mounts of another container are not known."""
    import resource_containers
    import resource_docker
    (path, own, names), taken = json.loads(place), {}
    for name in names:
        mounts = _mounts(name, docker)
        if mounts is None:
            raise resource_docker.Unavailable(f"there is no container `{name}` yet, or only the shell knows its name")
        taken.update(mounts)
    held, outside = resource_containers.holders(path, resource_containers.joined(own, taken))
    return [root for source in [*held, *(["docker"] if outside else [])] for root in (docker_roots() if source == "docker" else [source])]


def level(used_percent, free_gib, found):
    return next((name for name, (percent, free) in found.items() if used_percent >= percent or free_gib < free), "OK")


def mounts(folder):
    """Where other filesystems are mounted below a folder."""
    try:
        lines = Path("/proc/self/mounts").read_text(errors="replace").splitlines()
    except OSError:
        return []
    places = {re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), line.split()[1]) for line in lines if len(line.split()) > 2}
    found = []
    for place in sorted(place for place in places if place.startswith(folder.rstrip("/") + "/")):
        try:
            found += [place] if os.stat(place).st_dev != os.stat(_existing(folder)).st_dev else []
        except OSError:
            continue  # nobody here can look into it, so the command cannot write there either
    return found


def _kind(mount):
    """The type of the filesystem at a mount point, '' where the host does not say; the last one mounted there counts."""
    try:
        lines = Path("/proc/self/mounts").read_text(errors="replace").splitlines()
    except OSError:
        return ""
    at = mount.replace("\\", "\\134").replace(" ", "\\040").replace("\t", "\\011").replace("\n", "\\012")
    return next((words[2] for words in map(str.split, reversed(lines)) if len(words) > 2 and words[1] == at), "")


def _memory():
    """(GiB of memory, GiB a program may still take), None where the host does not say."""
    try:
        rows = dict(line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())
        return tuple(int(rows[name].split()[0]) * 1024 / GIB for name in ("MemTotal", "MemAvailable"))
    except (OSError, ValueError, KeyError):
        return None


def _existing(path):
    path = Path(path)
    return next((p for p in (path, *path.parents) if os.path.exists(p)), Path("/"))


def device(path):
    """Which filesystem holds `path` (or its nearest existing parent)."""
    return os.stat(_existing(path)).st_dev


def volume(path):
    """Use of the filesystem holding `path` (or its nearest existing parent). `room_gib`: what may be written before it is at STOP; `expected_gib`: what an
    expensive step of unknown size is taken to need on a small one. A filesystem in memory has no more room than the memory itself."""
    place = _existing(path)
    stat = os.statvfs(place)
    used, free = (stat.f_blocks - stat.f_bfree) * stat.f_frsize, stat.f_bavail * stat.f_frsize
    mount = place.resolve()
    while not os.path.ismount(mount):
        mount = mount.parent
    percent = -(-100 * used // (used + free)) if used + free else 0
    used, free, total = used / GIB, free / GIB, (used + free) / GIB
    in_memory = _kind(str(mount)) in MEMORY
    if in_memory and (memory := _memory()):
        free, total = (min(free, memory[1]), total) if total else (memory[1], memory[0])
    # what is reserved for root counts for the capacity; one that says no size at all keeps the full limits
    small = 0 < total and (in_memory or stat.f_blocks * stat.f_frsize / GIB < LARGE_GIB)
    found = limits(str(mount), total, small)
    stop, least = found["STOP"]
    return {"mount": str(mount), "used_percent": percent, "free_gib": round(free, 1), "total_gib": round(total, 1), "level": level(percent, free, found),
            "room_gib": min(free - least, (math.ceil(stop) - 1) / 100 * total - used), "expected_gib": min(1, total / 10) if small else 0,
            "stop": f"STOP from {stop:g}% or under {least:.3g} GiB free"}


def full(row):
    """Whether an expensive step of unknown size must not write there."""
    return row["level"] == "STOP" or row.get("expected_gib", 0) > row.get("room_gib", math.inf)


def volumes(paths):
    found = {}
    for path in paths:
        row = volume(path)
        found[row["mount"]] = row
    return list(found.values())


def describe(row):
    return f"{row['mount']} is {row['used_percent']}% used with {row['free_gib']:g} GiB free ({row['level']}{'; ' + row['stop'] if row.get('stop') and row['level'] != 'OK' else ''})"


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
