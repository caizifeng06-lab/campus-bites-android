"""Manual pre-deployment observation, separate from isolated acceptance. GET only."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request


class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kw):
        return None


def inspect():
    root='https://api.qianban.cloud/campus-bites/'
    stamp=datetime.now(timezone(timedelta(hours=8)))
    paths=['health','v1/menus?limit=1','v2/bootstrap'] + [
        'v1/catalog?'+urlencode(dict(campus=c,day=stamp.date().isoformat(),period='午餐')) for c in ('粤海','丽湖')]
    rows=[]
    client=build_opener(StopRedirect())
    for path in paths:
        row=dict(method='GET',path=path)
        rows.append(row)
        try:
            with client.open(Request(root+path,method='GET'),timeout=10) as resp:
                row['status']=resp.status
                data=json.loads(resp.read(4*1024*1024))
                row['result']={key:data[key] for key in ('status','version','total','schema_version') if key in data}
                if 'items' in data:
                    row['pageCounts']=Counter(x['status'] for x in data['items'])
        except HTTPError as error:
            row.update(status=error.code)
            error.close()
        except Exception as error:
            row.update(error=type(error).__name__)
    return dict(base=root,at=stamp.isoformat(timespec='seconds'),checks=rows)


if __name__=='__main__':
    print(json.dumps(inspect(),indent=2,ensure_ascii=False))
