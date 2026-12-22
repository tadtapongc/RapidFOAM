"""SLURM resource picture for the Cluster & jobs tab.

One SSH round trip (``overview_command``) returns the user's running jobs with their allocated resources, the
pending jobs' requests, the QoS limits, the partition's nodes and every node's allocation. The parsers here turn
that into: per-job cores, memory, node or a plain-words pending reason; the user's share of the QoS limit; and
free cores *and* free memory per usable node, with whether the active case's request would fit now.

Free memory means memory SLURM has not allocated to jobs (``RealMemory - AllocMem``), not the OS's free memory:
a node can have idle cores and still be unable to take a job whose memory request does not fit.

Pure functions only (no SSH): the router runs the command and passes the text in.
"""

from __future__ import annotations

import copy
import re
import shlex
from pathlib import Path
from typing import Any, Optional

from rapidfoam.config import effective_config, user_set
from rapidfoam.core.hostlist import expand_hostlist
from rapidfoam.meshing.presets import apply_fidelity_preset

_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_KV_RE = re.compile(r"(\w+)=(\S*)")
_MEM_RE = re.compile(r"^\s*([\d.]+)\s*([KMGT]?)B?\s*$", re.I)
_UNIT_MB = {"K": 1 / 1024, "M": 1, "G": 1024, "T": 1024 * 1024, "": 1}  # SLURM's default unit is MB

SECTIONS = ("RUNNING", "PENDING", "QOS", "PART", "NODES")

# Pending reasons in words. Codes not listed are shown as SLURM gives them.
_REASONS = {
    "Resources": "Waiting for free cores or memory on an allowed node",
    "Priority": "Other jobs are ahead of it in the queue",
    "QOSMaxCpuPerUserLimit": "Your running jobs already use the QoS core limit",
    "QOSMaxMemoryPerUser": "Your running jobs already use the QoS memory limit",
    "QOSMaxJobsPerUserLimit": "You already run the most jobs the QoS allows",
    "QOSMaxSubmitJobPerUserLimit": "You already have the most jobs the QoS allows",
    "QOSMaxWallDurationPerJobLimit": "The walltime is above the QoS maximum",
    "PartitionTimeLimit": "The walltime is above the partition maximum",
    "ReqNodeNotAvail": "A node it needs is down, drained or reserved",
    "Dependency": "Waiting for another job to finish",
    "DependencyNeverSatisfied": "The job it depends on failed: it will never start",
    "BeginTime": "Not allowed to start yet (begin time)",
    "JobHeldUser": "Held by you (scontrol release to start it)",
    "JobHeldAdmin": "Held by an administrator",
    "AssocGrpCpuLimit": "Your account's group core limit is reached",
    "AssocGrpMemLimit": "Your account's group memory limit is reached",
    "AssocMaxJobsLimit": "Your account's job limit is reached",
    "Reservation": "Waiting for its reservation",
    "launch failed requeued held": "Launch failed: requeued and held",
}


def parse_mem_mb(text: Any) -> Optional[float]:
    """``"4G"`` -> 4096.0, ``"300000M"``/``"300000"`` -> 300000.0 (MB); None when unreadable."""
    if text is None:
        return None
    match = _MEM_RE.match(str(text))
    if not match:
        return None
    return float(match.group(1)) * _UNIT_MB[match.group(2).upper()]


def parse_tres(text: str) -> dict[str, Any]:
    """``"cpu=16,mem=32G,node=1"`` -> ``{"cpus": 16, "mem_mb": 32768.0}``."""
    out: dict[str, Any] = {}
    for part in (text or "").split(","):
        key, _, value = part.partition("=")
        if key == "cpu" and value.isdigit():
            out["cpus"] = int(value)
        elif key == "mem":
            mem = parse_mem_mb(value)
            if mem is not None:
                out["mem_mb"] = mem
    return out


def explain_reason(code: str) -> str:
    """A pending reason in words ("" for running jobs' "None")."""
    code = (code or "").strip()
    if not code or code == "None":
        return ""
    return _REASONS.get(code, code)


def case_request(raw_cfg: Optional[dict[str, Any]]) -> dict[str, Any]:
    """What the active case's ``run.sh`` would ask SLURM for, resolved exactly as generation does
    (defaults, ``overrides`` and the fidelity preset's memory per core)."""
    raw = raw_cfg if isinstance(raw_cfg, dict) else {}
    cfg = copy.deepcopy(effective_config(raw))
    apply_fidelity_preset(cfg, lambda section, key: user_set(raw, section, key))
    slurm = cfg.get("slurm") or {}
    parallel = cfg.get("parallel") or {}
    try:
        cores = int(parallel.get("n_procs", 1)) * int(slurm.get("cpus_per_task", 1) or 1)
    except (TypeError, ValueError):
        cores = 1
    mem_per_cpu = str(slurm.get("mem_per_cpu") or "2G")
    per_cpu_mb = parse_mem_mb(mem_per_cpu)
    try:
        nodes = max(int(slurm.get("nodes") or 1), 1)
    except (TypeError, ValueError):
        nodes = 1
    cores_per_node = -(-cores // nodes)  # the fullest node when the cores do not divide evenly
    return {
        "partition": str(slurm.get("partition") or "cpu"),
        "qos": str(slurm.get("qos") or "cu_hpc"),
        "exclude": expand_hostlist(slurm.get("exclude")),
        "nodelist": expand_hostlist(slurm.get("nodelist")),
        "cores": cores,
        "mem_per_cpu": mem_per_cpu,
        "mem_mb": per_cpu_mb * cores if per_cpu_mb is not None else None,
        "nodes": nodes,
        "exclusive": slurm.get("exclusive") is True,
        "cores_per_node": cores_per_node,
        "mem_mb_per_node": per_cpu_mb * cores_per_node if per_cpu_mb is not None else None,
    }


def overview_command(user: str, qos: str, partition: str) -> str:
    """The one shell command whose output :func:`parse_overview` reads. Names are validated and quoted."""
    for label, value in (("user", user), ("qos", qos), ("partition", partition)):
        if not _NAME_RE.match(value or ""):
            raise ValueError(f"invalid SLURM {label}: {value!r}")
    u, q, p = shlex.quote(user), shlex.quote(qos), shlex.quote(partition)
    return " ; ".join([
        "echo @@RUNNING",
        f"squeue -u {u} -h -t R -O 'JobID:24,QOS:40,tres-alloc:200'",
        "echo @@PENDING",
        f"squeue -u {u} -h -t PD -o %i | while read j; do scontrol -o show job \"$j\"; done",
        "echo @@QOS",
        f"sacctmgr -n -P show qos {q} format=Name,MaxTRESPU,MaxWall",
        "echo @@PART",
        f"sinfo -p {p} -N -h -o %N",
        "echo @@NODES",
        "scontrol -o show node",
    ])


def _sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {name: [] for name in SECTIONS}
    current: Optional[str] = None
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("@@") and stripped[2:] in out:
            current = stripped[2:]
        elif current and stripped:
            out[current].append(stripped)
    return out


def _node_usable(state: str) -> bool:
    flags = set(re.split(r"[+*]", state.upper()))
    return not flags & {"DOWN", "DRAIN", "DRAINED", "DRAINING", "FAIL", "FAILING", "MAINT", "POWERED_DOWN", ""}


def parse_overview(text: str, request: dict[str, Any]) -> dict[str, Any]:
    """Turn :func:`overview_command` output into jobs, QoS usage and node capacity for ``request``."""
    sec = _sections(text)
    qos = request.get("qos", "")

    jobs: dict[str, dict[str, Any]] = {}
    used_cpus, used_mem = 0, 0.0
    for line in sec["RUNNING"]:
        parts = line.split()
        if len(parts) < 3:
            continue
        job_id, job_qos, tres = parts[0], parts[1], parse_tres(parts[2])
        jobs[job_id] = {"cpus": tres.get("cpus"), "mem_mb": tres.get("mem_mb"), "qos": job_qos}
        if job_qos == qos:
            used_cpus += tres.get("cpus", 0)
            used_mem += tres.get("mem_mb", 0.0)

    pending: list[dict[str, Any]] = []
    for line in sec["PENDING"]:
        kv = dict(_KV_RE.findall(line))
        if "JobId" not in kv:
            continue
        tres = parse_tres(kv.get("TRES", ""))
        if "mem_mb" not in tres:  # older SLURM: rebuild from the per-CPU or per-node minimum
            per_cpu, per_node = parse_mem_mb(kv.get("MinMemoryCPU")), parse_mem_mb(kv.get("MinMemoryNode"))
            cpus = tres.get("cpus") or int(kv.get("NumCPUs", "0") or 0)
            if cpus:
                tres["cpus"] = cpus
            if per_cpu is not None and cpus:
                tres["mem_mb"] = per_cpu * cpus
            elif per_node is not None:
                tres["mem_mb"] = per_node
        job = {
            "cpus": tres.get("cpus"), "mem_mb": tres.get("mem_mb"), "qos": kv.get("QOS", ""),
            "partition": kv.get("Partition", ""), "exclude": expand_hostlist(kv.get("ExcNodeList", "")
                                                                             .replace("(null)", "")),
            "nodelist": expand_hostlist(kv.get("ReqNodeList", "").replace("(null)", "")),
            "reason_code": kv.get("Reason", ""),
        }
        jobs[kv["JobId"]] = job
        pending.append({"job_id": kv["JobId"], **job})

    limits: dict[str, Any] = {}
    for line in sec["QOS"]:
        fields = line.split("|")
        if len(fields) >= 2 and fields[0] == qos:
            tres = parse_tres(fields[1])
            limits = {"max_cpus": tres.get("cpus"), "max_mem_mb": tres.get("mem_mb"),
                      "max_wall": fields[2] if len(fields) > 2 else ""}
    usage = {"qos": qos, "cpus": used_cpus, "mem_mb": used_mem, **limits}

    partition_nodes = set(sec["PART"])
    nodes: list[dict[str, Any]] = []
    for line in sec["NODES"]:
        kv = dict(_KV_RE.findall(line))
        name = kv.get("NodeName")
        if not name:
            continue
        try:
            total_cpus, alloc_cpus = int(kv.get("CPUTot", 0)), int(kv.get("CPUAlloc", 0))
        except ValueError:
            continue
        real, alloc = parse_mem_mb(kv.get("RealMemory")), parse_mem_mb(kv.get("AllocMem", "0"))
        nodes.append({
            "name": name, "state": kv.get("State", ""), "usable": _node_usable(kv.get("State", "")),
            "in_partition": name in partition_nodes,
            "cpus_total": total_cpus, "cpus_free": max(total_cpus - alloc_cpus, 0),
            "mem_total_mb": real, "mem_free_mb": max((real or 0) - (alloc or 0), 0.0) if real else None,
        })

    # A job over several nodes needs its share on each of them, and ``--exclusive`` needs them idle.
    n_nodes = request.get("nodes") or 1
    exclusive = bool(request.get("exclusive"))
    need_cpus = request.get("cores_per_node", request.get("cores", 0))
    need_mem = request.get("mem_mb_per_node", request.get("mem_mb"))
    excluded = set(request.get("exclude") or [])
    pinned = set(request.get("nodelist") or [])
    for node in nodes:
        node["excluded"] = node["name"] in excluded
        node["pinned"] = node["name"] in pinned
        node["fits"] = bool(node["usable"] and node["in_partition"] and not node["excluded"]
                            and (not pinned or node["pinned"])
                            and node["cpus_free"] >= need_cpus
                            and (not exclusive or node["cpus_free"] == node["cpus_total"])
                            and (need_mem is None or (node["mem_free_mb"] or 0) >= need_mem))
    shown = [n for n in nodes if n["in_partition"] and n["usable"] and not n["excluded"]]

    # Why each pending job waits, with the numbers behind "Resources".
    by_name = {n["name"]: n for n in nodes}
    for job in pending:
        allowed = [by_name[name] for name in sorted(partition_nodes)
                   if name in by_name and by_name[name]["usable"] and name not in set(job["exclude"])
                   and (not job["nodelist"] or name in set(job["nodelist"]))] \
            if job.get("partition") == request.get("partition") else []
        job["reason"] = explain_reason(job["reason_code"])
        if job["reason_code"] == "Resources" and allowed and job.get("cpus"):
            best = max(allowed, key=lambda n: (n["cpus_free"] >= job["cpus"], n["mem_free_mb"] or 0))
            job["reason"] = (f"{job['reason']}: needs {job['cpus']} cores · {_gb(job.get('mem_mb'))}; "
                             f"best is {best['name']} with {best['cpus_free']} cores · {_gb(best['mem_free_mb'])} free")
        jobs[job["job_id"]]["reason"] = job["reason"]

    fits_on = [n["name"] for n in shown if n["fits"]]
    if len(fits_on) < n_nodes:
        fits_on = []
    # An exclusive job is charged every core of its nodes: count the smallest nodes it could get.
    cores_charged = request.get("cores", 0)
    if exclusive:
        sizes = sorted(n["cpus_total"] for n in shown
                       if n["cpus_total"] >= need_cpus and (not pinned or n["pinned"]))
        cores_charged = max(cores_charged, sum(sizes[:n_nodes]))
    headroom_ok = True
    if usage.get("max_cpus") is not None and used_cpus + cores_charged > usage["max_cpus"]:
        headroom_ok = False
    if (usage.get("max_mem_mb") is not None and request.get("mem_mb") is not None
            and used_mem + request["mem_mb"] > usage["max_mem_mb"]):
        headroom_ok = False
    return {
        "jobs": jobs,
        "usage": usage,
        "nodes": shown,
        "request": {**request, "fits_on": fits_on, "within_qos": headroom_ok,
                    "cores_charged": cores_charged},
    }


def _gb(mem_mb: Optional[float]) -> str:
    return "? GB" if mem_mb is None else f"{mem_mb / 1024:.0f} GB"


# --- measured speed per node, from the cases already downloaded ---------------------------------------------

_HOST_RE = re.compile(r"^Host\s*:\s*\"?([\w.-]+)", re.M)
_NPROCS_RE = re.compile(r"^nProcs\s*:\s*(\d+)", re.M)
_CELLS_RE = re.compile(r"^\s*cells:\s+(\d+)", re.M)
_TIME_EXEC_RE = re.compile(r"^Time = (\d+)\s*$.*?ExecutionTime = ([\d.]+) s", re.M | re.S)
_speed_cache: dict[str, tuple[tuple[int, int], Optional[dict[str, Any]]]] = {}


def _run_speed(case: Path) -> Optional[dict[str, Any]]:
    """``{"host", "core_us"}`` for one finished/running case: core-microseconds per cell per iteration."""
    log = case / "log.simpleFoam"
    try:
        st = log.stat()
    except OSError:
        return None
    key = (st.st_size, st.st_mtime_ns)
    hit = _speed_cache.get(str(log))
    if hit and hit[0] == key:
        return hit[1]
    result = None
    try:
        with open(log, "rb") as f:
            head = f.read(16384).decode("utf-8", "replace")
            f.seek(max(st.st_size - 1_500_000, 0))
            tail = f.read().decode("utf-8", "replace")
        host, nprocs = _HOST_RE.search(head), _NPROCS_RE.search(head)
        cells = None
        for name in ("log.checkMesh", "log.renumberMesh"):
            p = case / name
            if p.is_file():
                m = _CELLS_RE.search(p.read_text(encoding="utf-8", errors="replace"))
                if m:
                    cells = int(m.group(1))
                    break
        steps = [(int(i), float(t)) for i, t in _TIME_EXEC_RE.findall(tail)]
        steps = steps[-300:]
        if host and cells and len(steps) >= 50:
            (i0, t0), (i1, t1) = steps[0], steps[-1]
            cores = int(nprocs.group(1)) if nprocs else 1
            if i1 > i0 and t1 > t0:  # restarts reset ExecutionTime: skip those
                result = {"host": host.group(1).split(".")[0],
                          "core_us": (t1 - t0) / (i1 - i0) * cores / cells * 1e6}
    except (OSError, ValueError):
        result = None
    _speed_cache[str(log)] = (key, result)
    return result


def node_speeds(cases_dir: Path, min_runs: int = 3) -> dict[str, dict[str, Any]]:
    """Median solver cost per node over the local cases, and how much slower each node is than the fastest.

    ``{"cpu-sr850-01": {"core_us": 21.3, "runs": 20, "relative": 1.0}, ...}``; nodes with fewer than
    ``min_runs`` runs are left out (too few to say).
    """
    per_host: dict[str, list[float]] = {}
    for log in sorted(Path(cases_dir).glob("*/log.simpleFoam")) + sorted(Path(cases_dir).glob("*/*/log.simpleFoam")):
        speed = _run_speed(log.parent)
        if speed:
            per_host.setdefault(speed["host"], []).append(speed["core_us"])
    out: dict[str, dict[str, Any]] = {}
    for host, values in per_host.items():
        if len(values) >= min_runs:
            values = sorted(values)
            mid = len(values) // 2
            median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
            out[host] = {"core_us": round(median, 1), "runs": len(values)}
    if out:
        fastest = min(v["core_us"] for v in out.values())
        for v in out.values():
            v["relative"] = round(v["core_us"] / fastest, 2)
    return out
