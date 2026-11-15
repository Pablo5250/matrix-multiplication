"""Run the correctness tests (known results, identity, zero, every version = the basic i-j-k result, and the
distributed version with 1, 2 and 3 real Hazelcast workers started inside the test process)."""
import subprocess

from common import ROOT, classpath, load_config, tool

if __name__ == "__main__":
    options = load_config()["driver_java_options"]
    subprocess.run([tool("java"), *options, "-cp", classpath(), "Tests"], cwd=ROOT, check=True)
