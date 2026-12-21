import gzip
import json
import unittest
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

import server
from test_support import fixture


class MenuTest(unittest.TestCase):
    def setUp(self):
        self.app = server.application(fixture(self))

    def query(self, query, expect=200):
        app = self.app
        env = dict(PATH_INFO="/v1/menus", QUERY_STRING=query)
        setup_testing_defaults(env)
        result = app(env, lambda status, headers: self.assertEqual(int(status[:3]), expect))
        return json.loads(b"".join(result))

    def test_catalog_and_pagination(self):
        first = self.query("limit=1")
        self.assertEqual(first["total"], 545)
        self.assertEqual(first["items"][0]["id"], "f4bf2438-8e3f-377f-8407-0fb95d6195a6")
        second = self.query("limit=1&offset=1")
        self.assertEqual(second["version"], first["version"])
        self.assertNotEqual(first["items"], second["items"])
        self.assertEqual(self.query("offset=545")["items"], [])

    def test_public_gzip_is_negotiated_and_complete(self):
        app = self.app
        for accept, compressed in [("gzip", True), ("br, gzip", True), ("gzip;q=0", False), ("", False)]:
            env = dict(PATH_INFO="/v1/menus", QUERY_STRING="limit=100", HTTP_ACCEPT_ENCODING=accept)
            setup_testing_defaults(env)
            headers = {}
            payload = b"".join(app(env, lambda status, values: headers.update(values)))
            self.assertEqual("Content-Encoding" in headers, compressed)
            self.assertEqual(int(headers["Content-Length"]), len(payload))
            data = gzip.decompress(payload) if compressed else payload
            self.assertEqual(len(json.loads(data)["items"]), 100)

    def test_filters(self):
        self.assertEqual(self.query(urlencode(dict(kind="周边")))["total"], 220)
        rows = self.query(urlencode(dict(campus="粤海", kind="校内", place="听山餐厅", q="牛肉")))
        self.assertGreater(rows["total"], 0)
        for row in rows["items"]:
            self.assertEqual(row["campus"], "粤海")
            self.assertEqual(row["status"], "待核实")
            self.assertIn("牛肉", row["name"])

    def test_bad_query(self):
        for q in ("limit=101", "offset=-1", "campus=x", "kind=x", "q=a&q=b", "missing=x"):
            self.assertEqual(self.query(q, 400)["error"], "bad_query")
