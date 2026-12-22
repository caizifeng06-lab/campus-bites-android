"""Windows demo opt-in. Never print or pass secrets as process arguments or environment."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

def load_key():
    if sys.platform!="win32":
        raise RuntimeError("Windows encrypted credential required")
    file=Path(os.environ["LOCALAPPDATA"])/"CampusBites"/"Secrets"/"deepseek.xml"
    if not file.is_file() or file.is_symlink():
        raise RuntimeError("Encrypted credential missing")
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script = """$ErrorActionPreference='Stop'
$c=Import-Clixml -LiteralPath (Join-Path $env:LOCALAPPDATA 'CampusBites\\Secrets\\deepseek.xml')
if($c.UserName -cne 'DeepSeek'){exit 2}
[Console]::Write($c.GetNetworkCredential().Password)"""
    try:
        result=subprocess.run([str(ps),"-NonInteractive","-NoProfile","-Command",script],
            timeout=15,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode==0 and re.fullmatch(rb"sk-[A-Za-z0-9_-]{15,180}",result.stdout):
            return result.stdout.decode("ascii")
    except (OSError,subprocess.TimeoutExpired):
        pass
    raise RuntimeError("Unable to open the local DeepSeek credential")
