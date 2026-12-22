"""P0 US29, #48. Offline triage of real first-screen pixels, separate from UI review.

Run with Pillow against tests/layout/raw from round_capture. Never changes that
directory or emits the menu text. A passing sample alone does not establish
readability, speech output, complete glyphs, or accessibility conformance.
"""
import argparse
import hashlib
import json
from pathlib import Path


def luma(rgb):
    def channel(n):
        x=n/255
        return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
    r,g,b=map(channel,rgb)
    return .2126*r+.7152*g+.0722*b


def sample(colors):
    """Estimate ink on a flat surface, ignoring isolated noise and edge pixels."""
    area=sum(n for n,_ in colors)
    count,paper=max(colors)
    if count*2<area:
        raise ValueError('no dominant flat surface')
    base=luma(paper)+.05
    ratios=[]
    for n,rgb in colors:
        value=luma(rgb)+.05
        ratios.append((max(base/value,value/base),n))
    need=max(12,area//500)
    for ratio,n in sorted(ratios,reverse=True):
        need-=n
        if need<=0:
            return ratio
    raise ValueError('undersized region')


def checked(root,relative,digest):
    p=root/relative
    if p.resolve()!=p or not p.is_relative_to(root) or not p.is_file():
        raise ValueError('unexpected screenshot path')
    if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
        raise ValueError('screenshot hash changed')
    return p


def validate_box(rect,content):
    x,y,r,b=rect
    l,t,end,bottom=content
    if not (l<=x<r<=end and t<=y<b<=bottom):
        raise ValueError('text outside content')


def reason(box,dpi,ratio):
    if box[3]-box[1]<12*dpi/160:
        return 'short-or-clipped'
    return 'low-contrast' if ratio<4.5 else 'sampled'


def regions(first,scale,*,action=False):
    # Probe the first recommendation only, before the alternative list.
    labels=first['visibleText']
    tests={'price':lambda s:s.startswith('¥'),
           'merchant':lambda s:'03 面档' in s or '03 号窗口' in s,
           'reason':lambda s:'道中价格最低' in s,
           'primary':lambda s:s=='就吃这个',
           'secondary':lambda s:s=='换一道'}
    found={}
    for item in labels:
        if item['label']=='其他选择':
            break
        for role,test in tests.items():
            if test(item['label']):
                found.setdefault(role,item['rect'])
    required=set(tests) if scale==1 else {'price','merchant'}
    if action:
        required={'primary','secondary'}
    if required-found.keys():
        raise ValueError('missing first-screen roles '+','.join(sorted(required-found.keys())))
    return found


def audit(root,*,require_action=False):
    from PIL import Image
    def read(p):
        return json.loads(p.read_text(encoding='utf8'))
    data=read(root/'tests/layout.json')
    expected={f'layout-demo-{w}-{s}' for w in (1440,1080,640,780,1200)
              for s in (10,13,20)}|{'layout-fixed-1440-10'}
    if not data['fullMatrix'] or len(data['cases'])!=len(expected):
        raise ValueError('incomplete matrix')
    for case in data['cases']:
        name=case['id']
        if name not in expected or case['recording']!=f'tests/{name}-device.json':
            raise ValueError('unrecognized or repeated case')
        expected.remove(name)
        record=read(root/case['recording'])
        if require_action and 'actionFrame' not in case:
            raise ValueError('missing focused frame measurements')
        match_display(record['display'],case['expected'])
        for key,stage in [('first','first'),('actionFrame','action')]:
            if key in case:
                yield from pixels(Image,root,name,case[key],stage,record)


def match_display(shot,display):
    if any(shot[k]!=display[k] for k in ('width','height','dpi','font_scale')):
        raise ValueError('display does not match the shot')


def pixels(Image,root,name,first,stage,record):
    filename=f'screens/{name}-{stage}.png'
    shot,=[s for s in record['screens'] if s['file']==filename]
    match_display(shot,record['display'])
    path=checked(root,filename,shot['sha256'])
    with Image.open(path) as image:
        if (image.format!='PNG' or image.size!=(shot['width'],shot['height'])
                or first['contentPx']!=shot['content_px']
                or name.split('-')[-2:]!=[str(image.width),str(round(shot['font_scale']*10))]):
            raise ValueError('geometry mismatch')
        validate_box(first['contentPx'],[0,0,image.width,image.height])
        for role,box in regions(first,shot['font_scale'],action=stage=='action').items():
            validate_box(box,first['contentPx'])
            rgb=image.crop(box).convert('RGB')
            ratio=sample(rgb.getcolors(rgb.width*rgb.height))
            status=reason(box,shot['dpi'],ratio)
            yield dict(case=name,stage=stage,role=role,box=box,ratio=round(ratio,3),
                       status=status,needsReview=status!='sampled',sha256=shot['sha256'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture',type=Path)
    parser.add_argument('--require-action',action='store_true',help='require focused frame measurements too')
    args=parser.parse_args()
    results=list(audit(args.capture.resolve(strict=True),require_action=args.require_action))
    print(json.dumps(results,indent=2))
    raise SystemExit(int(any(r['needsReview'] for r in results)))
