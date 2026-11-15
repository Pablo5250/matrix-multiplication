"""Run every configuration of the study and measure time, memory and CPU use.

Two kinds of configuration (all settings in config.json), for each size n:
  baseline     ONE Java process (Bench): ijk (Assignment 1, small n only), sequential blocked, and the
               parallel version with threads (Assignment 3)
  distributed  w worker processes (Hazelcast members, Worker) + one driver process (DistributedBench)

While the processes run, this script reads from the operating system every 10 ms the PEAK MEMORY of each
process (psutil: peak working set on Windows, RSS elsewhere), its CPU time and its number of threads. For the
distributed runs it also measures the setup time: from starting the workers until all of them say they are
ready. The bytes sent between the processes are NOT measured: Windows does not count traffic on 127.0.0.1 in
any counter that psutil can read (tested), so the report gives them as an estimate from the data sizes.

Budgets are declared in config.json before running: a configuration whose predicted time (the same method
at the previous size x (n / previous n)^3) is over the budget is not started ("skipped_predicted_over_budget");
a running one that goes over is killed ("timeout" or "memory_limit"). No times are invented.

Usage: python run_benchmarks.py [--quick] [--distributed-only]
  --distributed-only  run only the distributed configurations again and keep the baseline measurements (rows of
                      runs.csv and times_*_p*.csv files) of the previous run
"""
import csv
import math
import os
import statistics
import subprocess
import sys
import threading
import time

import psutil

from common import RAW_DIR, java_command, load_config

POLL_SECONDS = 0.01
MEMORY_METRIC = ("peak working set (psutil peak_wset)" if sys.platform == "win32"
                 else "max sampled RSS (psutil rss)")


class Watched:
    """One process and the largest values seen for it."""

    def __init__(self, popen):
        self.popen = popen
        self.proc = psutil.Process(popen.pid)
        self.peak, self.cpu, self.threads = 0, 0.0, 0

    def sample(self):
        try:
            mi = self.proc.memory_info()
            self.peak = max(self.peak, mi.rss, getattr(mi, "peak_wset", 0))
            t = self.proc.cpu_times()
            self.cpu = t.user + t.system
            self.threads = max(self.threads, self.proc.num_threads())
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass


def kill_all(watched):
    for w in watched:
        if w.popen.poll() is None:
            w.popen.kill()


def watch(watched, main, t0, time_budget, mem_budget_bytes):
    """Sample until the main process ends or a budget is passed. Returns the status."""
    status = None
    while main.popen.poll() is None:
        for w in watched:
            w.sample()
        if sum(w.peak for w in watched) > mem_budget_bytes:
            status = "memory_limit"
        elif time.monotonic() - t0 > time_budget:
            status = "timeout"
        if status:
            kill_all(watched)
            break
        time.sleep(POLL_SECONDS)
    main.popen.wait()
    return status or ("ok" if main.popen.returncode == 0 else f"error_{main.popen.returncode}")


def run_baseline(cfg, method, n, p, warmup, reps, out_csv, log_path, budget, mem_budget):
    cmd = java_command(cfg, "Bench") + [method, str(n), str(p), str(warmup), str(reps), str(out_csv)]
    t0 = time.monotonic()
    with open(log_path, "w", encoding="utf-8") as log:
        main = Watched(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT))
        status = watch([main], main, t0, budget, mem_budget)
    return status, {"wall_s": time.monotonic() - t0, "cpu_s": main.cpu, "driver_peak_bytes": main.peak}


def worker_heap_mb(cfg, n, w):
    """Heap limit (-Xmx) of each worker, from the data it keeps (rule in config.json). Without a limit that fits
    the data, every worker JVM lets its heap grow with garbage up to the limit, and many workers together use
    much more memory than they need."""
    h = cfg["worker_heap"]
    data_mb = 8 * n * n * (1 + 3 / w) / 2 ** 20
    return max(h["min_mb"], math.ceil(h["factor"] * data_mb / h["round_mb"]) * h["round_mb"])


def run_distributed(cfg, n, w, warmup, reps, out_csv, log_path, budget, mem_budget):
    heap = worker_heap_mb(cfg, n, w)
    worker_cmd = java_command(cfg, "Worker", "worker_java_options")
    worker_cmd.insert(1, f"-Xmx{heap}m")
    cluster = f"mm-{n}-{w}-{os.getpid()}-{int(time.time())}"
    t0 = time.monotonic()
    log = open(log_path, "w", encoding="utf-8")
    lock = threading.Lock()
    ready = threading.Semaphore(0)

    def pump(popen, name):                       # copy a worker's output to the log and spot its ready line
        for line in popen.stdout:
            with lock:
                log.write(f"[{name}] {line}")
            if line.startswith("WORKER READY"):
                ready.release()

    workers = []
    for i in range(w):
        popen = subprocess.Popen(worker_cmd + [cluster],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        threading.Thread(target=pump, args=(popen, f"worker{i}"), daemon=True).start()
        workers.append(Watched(popen))
    for _ in range(w):
        if not ready.acquire(timeout=120):
            kill_all(workers)
            log.close()
            return "error_workers_not_ready", {"worker_heap_mb": heap}
    setup_s = time.monotonic() - t0

    cmd = java_command(cfg, "DistributedBench", "driver_java_options") + [cluster, str(n), str(w), str(warmup),
                                                                          str(reps), str(out_csv)]
    t1 = time.monotonic()
    driver_popen = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    threading.Thread(target=pump, args=(driver_popen, "driver"), daemon=True).start()
    driver = Watched(driver_popen)
    status = watch([driver] + workers, driver, t1, budget, mem_budget)
    for wk in workers:                           # the driver has finished: stop the workers
        wk.sample()
        wk.popen.kill()
        wk.popen.wait()
    log.close()
    peaks = [wk.peak for wk in workers]
    return status, {
        "worker_heap_mb": heap, "setup_s": setup_s, "wall_s": time.monotonic() - t1,
        "cpu_s": driver.cpu + sum(wk.cpu for wk in workers),
        "driver_peak_bytes": driver.peak, "worker_peak_max_bytes": max(peaks),
        "worker_peak_mean_bytes": int(statistics.mean(peaks)), "total_peak_bytes": driver.peak + sum(peaks),
        "worker_threads_max": max(wk.threads for wk in workers),
    }


def configurations(cfg, n, quick):
    base = cfg["baseline"]
    threads = cfg["quick"]["parallel_threads"] if quick else base["parallel_threads"]
    workers = cfg["quick"]["workers"] if quick else cfg["workers"]
    out = []
    if n <= base["ijk_max_n"]:
        out.append(("baseline", "ijk", 1))
    out.append(("baseline", "sequential", 1))
    out += [("baseline", "parallel", p) for p in threads]
    out += [("distributed", "distributed", w) for w in workers]
    return out


FIELDS = ["experiment", "method", "n", "threads", "workers", "status", "warmup_runs", "measured_runs", "setup_s",
          "wall_s", "cpu_s", "predicted_total_s", "driver_peak_bytes", "worker_peak_max_bytes",
          "worker_peak_mean_bytes", "total_peak_bytes", "worker_threads_max", "worker_heap_mb", "memory_metric", "time_budget_s",
          "memory_budget_mb"]


def main():
    quick = "--quick" in sys.argv
    distributed_only = "--distributed-only" in sys.argv
    cfg = load_config()
    reps = cfg["measured_runs"]
    budget = cfg["time_budget_seconds_per_configuration"]
    mem_budget = cfg["memory_budget_mb"] * 1024 * 1024
    sizes = cfg["quick"]["sizes"] if quick else cfg["sizes"]
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    runs, base_files, dist_files = [], [], []
    previous, stopped = {}, set()
    kept = {}
    if distributed_only:                         # baseline rows of the previous run, by (method, n, threads)
        with open(RAW_DIR / "runs.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["experiment"] == "baseline":
                    kept[(r["method"], int(r["n"]), int(r["threads"]))] = r
    for n in sizes:
        warmup = cfg["warmup_runs_small_sizes"].get(str(n), cfg["warmup_runs"])   # short runs need more warm-up
        for experiment, method, k in configurations(cfg, n, quick):
            key = (method, k)
            row = {f: "" for f in FIELDS}
            row.update(experiment=experiment, method=method, n=n, threads=k if experiment == "baseline" else 1,
                       workers=k if experiment == "distributed" else 0, warmup_runs=warmup, measured_runs=reps,
                       memory_metric=MEMORY_METRIC, time_budget_s=budget, memory_budget_mb=cfg["memory_budget_mb"])
            if key in previous:
                pred = previous[key][1] * (n / previous[key][0]) ** 3 * (warmup + reps)
                row["predicted_total_s"] = f"{pred:.1f}"
                if pred > budget:
                    stopped.add(key)
            if experiment == "baseline" and distributed_only:
                old = kept[(method, n, k)]
                runs.append({f: old.get(f, "") for f in FIELDS})
                old_csv = RAW_DIR / f"times_{method}_n{n}_p{k}.csv"
                if old_csv.exists() and old["status"] in ("ok", "timeout", "memory_limit"):
                    base_files.append(old_csv)
                continue
            label = f"{method:11s} n={n:5d} {'workers' if experiment == 'distributed' else 'threads'}={k:2d}"
            if key in stopped:
                row["status"] = "skipped_predicted_over_budget"
                runs.append(row)
                print(f"{label}  skipped (predicted over budget)")
                continue

            stem = f"times_{method}_n{n}_{'w' if experiment == 'distributed' else 'p'}{k}"
            out_csv = RAW_DIR / f"{stem}.csv"
            log_path = RAW_DIR / f"log_{stem}.txt"
            print(f"{label}  running ...", flush=True)
            if experiment == "baseline":
                status, info = run_baseline(cfg, method, n, k, warmup, reps, out_csv, log_path, budget, mem_budget)
            else:
                status, info = run_distributed(cfg, n, k, warmup, reps, out_csv, log_path, budget, mem_budget)
            row["status"] = status
            for f, v in info.items():
                row[f] = f"{v:.2f}" if isinstance(v, float) else v
            runs.append(row)
            print(f"{'':30s}  {status}, wall {info.get('wall_s', 0):.1f} s", flush=True)
            if status.startswith("error"):
                print(open(log_path, encoding="utf-8", errors="replace").read()[-3000:])
            if out_csv.exists() and status in ("ok", "timeout", "memory_limit"):
                (dist_files if experiment == "distributed" else base_files).append(out_csv)
            if status == "ok":
                with open(out_csv, encoding="utf-8") as f:
                    t = [int(r["time_ns"]) for r in csv.DictReader(f) if r["run_type"] == "measured"]
                previous[key] = (n, statistics.median(t) / 1e9)
            else:
                stopped.add(key)
            time.sleep(2)

    with open(RAW_DIR / "runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(runs)

    # One file per kind with every raw measurement (the per-configuration files are not kept in git)
    for name, files in (("baseline_times.csv", base_files), ("distributed_times.csv", dist_files)):
        with open(RAW_DIR / name, "w", newline="", encoding="utf-8") as out:
            header_written = False
            for path in files:
                with open(path, encoding="utf-8") as f:
                    header = next(f, None)
                    if header is None:                   # killed before it wrote anything
                        continue
                    if not header_written:
                        out.write(header)
                        header_written = True
                    out.writelines(f)
    print(f"Wrote {RAW_DIR / 'runs.csv'}, {RAW_DIR / 'baseline_times.csv'} and {RAW_DIR / 'distributed_times.csv'}")


if __name__ == "__main__":
    main()
