# Assignment 4: Distributed Matrix Multiplication (Java + Hazelcast)

Big Data, Individual Assignment 4, 2026-2027

Author: Pablo Castillo Garcerá

**Question:** how does a distributed matrix multiplication scale when workers are added, and how much of the
time goes to computation, communication and the framework?

**Environment (allowed by the instructor):** one physical machine. Every worker is a separate Java process (a
Hazelcast member) on 127.0.0.1, and the driver is one more process (a Hazelcast client). This shows the cost of
the framework and of moving data between processes, not the speed of a real network between machines.

## How it works

| Step | What happens | Code |
|---|---|---|
| Partitioning | B is cut into bands of 64 rows and stored in a distributed map (IMap) spread over the workers. A and C are cut into w bands of rows, one per worker | `DistributedMultiply` |
| Placement | band i of A travels inside a task to worker i (executor service, one task thread per worker). The worker reads all of B from the map and multiplies with the blocked code of Assignment 3 | `BandTask`, `DenseMultiply.blockedRows` |
| Collection | each worker returns its band of C; the driver puts the bands together and deletes the map of B | `DistributedMultiply`, `BandResult` |

Compared versions, all with the same matrices: `ijk` (Assignment 1, n ≤ 2048),
`sequential` (blocked, no threads), `parallel` (Assignment 3, 2 to 12 threads) and `distributed` (1 to 12 workers).

## Main results

All runs of all versions gave exactly the same result (same checksum as the sequential version). 29 of the 30
distributed configurations finished; n = 8192 with 1 worker passed the 20 minute limit.

| n | sequential (s) | best distributed (s) | best speedup | 12 workers (s) | 12 threads (s) |
|---:|---:|---:|---:|---:|---:|
| 512 | 0.017 | 0.032 (2 workers) | 0.53 | 0.042 | 0.003 |
| 1024 | 0.138 | 0.111 (6 workers) | 1.25 | 0.127 | 0.022 |
| 2048 | 1.22 | 0.515 (8 workers) | 2.36 | 0.578 | 0.156 |
| 4096 | 11.2 | 3.09 (8 workers) | 3.63 | 3.21 | 1.69 |
| 8192 | 118 | 26.2 (12 workers) | 4.49 | 26.2 | 13.2 |

* The distributed version is faster than the sequential one from n = 1024, but it scales much worse than threads
  and stops improving after 6 or 8 workers for n up to 4096.
* Every worker needs all of B, so the data sent is about (w + 2) x 8n² bytes (estimate: loopback traffic is not
  counted by Windows). At n = 4096 with 12 workers, 41% of the time is not multiplication; reading B takes 1.16 s
  of the slowest worker.
* Memory of all the processes together grows with the workers: at n = 8192 from 8.5 GiB (2 workers) to 17.9 GiB
  (12 workers), against 3.3 GiB for 12 threads in one process.
* Starting the cluster: about 2 s for 1 worker, 6 to 9 s for 2 or more.

**About the memory and the heap limits.** In the first full run every worker had `-Xmx6g`; the JVMs let their
heaps grow with garbage and the run passed the 20 GiB budget at n = 8192 (2 to 8 workers) and at n = 4096 (12
workers) (status in [`results/raw/runs_first_attempt.csv`](results/raw/runs_first_attempt.csv)). Now each
worker reads B in batches of 16 bands and gets a heap limit from the data it keeps (`worker_heap` in
`config.json`), and all the distributed configurations were measured again (`run_benchmarks.py
--distributed-only`). The sequential and parallel times are from the first run. At n = 8192 the multiplication
inside a worker was much slower than in one process and it changed with the heap size (see the report,
section 5), so the n = 8192 distributed times should be read with care.

Full tables: [`results/summary.md`](results/summary.md).

## Folders

| Folder | What is inside |
|---|---|
| `java/src/` | `Worker` (one Hazelcast member), `DistributedBench` (the driver), `DistributedMultiply`, `BandTask`, `Band`, `BandResult`, `Cluster` (Hazelcast settings), `Bench` (baseline versions), `DenseMultiply` and `ParallelMultiply` (from Assignment 3), `Tests` |
| `scripts/` | Download Hazelcast and build, tests, run the benchmark (starts the workers, measures time, memory, CPU), tables and figures |
| `results/` | Raw times (`raw/baseline_times.csv`, `raw/distributed_times.csv` with the time of every phase), memory and status (`raw/runs.csv`), summary tables, computer info |
| `figures/` | Strong scaling, threads against workers, parts of the time, share that is not multiplication, total memory |

All the settings (sizes, worker counts, seeds, runs, limits, Java options of the workers and the driver) are in
[`config.json`](config.json). The Hazelcast settings are in [`java/src/Cluster.java`](java/src/Cluster.java):
local address only, fixed list of local ports, no multicast, executor pool size 1, no backups for the map of B,
usage statistics turned off.

## How to run it

You need Python 3.10+, a JDK 17+ (`javac`, `java`) and internet the first time (to download Hazelcast). Close
other programs first: the benchmark uses all the cores.

On Windows, double-click:

* `quick_test.bat`: quick check with small sizes (about 1 minute, writes to `results_quick/` and `figures_quick/`)
* `run_all.bat`: the full study (about 2 hours)

Or step by step, from this folder:

```sh
pip install -r requirements.txt
python scripts/collect_env.py      # computer and software -> results/environment.txt
python scripts/build.py            # downloads lib/hazelcast-5.7.0.jar (SHA-1 checked) and compiles
python scripts/run_tests.py        # 50 correctness tests, also with 1, 2 and 3 real Hazelcast workers
python scripts/run_benchmarks.py   # starts workers and driver, measures everything -> results/raw/
python scripts/analyze.py          # tables and figures -> results/, figures/
```

One distributed configuration can also be run by hand (Windows uses `;` in the class path, Linux and macOS `:`).
Start the workers in separate terminals, then the driver:

```sh
java -cp "build;lib/hazelcast-5.7.0.jar" Worker my-cluster
java -cp "build;lib/hazelcast-5.7.0.jar" Worker my-cluster
java -cp "build;lib/hazelcast-5.7.0.jar" DistributedBench my-cluster 2048 2 3 5 out.csv
```

The driver arguments are: cluster name, n, number of workers, warm-up runs, measured runs, output file. The
benchmark script also adds the Java options from `config.json`.
