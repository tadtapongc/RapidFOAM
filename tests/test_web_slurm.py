"""SLURM resource picture for the Cluster & jobs tab (web/services/slurm.py, POST /api/cluster/resources)."""
from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.web.services import slurm  # noqa: E402

# Captured from the team's cluster (SLURM 20.11), trimmed: three running jobs, one pending, QoS cu_hpc.
PENDING = ("JobId=337098 JobName=contcheck UserId=u(1) Priority=1 QOS=cu_hpc JobState=PENDING Reason=Resources "
           "Partition=cpu ExcNodeList=cpu-dx360m4-[01-02] NumCPUs=16 TRES=cpu=16,mem=32G,node=1,billing=16 "
           "MinMemoryCPU=2G")
# The OS field has spaces: the parser must still find the keys after it.
SR850 = ("NodeName=cpu-sr850-01 Arch=x86_64 CPUAlloc=72 CPUTot=88 OS=Linux 3.10 #1 SMP Tue Mar 31 "
         "RealMemory=300000 AllocMem=270336 State=MIXED")
OVERVIEW = """@@RUNNING
337062                  cu_hpc                                  cpu=32,mem=128G,node=1,billing=32
337061                  cu_hpc                                  cpu=32,mem=128G,node=1,billing=32
337099                  cu_hpc                                  cpu=16,mem=32G,node=1,billing=16
@@PENDING
{pending}
@@QOS
cu_hpc|cpu=192,mem=512G|14-00:00:00
@@PART
cpu-dx360m4-01
cpu-dx360m4-02
cpu-sr850-01
cpu-x3850x6-01
@@NODES
NodeName=cpu-bladeh-01 CPUAlloc=0 CPUTot=16 RealMemory=31982 AllocMem=0 State=DOWN*+DRAIN Partitions=cpu
NodeName=cpu-dx360m4-01 CPUAlloc=0 CPUTot=16 RealMemory=130000 AllocMem=0 State=IDLE Partitions=cpu
NodeName=cpu-dx360m4-02 CPUAlloc=0 CPUTot=16 RealMemory=130000 AllocMem=0 State=IDLE Partitions=cpu
{sr850}
NodeName=cpu-x3850x6-01 CPUAlloc=58 CPUTot=80 RealMemory=515696 AllocMem=106496 State=MIXED
NodeName=gpu-1-01 CPUAlloc=32 CPUTot=32 RealMemory=257435 AllocMem=32768 State=ALLOCATED
""".format(pending=PENDING, sr850=SR850)

REQUEST = {"partition": "cpu", "qos": "cu_hpc", "exclude": ["cpu-dx360m4-01", "cpu-dx360m4-02"],
           "cores": 16, "mem_per_cpu": "2G", "mem_mb": 32768.0}


class ParsingTest(unittest.TestCase):
    def test_memory_units(self):
        self.assertEqual(slurm.parse_mem_mb("4G"), 4096.0)
        self.assertEqual(slurm.parse_mem_mb("300000"), 300000.0)
        self.assertEqual(slurm.parse_mem_mb("300000M"), 300000.0)
        self.assertEqual(slurm.parse_mem_mb("1T"), 1024.0 * 1024)
        self.assertEqual(slurm.parse_mem_mb("512K"), 0.5)
        self.assertIsNone(slurm.parse_mem_mb("lots"))
        self.assertIsNone(slurm.parse_mem_mb(None))
        self.assertEqual(slurm.parse_tres("cpu=16,mem=32G,node=1,billing=16"), {"cpus": 16, "mem_mb": 32768.0})

    def test_host_lists(self):
        self.assertEqual(slurm.expand_hostlist("cpu-dx360m4-[01-02]"), ["cpu-dx360m4-01", "cpu-dx360m4-02"])
        self.assertEqual(slurm.expand_hostlist("n-[1-3,7]x,other"), ["n-1x", "n-2x", "n-3x", "n-7x", "other"])
        self.assertEqual(slurm.expand_hostlist(["a-[08-10]", "b"]), ["a-08", "a-09", "a-10", "b"])
        self.assertEqual(slurm.expand_hostlist(None), [])
        self.assertEqual(slurm.expand_hostlist(""), [])

    def test_reasons_in_words(self):
        self.assertEqual(slurm.explain_reason("None"), "")
        self.assertEqual(slurm.explain_reason("Priority"), "Other jobs are ahead of it in the queue")
        self.assertEqual(slurm.explain_reason("SomethingNew"), "SomethingNew")


class CaseRequestTest(unittest.TestCase):
    def test_memory_per_core_follows_the_preset_unless_set(self):
        fine = slurm.case_request({"fidelity": "fine", "parallel": {"n_procs": 32}})
        self.assertEqual((fine["cores"], fine["mem_per_cpu"], fine["mem_mb"]), (32, "4G", 32 * 4096.0))
        mine = slurm.case_request({"fidelity": "fine", "slurm": {"mem_per_cpu": "3G"}, "parallel": {"n_procs": 8}})
        self.assertEqual((mine["mem_per_cpu"], mine["mem_mb"]), ("3G", 8 * 3072.0))
        override = slurm.case_request({"overrides": {"slurm": {"mem_per_cpu": "1G", "exclude": ["n-[1-2]"]}}})
        self.assertEqual(override["mem_per_cpu"], "1G")
        self.assertEqual(override["exclude"], ["n-1", "n-2"])
        self.assertEqual(override["nodelist"], [])
        pinned = slurm.case_request({"slurm": {"nodelist": "cpu-sr850-01"}})
        self.assertEqual(pinned["nodelist"], ["cpu-sr850-01"])

    def test_nodes_and_exclusive_are_part_of_the_request(self):
        req = slurm.case_request({"parallel": {"n_procs": 33},
                                  "slurm": {"nodes": 2, "exclusive": True, "mem_per_cpu": "2G", "qos": None}})
        self.assertEqual((req["nodes"], req["exclusive"], req["cores"], req["cores_per_node"]), (2, True, 33, 17))
        self.assertEqual(req["mem_mb_per_node"], 17 * 2048.0)
        self.assertEqual(req["qos"], "cu_hpc")

    def test_defaults(self):
        req = slurm.case_request(None)
        self.assertEqual((req["partition"], req["qos"]), ("cpu", "cu_hpc"))
        self.assertGreaterEqual(req["cores"], 1)

    def test_command_rejects_unsafe_names(self):
        cmd = slurm.overview_command("tadtapongc", "cu_hpc", "cpu")
        self.assertIn("squeue -u tadtapongc -h -t R", cmd)
        self.assertIn("show qos cu_hpc", cmd)
        self.assertIn("sinfo -p cpu -N", cmd)
        for bad in ("cpu; rm -rf ~", "$(id)", "a b", ""):
            with self.assertRaises(ValueError):
                slurm.overview_command("tadtapongc", "cu_hpc", bad)
            with self.assertRaises(ValueError):
                slurm.overview_command(bad, "cu_hpc", "cpu")


class OverviewTest(unittest.TestCase):
    def test_usage_jobs_and_nodes(self):
        ov = slurm.parse_overview(OVERVIEW, REQUEST)
        self.assertEqual(ov["usage"]["cpus"], 80)
        self.assertEqual(ov["usage"]["mem_mb"], (128 + 128 + 32) * 1024.0)
        self.assertEqual((ov["usage"]["max_cpus"], ov["usage"]["max_mem_mb"]), (192, 512 * 1024.0))
        self.assertEqual(ov["jobs"]["337062"]["cpus"], 32)
        self.assertEqual(ov["jobs"]["337062"]["mem_mb"], 131072.0)

        names = [n["name"] for n in ov["nodes"]]
        self.assertEqual(names, ["cpu-sr850-01", "cpu-x3850x6-01"],
                         "excluded, down and other-partition nodes are not offered")
        sr850, x3850 = ov["nodes"]
        self.assertEqual((sr850["cpus_free"], sr850["mem_free_mb"]), (16, 300000 - 270336))
        # The case that tripped us: cores free on sr850, but not its 32 GB.
        self.assertFalse(sr850["fits"])
        self.assertTrue(x3850["fits"])
        self.assertEqual(ov["request"]["fits_on"], ["cpu-x3850x6-01"])
        self.assertTrue(ov["request"]["within_qos"])

    def test_pending_job_says_what_it_waits_for(self):
        ov = slurm.parse_overview(OVERVIEW, REQUEST)
        job = ov["jobs"]["337098"]
        self.assertEqual((job["cpus"], job["mem_mb"]), (16, 32768.0))
        self.assertTrue(job["reason"].startswith("Waiting for free cores or memory on an allowed node"))
        self.assertIn("needs 16 cores · 32 GB", job["reason"])
        self.assertIn("best is cpu-x3850x6-01 with 22 cores · 400 GB free", job["reason"])

    def test_qos_headroom(self):
        big = dict(REQUEST, cores=120, mem_mb=120 * 1024.0)
        ov = slurm.parse_overview(OVERVIEW, big)
        self.assertFalse(ov["request"]["within_qos"], "80 + 120 cores is over the 192-core limit")
        self.assertEqual(ov["request"]["fits_on"], [])

    def test_older_slurm_without_tres_on_pending_jobs(self):
        text = OVERVIEW.replace(" TRES=cpu=16,mem=32G,node=1,billing=16", "")
        job = slurm.parse_overview(text, REQUEST)["jobs"]["337098"]
        self.assertEqual((job["cpus"], job["mem_mb"]), (16, 32768.0))

    def test_pinned_case_fits_only_on_its_node(self):
        to_sr850 = dict(REQUEST, cores=8, mem_mb=8 * 2048.0, nodelist=["cpu-sr850-01"])
        ov = slurm.parse_overview(OVERVIEW, to_sr850)
        self.assertEqual(ov["request"]["fits_on"], ["cpu-sr850-01"])
        sr850, x3850 = ov["nodes"]
        self.assertTrue(sr850["pinned"])
        self.assertFalse(x3850["pinned"])
        self.assertFalse(x3850["fits"], "room on another node does not help a pinned job")
        ov = slurm.parse_overview(OVERVIEW, dict(REQUEST, nodelist=["cpu-sr850-01"]))
        self.assertEqual(ov["request"]["fits_on"], [], "sr850 lacks the 32 GB")

    def test_fits_considers_nodes_and_exclusive(self):
        # Regression: "fits now" ignored slurm.nodes and slurm.exclusive.
        def fits(**extra):
            return slurm.parse_overview(OVERVIEW, dict(REQUEST, exclude=[], mem_mb=16 * 1024.0, **extra))["request"]

        # 16 cores on one node fits x3850 (58 of 80 cores used), but not when it must be empty.
        self.assertIn("cpu-x3850x6-01", fits()["fits_on"])
        alone = fits(exclusive=True)
        self.assertEqual(alone["fits_on"], ["cpu-dx360m4-01", "cpu-dx360m4-02"])
        # The job is charged whole nodes: only the 88- and 80-core nodes take 40 cores, and 80 + 80 fits 192.
        big = fits(exclusive=True, cores_per_node=40)
        self.assertEqual((big["fits_on"], big["cores_charged"], big["within_qos"]), ([], 80, True))

        # 32 cores over two nodes is 16 on each; over five there are not enough nodes.
        two = dict(cores_per_node=16, mem_mb_per_node=16 * 1024.0)
        self.assertEqual(len(fits(nodes=2, **two)["fits_on"]), 4)
        self.assertEqual(fits(nodes=5, **two)["fits_on"], [])

    def test_pending_pinned_job_is_compared_with_its_node(self):
        text = OVERVIEW.replace("ExcNodeList=cpu-dx360m4-[01-02]",
                                "ReqNodeList=cpu-sr850-01 ExcNodeList=cpu-dx360m4-[01-02]")
        job = slurm.parse_overview(text, REQUEST)["jobs"]["337098"]
        self.assertIn("best is cpu-sr850-01 with 16 cores · 29 GB free", job["reason"])
        self.assertEqual(slurm.parse_overview(OVERVIEW.replace("ExcNodeList", "ReqNodeList=(null) ExcNodeList"),
                                              REQUEST)["jobs"]["337098"]["nodelist"], [])

    def test_empty_output_is_harmless(self):
        ov = slurm.parse_overview("", REQUEST)
        self.assertEqual(ov["nodes"], [])
        self.assertEqual(ov["usage"]["cpus"], 0)


def _fake_case(root: Path, name: str, host: str, s_per_it: float, cells: int, nprocs: int = 16,
               restart: bool = False) -> None:
    case = root / name
    case.mkdir(parents=True)
    head = f'Host       : "{host}"\nnProcs     : {nprocs}\n\n'
    blocks = []
    for i in range(1, 101):
        t = (100 - i) * s_per_it if restart else i * s_per_it
        blocks.append(f"Time = {i}\n\nsmoothSolver: ...\nExecutionTime = {t:.2f} s  ClockTime = {int(t)} s\n\n")
    (case / "log.simpleFoam").write_text(head + "".join(blocks) + "End\n")
    (case / "log.checkMesh").write_text(f"Mesh stats\n    points:           1\n    cells:            {cells}\n")


class NodeSpeedTest(unittest.TestCase):
    def test_median_cost_per_node_and_relative_speed(self):
        root = Path(tempfile.mkdtemp())
        for k in range(3):
            _fake_case(root, f"fast{k}", "cpu-sr850-01.stg", s_per_it=2.0, cells=1_600_000)  # 20 core-us
        for k in range(3):
            _fake_case(root, f"slow{k}", "cpu-x3850x6-01", s_per_it=3.2, cells=1_600_000)    # 32 core-us
        _fake_case(root, "lonely", "cpu-other-01", s_per_it=1.0, cells=1_000_000)
        _fake_case(root, "old/restarted", "cpu-sr850-01", s_per_it=50.0, cells=1_000_000, restart=True)
        speeds = slurm.node_speeds(root)
        self.assertEqual(set(speeds), {"cpu-sr850-01", "cpu-x3850x6-01"}, "fewer than 3 runs: left out")
        self.assertAlmostEqual(speeds["cpu-sr850-01"]["core_us"], 20.0, places=1)
        self.assertEqual(speeds["cpu-sr850-01"]["runs"], 3, "a restarted log (ExecutionTime reset) is skipped")
        self.assertEqual(speeds["cpu-sr850-01"]["relative"], 1.0)
        self.assertEqual(speeds["cpu-x3850x6-01"]["relative"], 1.6)
        self.assertEqual(slurm.node_speeds(root / "missing"), {})


class ResourcesEndpointTest(unittest.TestCase):
    def test_not_connected(self):
        from rapidfoam.web.routers import cluster

        with patch.object(type(cluster.ssh_client), "is_connected", new=property(lambda self: False)):
            self.assertEqual(asyncio.run(cluster.api_cluster_resources({})), {"connected": False})

    def test_one_round_trip_and_speeds(self):
        from rapidfoam.web.routers import cluster

        root = Path(tempfile.mkdtemp())
        for k in range(3):
            _fake_case(root / "cases", f"c{k}", "cpu-sr850-01", s_per_it=2.0, cells=1_600_000)
        commands = []

        def run(command, timeout=None):
            commands.append(command)
            return 0, OVERVIEW, ""

        client = cluster.ssh_client
        with patch.object(type(client), "is_connected", new=property(lambda self: True)), \
                patch.object(client, "username", "tadtapongc"), \
                patch.object(client, "run_command", side_effect=run), \
                patch.object(cluster._state, "PROJECT_ROOT", root):
            data = asyncio.run(cluster.api_cluster_resources(
                {"config": {"parallel": {"n_procs": 16}, "slurm": {"exclude": "cpu-dx360m4-[01-02]"}}}))
        self.assertEqual(len(commands), 1)
        self.assertTrue(data["connected"])
        self.assertEqual([n["name"] for n in data["nodes"]], ["cpu-sr850-01", "cpu-x3850x6-01"])
        self.assertEqual(data["nodes"][0]["speed"]["core_us"], 20.0)
        self.assertIsNone(data["nodes"][1]["speed"])
        self.assertEqual(data["request"]["cores"], 16)

    def test_bad_partition_is_a_400(self):
        from fastapi import HTTPException

        from rapidfoam.web.routers import cluster

        with patch.object(type(cluster.ssh_client), "is_connected", new=property(lambda self: True)), \
                patch.object(cluster.ssh_client, "username", "tadtapongc"):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(cluster.api_cluster_resources({"config": {"slurm": {"partition": "cpu; reboot"}}}))
        self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
