"""Install exact SSH actions on the existing root-owned sandbox shell. Run as administrator."""
from pathlib import Path
import subprocess
import pwd
import os

shell = Path("/usr/local/sbin/campus-bites-shell")
policy = Path("/etc/sudoers.d/campus-api-czf")
uid = pwd.getpwnam("CZF").pw_uid
actions = "status logs backup check deploy migrate restart rollback ai-status ai-config ai-key".split()
names = "|".join("'campus-api " + a + "'" for a in actions)
rules = "".join(f"#{uid} ALL=(root) NOPASSWD: /usr/local/sbin/campus-api {a}\n" for a in actions)
prefix = 'mountpoint -q /srv/campusdev || exit 1\n'
extra = """case "${SSH_ORIGINAL_COMMAND-}" in
    """ + names + """)
        exec /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sudo -n /usr/local/sbin/campus-api "${SSH_ORIGINAL_COMMAND#campus-api }" ;;
    campus-api|campus-api' '*) echo 'Unsupported campus-api command' >&2; exit 2 ;;
esac
"""
source = shell.read_text()
if source.count(prefix) != 1 or os.getuid() != 0 or shell.stat().st_uid != 0:
    raise RuntimeError("unexpected sandbox")
if extra not in source:
    if "campus-api" in source:
        raise RuntimeError("check existing grant")
    source = source.replace(prefix, prefix + extra)
for path, contents, mode, test in [(policy, rules, 0o440, ["visudo","-cf"]), (shell, source, 0o755, ["bash","-n"])]:
    tmp = path.with_suffix(".pending")
    tmp.write_text(contents)
    tmp.chmod(mode)
    subprocess.run([*test, tmp], check=True)
    tmp.replace(path)
