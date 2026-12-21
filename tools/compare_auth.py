"""Isolated operator comparison, no credentials or real user records."""
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import secrets
import sqlite3
import ssl
import sys
import tempfile
from contextlib import closing
import subprocess
import time

root = Path.cwd()
sys.path.insert(0, str(root/'server'))
import server


def compare(wheels):
    packages = sorted(Path(wheels).glob("*.whl"))
    if not packages:
        raise ValueError("missing offline wheels")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-input", "--disable-pip-version-check",
                        "--target",tmp,"--no-index","--find-links",str(wheels),"--quiet",
                        "Werkzeug==3.1.9","MarkupSafe==3.0.4"],check=True)
        return json.loads(subprocess.check_output([sys.executable,"-B",__file__,str(wheels),tmp]))


def probe(wheels,tmp):
        packages = sorted(Path(wheels).glob("*.whl"))
        sys.path.insert(0,tmp)
        from werkzeug.security import generate_password_hash,check_password_hash
        result=dict(python=platform.python_version(),openssl=ssl.OPENSSL_VERSION,sqlite=sqlite3.sqlite_version,
                    wheels={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in packages},
                    packages={p.name:[p.version,p.metadata.get('License-Expression')] for p in metadata.distributions(path=[tmp])})
        password=secrets.token_urlsafe(24)
        salt=secrets.token_bytes(16)
        reference=server.derive(password,salt)
        assert secrets.compare_digest(reference,server.derive(password,salt))
        assert not secrets.compare_digest(reference,server.derive(password+'x',salt))
        assert not secrets.compare_digest(reference,server.derive(password,secrets.token_bytes(16)))
        encoded=generate_password_hash(password)
        assert check_password_hash(encoded,password)
        assert not check_password_hash(encoded,password+'x')
        assert encoded!=generate_password_hash(password)
        method,library_salt,digest=encoded.split('$')
        result.update(existing_format='separate BLOBs for salt and verifier',
            existing_method='scrypt:32768:8:3',existing_length=len(reference),
            alternate_method=method,alternate_length=len(bytes.fromhex(digest)),
            login_success=True,wrong_password_rejected=True,distinct_salts=True,
            same_storage_layout=False)
        sys.path.pop(0)
        return result


if __name__=='__main__':
    print(json.dumps(compare(sys.argv[1]) if len(sys.argv)==2 else probe(*sys.argv[1:]),ensure_ascii=False,indent=2))
