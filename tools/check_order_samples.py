"""Local-only US17 measurement. No image, text, account or path enters the result."""
import argparse
import base64
from contextlib import closing
import io
import json
import os
from pathlib import Path
import secrets
import sys
import time
import unicodedata

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
import demo_catalog
import order_import
import order_ocr_worker
import server


def compare(folder):
    os.environ["CB_ORDER_PYTHON"]=sys.executable
    files=sorted(folder.glob("*.jpg"))
    if not files:
        raise ValueError("expected consented JPEG order screenshots")
    report=[]
    with demo_catalog.database("fixed") as (db,_):
        with closing(server.connect(db)) as conn,conn:
            passwd=secrets.token_hex(20)
            server.create_user(conn,"scan_private",passwd)
            token=server.login(conn,"scan_private",passwd)["token"]
        app=server.application(db)
        for image in files:
            with Image.open(image) as im:
                w,h=im.size
                if max(im.size)>4096 or w*h>8_000_000:
                    raise ValueError("unexpected image dimensions")
                crop=im.crop((0,round(h*.14),w,round(h*.91)))
            buf=io.BytesIO()
            crop.save(buf,"JPEG",quality=92)
            body=json.dumps(dict(version=1,kind="order_import",consent=True,platform="meituan",
                                 jpeg=base64.b64encode(buf.getvalue()).decode())).encode()
            env={"REQUEST_METHOD":"POST","PATH_INFO":"/v2/order-import","CONTENT_LENGTH":str(len(body)),
                 "CONTENT_TYPE":"application/json","wsgi.input":io.BytesIO(body),"HTTP_AUTHORIZATION":"Bearer "+token}
            started=time.perf_counter()
            status=[]
            payload=json.loads(b"".join(app(env,lambda code,headers:status.append(code))))
            elapsed=round(time.perf_counter()-started,2)
            rows=payload.get("items",[])
            raw=order_import.cards(*order_ocr_worker.detect(image.read_bytes(),width=1280))
            def agreed(key):
                def norm(v):
                    if type(v) is not str:
                        return v
                    return "".join(unicodedata.normalize("NFKC",v).split())
                return sum(a[key] not in (None,"") and norm(a[key])==norm(b[key]) for a,b in zip(rows,raw))
            report.append(dict(status=status[0],seconds=elapsed,cropped=len(rows),full=len(raw),
                filled={k:sum(v[k] not in (None,"") for v in rows) for k in ("location","name","priceCents","day","period")},
                matchedAcrossScales={k:agreed(k) for k in ("location","name","priceCents")}))
        with closing(server.connect(db)) as conn:
            for table in ("reported_orders","meals","ledger_requests"):
                if conn.execute("SELECT count(*) FROM "+table).fetchone()[0]:
                    raise AssertionError("scanning must not persist any ledger record")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("approved_folder",type=Path)
    folder=p.parse_args().approved_folder.resolve()
    try:
        result=compare(folder)
    except Exception as error:
        raise SystemExit("Measurement failed: "+type(error).__name__) from None
    print(json.dumps(result,indent=2))
