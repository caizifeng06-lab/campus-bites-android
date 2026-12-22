"""Targeted P0 accessibility regression. Never reports a full matrix."""
import argparse
import json
from pathlib import Path

CASES = ['layout-demo-1440-10', 'layout-demo-640-20', 'layout-demo-780-20',
         'layout-demo-1200-20', 'layout-fixed-1440-10']


def collect(out, primary_only=False):
    from client_lab import APK, CERT
    from lab import PRIMARY, avd_name, devices
    from layout_journey import SCREENS, layout
    from supply_journey import check_apk
    from verify import ROOT
    if out == ROOT or ROOT in out.parents:
        raise ValueError('use external storage')
    check_apk(APK, CERT)
    subset = tuple(s for s in SCREENS if s == PRIMARY or
                   (s.width in (640, 780, 1200) and s.font_scale == 2.0))
    assert len(subset) == 4
    out.mkdir(parents=True, exist_ok=False)
    with devices(out/'avd.log', count=1, screen=PRIMARY) as ids:
        layout(ids, out, avd_name(ids[0]), screens=(PRIMARY,) if primary_only else subset,
               include_fixed=not primary_only)


def sample(out):
    from PIL import Image
    from screen_contrast import match_display, pixels
    def read(p):
        return json.loads(p.read_text(encoding='utf8'))
    data = read(out/'tests/layout.json')
    if data['fullMatrix'] or [c['id'] for c in data['cases']] != CASES or data['status'] != 'CAPTURED':
        raise ValueError('missing or unexpected capture')
    rows = []
    for case in data['cases']:
        name = case['id']
        if case['recording'] != f'tests/{name}-device.json' or case['findings']:
            raise ValueError('unexpected recording or outstanding findings')
        rec = read(out/case['recording'])
        match_display(rec['display'], case['expected'])
        for key, stage in [('first', 'first'), ('actionFrame', 'action')]:
            rows.extend(pixels(Image, out, name, case[key], stage, rec))
    print(json.dumps(rows, indent=2))
    return int(any(r['needsReview'] for r in rows))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('out', type=Path)
    cli.add_argument('--sample', action='store_true', help='check captured PNGs offline with Pillow')
    cli.add_argument('--primary-only', action='store_true', help='repeat the demo primary path only')
    args = cli.parse_args()
    folder = args.out.resolve()
    if args.sample:
        raise SystemExit(sample(folder))
    collect(folder, args.primary_only)
