"""Explicit SSH development sandbox regression only. No production connection or deployment."""
import argparse
import hashlib
import io
from pathlib import Path
import secrets
import subprocess as sp
import sys
import tarfile
import tempfile

BASE="1beef199e448b22560f57f55f451a0be9cc72ec7"
LEGACY=("app/src/main/assets/nearby.json","app/src/main/assets/szu.json",
        "app/src/main/java/cn/campusbites/PhotoCatalog.kt","app/src/main/res/drawable-nodpi/","docs/图片来源.md")


def git(*args,**kw):
    return sp.check_output(["git",*args],**kw)


def pack():
    # Retain the original pinned tree, include only the migration blobs. Not a working repository.
    objects=[BASE,git("rev-parse",BASE+"^{tree}").decode().strip()]
    for line in git("ls-tree","-r","-t","-z",BASE).split(b'\0'):
        if not line:
            continue
        meta,name=line.decode().split('\t')
        _,kind,key=meta.split()
        if kind=="tree" or name.endswith(".gitattributes") or name in LEGACY or name.startswith(LEGACY[3]):
            objects.append(key)
    return git("pack-objects","--stdout",input=("\n".join(objects)+"\n").encode())


def archive(head):
    packet=pack()
    paths=[*sorted(Path('server').glob('*.py'))]
    paths += [Path('tools')/name for name in ['defaults.json','import_media.py','migrate.py','import_private.py','revert_offer.py']]
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as tar:
        for path in paths:
            data=git("show",head+":"+path.as_posix())
            info=tarfile.TarInfo(path.as_posix())
            info.size=len(data)
            tar.addfile(info,io.BytesIO(data))
        info=tarfile.TarInfo("migration.pack")
        info.size=len(packet)
        tar.addfile(info,io.BytesIO(packet))
    return buf.getvalue()


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--key',type=Path)
    cli.add_argument('--target',help='Administrator-provided isolated development account user@host')
    args=cli.parse_args()
    head=git('rev-parse','HEAD').decode().strip()
    data=archive(head)
    print(head,hashlib.sha256(data).hexdigest(),len(data),flush=True)
    if not args.key:
        with tempfile.TemporaryDirectory() as tmp:
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                tar.extractall(tmp,filter="data")
            git("init","-q",cwd=tmp)
            git("index-pack","--stdin",cwd=tmp,input=(Path(tmp)/"migration.pack").read_bytes())
            sp.run([sys.executable,"tools/migrate.py","--db","probe.sqlite","--out","records"],cwd=tmp,check=True)
        return
    if not args.target or args.target.startswith('-') or '@' not in args.target:
        cli.error('explicit isolated SSH target required')
    ssh=['ssh','-i',str(args.key),'-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
         '-o','BatchMode=yes','-o','ConnectTimeout=12',args.target]
    name="cb050-"+secrets.token_hex(8)
    run=f"""set -eu
test "$(pwd)" = /work
umask 077
cd /tmp
mkdir {name}
cd {name}
tar xf -
git init -q
git index-pack --stdin <migration.pack
python3 -V
python3 -m unittest discover -s server -v
"""
    trial=sp.run(ssh+[run],input=data,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=300)
    print(trial.stdout.decode(errors='replace'))
    if trial.returncode or b'\nOK\n' not in trial.stdout or b'skipped=' in trial.stdout or b'Ran 0 tests' in trial.stdout or b'error:' in trial.stdout:
        raise SystemExit(1)


if __name__=='__main__':
    main()
