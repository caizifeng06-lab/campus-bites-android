"""Check two rendered, contrast-bearing target regions. Never log account labels."""
import base64
from functools import lru_cache
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

from device_ui import bounds


def jdk(name):
    home = os.environ.get('JAVA_HOME')
    return str(Path(home)/'bin'/name) if home else name


@lru_cache(maxsize=1)
def compiled():
    temp = tempfile.TemporaryDirectory(prefix='cb-frame-check-')
    subprocess.run([jdk('javac'),'-encoding','UTF-8','-d',temp.name,
                    str(Path(__file__).with_name('FrameCheck.java'))],check=True,timeout=30)
    return temp


def visible_pair(first,second,regions):
    if len(set(regions))<2 or any(len(r)!=4 for r in regions):
        return False
    data = b''.join(struct.pack('>I',len(png))+png for png in (first,second))
    result = subprocess.run([jdk('java'),'-Djava.awt.headless=true','-cp',compiled().name,'FrameCheck',
                             *(str(n) for box in regions for n in box)],
                            input=data,stdout=subprocess.PIPE,check=True,timeout=10)
    return result.stdout==b'ready'


def rendered_shot(ui,name,labels,timeout=12):
    """Bind two non-private, static labels to pixels in the frames we actually save."""
    path = ui.out/(name+'.png')
    if path.resolve().parent!=ui.out.resolve() or path.exists() or path.is_symlink():
        raise ValueError('Unexpected or existing screenshot')
    def boxes():
        nodes = ui.nodes()
        if any(row['password']=='true' for row in nodes):
            raise ValueError('Unexpected credential form')
        return [bounds(next(row for row in nodes if row['text']==label)) for label in labels]
    def frame():
        png = base64.b64decode(ui._rpc('shot'),validate=True)
        if not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('Invalid PNG')
        return png
    until = time.monotonic()+timeout
    while time.monotonic()<until:
        try:
            before = boxes()
            first = frame()
            time.sleep(.25)
            second = frame()
            if boxes()==before and visible_pair(first,second,before):
                with path.open('xb') as f:
                    f.write(second)
                return path
        except StopIteration:
            pass
        time.sleep(.12)
    raise TimeoutError('Target regions not stable: '+name)
