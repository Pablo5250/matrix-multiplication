"""Record the hardware and software environment into results/environment.txt."""
import platform
import shutil
import subprocess
import sys

import psutil

from common import HAZELCAST_JAR, HAZELCAST_VERSION, RESULTS_DIR, load_config, tool


def first_lines(cmd, n=1):
    """Run a command and return the first n lines of its output (stdout or stderr)."""
    if shutil.which(cmd[0]) is None:
        return "not found"
    r = subprocess.run(cmd, capture_output=True, text=True)
    text = (r.stdout or r.stderr).strip().splitlines()
    return " | ".join(line.strip() for line in text[:n] if "JAVA_TOOL_OPTIONS" not in line)


def cpu_name():
    if sys.platform == "win32":
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_Processor).Name"], capture_output=True, text=True)
        return r.stdout.strip() or platform.processor()
    if sys.platform.startswith("linux"):
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    return platform.processor()


def main():
    cfg = load_config()
    import matplotlib
    env = {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "cpu": cpu_name(),
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_processors": psutil.cpu_count(logical=True),
        "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
        "python": f"{platform.python_implementation()} {platform.python_version()}",
        "psutil": psutil.__version__, "matplotlib": matplotlib.__version__,
        "java_runtime": first_lines([tool("java"), "-version"], 3),
        "javac": first_lines([tool("javac"), "-version"]),
        "java_options (baseline)": cfg["java_options"],
        "java_options (worker)": "-Xmx from worker_heap + " + " ".join(cfg["worker_java_options"]),
        "worker_heap": cfg["worker_heap"]["rule"] + f" (factor {cfg['worker_heap']['factor']}, round {cfg['worker_heap']['round_mb']} MB, min {cfg['worker_heap']['min_mb']} MB)",
        "java_options (driver)": " ".join(cfg["driver_java_options"]),
        "framework": f"Hazelcast {HAZELCAST_VERSION} (open source), {HAZELCAST_JAR.name}",
        "machines": "1 physical machine; every worker is a separate Java process (Hazelcast member) on 127.0.0.1",
        "threads": "baseline: 1 thread (ijk, sequential) or p threads (parallel); distributed: 1 compute thread per "
                   "worker (executor pool size 1) plus the threads Hazelcast and the JVM use for network, JIT and GC",
        "affinity": "none set, the Windows scheduler decides where each process and thread runs",
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    with open(RESULTS_DIR / "environment.txt", "w", encoding="utf-8") as f:
        for k, v in env.items():
            f.write(f"{k:20s}: {v}\n")
    for k, v in env.items():
        print(f"{k:20s}: {v}")


if __name__ == "__main__":
    main()
