"""Package committed backend sources and optional local, pinned binary wheels for CZF."""
import argparse
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile

FILES = {"tools/migrate.py", "tools/import_private.py", "tools/import_media.py", "tools/defaults.json"}

def git(*args):
    return subprocess.check_output(["git", *args])

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wheels", type=Path)
    args = parser.parse_args()
    rev = git("rev-parse", "HEAD").decode().strip()
    with tarfile.open(args.output, "x:gz") as archive:
        def add(name, data):
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
        add("revision", rev.encode())
        for name in sorted(FILES | {n for n in git("ls-tree", "-r", "--name-only", rev, "server").decode().splitlines()
                                   if n.count("/") == 1 and n.endswith(".py") and not n.startswith("server/test")}):
            add(name, git("show", rev + ":" + name))
        if args.wheels:
            for wheel in sorted(args.wheels.glob("*.whl")):
                add("wheels/" + wheel.name, wheel.read_bytes())
    print(rev, hashlib.sha256(args.output.read_bytes()).hexdigest())

if __name__ == "__main__":
    main()
