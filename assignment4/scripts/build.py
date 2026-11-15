"""Get the Hazelcast jar (first time only, checked with its SHA-1) and compile the Java code into build/."""
import hashlib
import shutil
import subprocess
import sys
import urllib.request

from common import BUILD_DIR, HAZELCAST_JAR, HAZELCAST_URL, LIB_DIR, ROOT, classpath, tool


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def get_hazelcast():
    if HAZELCAST_JAR.exists():
        return
    LIB_DIR.mkdir(exist_ok=True)
    print(f"  downloading {HAZELCAST_URL}")
    part = HAZELCAST_JAR.with_suffix(".part")
    urllib.request.urlretrieve(HAZELCAST_URL, part)
    expected = urllib.request.urlopen(HAZELCAST_URL + ".sha1").read().decode().split()[0].strip()
    if sha1(part) != expected:
        part.unlink()
        sys.exit("ERROR: the Hazelcast jar does not match its SHA-1 from Maven Central; it was deleted.")
    part.rename(HAZELCAST_JAR)
    print(f"  SHA-1 OK ({expected})")


def main():
    javac = tool("javac")
    if shutil.which(javac) is None:
        sys.exit("ERROR: 'javac' not found in PATH or JAVA_HOME (install a JDK, see README).")
    get_hazelcast()
    BUILD_DIR.mkdir(exist_ok=True)
    cmd = [javac, "-encoding", "UTF-8", "-cp", classpath(), "-d", str(BUILD_DIR),
           *map(str, sorted((ROOT / "java" / "src").glob("*.java")))]
    print("  $", " ".join(cmd))
    subprocess.run(cmd, check=True)
    print("Build OK")


if __name__ == "__main__":
    main()
