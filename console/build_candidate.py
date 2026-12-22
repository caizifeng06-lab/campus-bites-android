"""Build a private, standalone review bundle. Only bundle/site belongs in the web root."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def site_files():
    dist = HERE/'dist-connected'
    files = list(dist.rglob('*'))
    assets = {f.relative_to(dist).as_posix(): f for f in files if f.is_file()}
    expected = {'index.html', 'brand.svg', 'scene.svg'}
    if (any(f.is_symlink() for f in files) or not expected <= assets.keys() or
        not all(re.fullmatch(r'assets/[A-Za-z0-9_-]+\.(js|css)', n) for n in assets.keys()-expected)):
        raise ValueError('invalid connected assets')
    html = assets['index.html'].read_text('utf8')
    if not all('./'+name in html for name in assets.keys()-expected):
        raise ValueError('unreferenced assets')
    js = '\n'.join(f.read_text('utf8') for n,f in assets.items() if n.endswith('.js'))
    if '/console-api' not in js or any(s in js for s in ['/_lab','/demo/','local-demo-only','手机端模拟']):
        raise ValueError('expected the connected build')
    return assets


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    out = p.parse_args().folder.resolve()
    if out == ROOT or ROOT in out.parents or out.exists():
        p.error('supply a new private folder outside this checkout')
    files = {'site/'+name:src for name,src in site_files().items()}
    files.update({'code/console/'+name: HERE/name for name in ('gateway.py','connected_service.py','hosted.py')})
    files.update({'code/server/'+f.name:f for f in (ROOT/'server').glob('*.py')
                  if not f.name.startswith('test') and f.name not in ('wsgi.py','order_ocr_worker.py')})
    files.update({n: HERE/'deploy'/n for n in ('site.conf','verify_host.py','README.md')})
    out.mkdir(parents=True,mode=0o700)
    for name, src in files.items():
        dest = out/name
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(src,dest)
    subprocess.run([sys.executable,'-B',HERE/'connected_service.py','seed','--output',out/'seed.sqlite'],
                   check=True,stdout=subprocess.DEVNULL)
    (out/'seed.sha256').write_text(digest(out/'seed.sqlite')+'\n',encoding='ascii',newline='\n')
    names = sorted(list(files)+['seed.sqlite','seed.sha256'])
    (out/'SHA256SUMS').write_text(''.join(digest(out/n)+'  '+n+'\n' for n in names),encoding='ascii',newline='\n')
    subprocess.run([sys.executable,'-B',out/'verify_host.py',out],check=True)
    target = out.parent / (out.name+'.tar.gz')
    with tarfile.open(target,'x:gz') as archive:
        for name in names+['SHA256SUMS']:
            header = archive.gettarinfo(str(out/name),arcname=name)
            header.uid = header.gid = header.mtime = 0
            header.uname = header.gname = ''
            header.mode = 0o600
            with (out/name).open('rb') as f:
                archive.addfile(header,f)
    print('archive SHA-256',digest(target))
    print('index SHA-256',digest(out/'site/index.html'))


if __name__ == '__main__':
    main()
