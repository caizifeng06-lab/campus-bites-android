"""Check the public evidence links without reading any local evidence or GitHub service."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import delivery_index as di


class DeliveryLinks(unittest.TestCase):
    def test_live_status_and_recorded_rounds_are_distinct_and_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            forms = root/'docs/course/forms'
            docs = root/'docs/delivery'
            for path in (forms, docs, root/'server'):
                path.mkdir(parents=True)
            for path in (root, root/'docs', root/'server'):
                (path/'README.md').write_text('# Sample\n\nKeep this paragraph.\n', 'utf8')
            (forms/'分级迭代.csv').write_text('级别,结论\nP0,未通过\nP0,复验中\nP1,未执行\n','utf8')
            sample = dict(id='P0/R01',title='正常路径',date='2026-12-22',head='1234567',
                          stories=['US32'],changes='记录',tests='隔离',observed='失败',
                          pending='复核',evidence='docs/README.md',issues=[56])
            with patch.multiple(di,ROOT=root,FORMS=forms,DOC=docs):
                di.update([sample],write=True)
                di.update([sample],write=True)
                di.update([sample])
            review=docs.parent/"reviews"
            review.mkdir(exist_ok=True)
            (review/"Audit-delivery.md").write_text("# Delivery", "utf8")
            with patch.multiple(di,ROOT=root,FORMS=forms,DOC=docs):
                di.update([sample],write=True)
                di.update([sample])
            self.assertEqual((docs/"README.md").read_text("utf8").count("Audit-delivery.md"),1)
            link = '[P0 定向复验](../reviews/P0-targeted.md)'
            self.assertEqual((docs/'README.md').read_text('utf8').count(link),1)
            for page in (docs/'README.md',root/'README.md'):
                text = page.read_text('utf8')
                self.assertEqual(text.count(di.GITHUB+'56#issuecomment-7923550075'),1)
                self.assertEqual(text.count(di.GITHUB.removesuffix('issues/')+'milestones'),1)
                self.assertIn('P0 已记录 1 轮',text)
                self.assertIn('P1 已记录 0 轮',text)
            self.assertTrue((root/'README.md').read_text('utf8').endswith('Keep this paragraph.\n'))
