"""Small helpers shared by all the scripts (paths, config, how to start Java)."""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # .../assignment4
QUICK = "--quick" in sys.argv                           # the quick check never overwrites the real results
RESULTS_DIR = ROOT / ("results_quick" if QUICK else "results")
RAW_DIR = RESULTS_DIR / "raw"
FIGURES_DIR = ROOT / ("figures_quick" if QUICK else "figures")
BUILD_DIR = ROOT / "build"
LIB_DIR = ROOT / "lib"
EXE = ".exe" if sys.platform == "win32" else ""

# The distributed framework: Hazelcast (open-source edition), one jar from Maven Central
HAZELCAST_VERSION = "5.7.0"
HAZELCAST_JAR = LIB_DIR / f"hazelcast-{HAZELCAST_VERSION}.jar"
HAZELCAST_URL = (f"https://repo1.maven.org/maven2/com/hazelcast/hazelcast/{HAZELCAST_VERSION}/"
                 f"hazelcast-{HAZELCAST_VERSION}.jar")


def tool(name):
    """Full path of a program: first from PATH, then from JAVA_HOME/bin (for java, javac)."""
    found = shutil.which(name)
    if found is None and os.environ.get("JAVA_HOME"):
        candidate = Path(os.environ["JAVA_HOME"]) / "bin" / (name + EXE)
        found = str(candidate) if candidate.exists() else None
    return found or name


def load_config():
    with open(ROOT / "config.json", encoding="utf-8") as f:
        return json.load(f)


def classpath():
    return os.pathsep.join([str(BUILD_DIR), str(HAZELCAST_JAR)])


def java_command(cfg, main_class, options_key="java_options"):
    """java + options + classpath + main class. Workers and the driver have their own options in config.json."""
    return [tool("java"), *cfg[options_key], "-cp", classpath(), main_class]
