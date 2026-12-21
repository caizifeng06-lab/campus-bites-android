"""Read-only Web handoff checks. Does not connect to a backend or certify a test."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys


ROOT=Path(__file__).resolve().parents[1]
TABLE=ROOT/'docs/delivery/web-api.csv'
CONTRACTS=ROOT/'docs/console/contracts.md'
COLUMNS="""编号 级别 故事 Issue 任务 来源 旧约定 方法 路径 参数类型与单位 返回样例 角色与范围 错误码 版本与兼容性 幂等及重试
提交号 接口状态 测试命令 测试覆盖 负责端 依赖 Web接入 待接字段与操作 成功 空数据 拒绝 冲突 超时 限流 服务异常
服务实测 Web模拟 跨端实测 实测证据""".split()
STAGES={
    'P0':"""HEALTH LOGIN LOGOUT BOOT CATALOG MENUS OFFER COMPARE DIRECTORY SELECT TRIAL INSPECT MEALS HISTORY
    RECEIPT CHANGES DETAIL PRICE WINDOW SOLD DECIDE MEDIA GAPS SUBMIT REPORT PHOTOS PRIVATE-PHOTO
    PHOTO-REVIEW WITHDRAW""",
    'P1':"""SESSION USERS ACCESS SUMMARY HEAT QUEUE QUEUE-ONE VENUES VENUE-PREVIEW VENUE-CHANGE
    VENUE-REVIEW ADMIN-SOLD ADMIN-MEDIA ADMIN-ACTION EFFECTIVE DRAFTS DRAFT-ONE CONFIG-PREVIEW
    CONFIG-SAVE CONFIG-CANCEL CONFIG-REVIEW CONFIG-HISTORY REVIEW-REPORTS AUDIT REVERT LINK""",
    'P2':"ORDER SIGN ADAPTER CONFIRM CONTRIBUTE CAMPUS QUOTES",
}
PROPOSALS=['#41 身份复核','#41 账号列表','#41 变更授权','#41 工作台','#42 申请分页','#42 场所层级',
           '#42 售罄','#45 图片投稿','#45 审核、举报、撤图','#57 配置与回退','#42 #58 审计与恢复']
ISSUE=r'https://github\.com/caizifeng06-lab/campus-bites-android/issues/[1-9]\d*'
SCENARIOS='成功 空数据 拒绝 冲突 超时 限流 服务异常'.split()
# Samples are excerpts showing the changed behavior, not schemas for all valid responses.
EXCERPTS={
    'PRICE':('POST','/v1/changes','item.price item.priceCents ingredients.mode'),
    'WITHDRAW':('POST','/v2/media-changes/{id}/withdraw','state withdrawal withdrawn explanation'),
    'SELECT':('POST','/v2/selection','items.shortReason items.budgetGapCents items.factors requestVersion explanationVersion'),
    'TRIAL':('POST','/v2/selection','trials.addedCount trials.deltaCents suggestion.priceOverCents'),
    'INSPECT':('POST','/v2/selection/inspect','items.matches items.matchReason items.budgetGapCents'),
    'MEALS':('POST','/v2/me/meals','result.id revision replay'),
    'RECEIPT':('GET','/v2/me/requests/{requestId}','liveMealId revision currentRevision'),
}


def require(ok,message):
    if not ok:
        raise ValueError(message)


def read():
    with TABLE.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream)
        require(reader.fieldnames==COLUMNS,'表头与接口交接要求不符')
        return list(reader)


def validate_excerpt(row,sample):
    key=row['编号']
    method,path,fields=EXCERPTS[key]
    require((row['方法'],row['路径'])==(method,path),f'{key} 方法或路径不符')
    for field in fields.split():
        value=sample
        for part in field.split('.'):
            if isinstance(value,list) and value:
                value=value[0]
            require(isinstance(value,dict) and part in value,f'{key} 样例缺少 {field}')
            value=value[part]
    if key=='RECEIPT':
        require('result' not in sample and type(sample['currentRevision']) is int and
                type(sample['revision']) is int and sample['currentRevision']>sample['revision'],
                '旧回执仅可指向现存记录，不得恢复正文')


def validate(rows):
    source=CONTRACTS.read_text(encoding='utf8').split('## 未开放的接口提案',1)[1]
    names=[row.split('|')[1] for row in source.splitlines() if row.startswith('|#')]
    require(names==PROPOSALS,'未开放表有变更，请人工核对提案序号及等价路径')
    entries={row['编号']:row for row in rows}
    require(len(entries)==len(rows),'接口编号重复')
    for stage,keys in STAGES.items():
        for key in keys.split():
            require(key in entries and entries[key]['级别']==stage,f'缺少 {stage} {key}')
    for index,name in enumerate(names,1):
        links=[r['Issue'] for r in rows if r['来源']==f'提案{index:02}']
        for n in re.findall(r'#(\d+)',name):
            require(any(url.endswith('/'+n) for link in links for url in link.split()),f'缺 {name} 关联')
    for row in rows:
        key=row['编号']
        require(set(row)==set(COLUMNS) and all(v and v.strip() for v in row.values()),f'{key} 缺列或空字段')
        require(row['级别'] in STAGES and re.fullmatch('[A-Z][A-Z0-9-]*',key),f'{key} 编号或级别')
        require(all(s in {f'US{i:02}' for i in range(1,33)} for s in row['故事'].split()),f'{key} 故事号')
        require(all(re.fullmatch(ISSUE,url) for url in row['Issue'].split()),f'{key} 缺项目 Issue 链接')
        require(row['方法'] in ('GET','POST','PUT','DELETE') and
                re.fullmatch(r'/(?:health|v[12]/[A-Za-z0-9{}/_-]+)',row['路径']),f'{key} 仅列相对服务路由')
        require(re.fullmatch('[0-9a-f]{7,40}',row['提交号']),f'{key} 提交号')
        sample=json.loads(row['返回样例'])
        require(isinstance(sample,dict) and sample,f'{key} 返回样例')
        if key in EXCERPTS:
            validate_excerpt(row,sample)
        require(not re.search(r'\b[A-Za-z]:[\\/]|/Users/|/home/|PRIVATE KEY|Bearer\s+\S|github_pat_|gh[pousr]_\w{20,}',
                              ' '.join(row.values())),f'{key} 需脱敏')
        require(not re.search(r'"(?:token|password|secret|credential|address|email|jpeg|uid)"\s*:',
                              row['返回样例'],re.I),f'{key} 响应样例禁止身份、凭据、原图')
        require(row['接口状态'] in ('已有可用','需扩展','待实现','已验证'),f'{key} 接口状态')
        if row['接口状态']=='待实现' and row['方法']=='POST' and key not in ('CONFIG-PREVIEW','VENUE-PREVIEW','QUOTES'):
            require(all(field in row['参数类型与单位'] for field in ('requestId','base','reason'))
                    and 'traceId' in row['幂等及重试'],f'{key} 管理写入与追踪缺字段')
        if row['测试命令'].startswith('python tools/web_contract_table.py'):
            require(row['测试命令']==f'python tools/web_contract_table.py --id {key}' and
                    row['服务实测']!='PASS',f'{key} 表格核对不得算服务实测')
        if row['路径']=='/v2/me' or row['路径'].startswith('/v2/me/'):
            require(row['Web接入']=='禁止代理',f'{key} 管理端不得访问私人资源')
        for lane in ('服务实测','Web模拟','跨端实测'):
            require(row[lane] in ('PASS','FAIL','BLOCKED','NOT_RUN'),f'{key} {lane} 不得以外部暂缓跳过本期')
            if row[lane]!='NOT_RUN':
                require(lane+'=' in row['实测证据'],f'{key} 缺独立 {lane} 证据')
        if row['接口状态']=='已验证':
            require(row['服务实测']=='PASS',f'{key} 缺服务证据')
            require(not any(re.search('待测|未测|待验|未验|NOT_RUN|BLOCKED|FAIL',row[s]) for s in SCENARIOS),
                    f'{key} 七类条件仍有未验证项')
            if row['级别']=='P1':
                require(row['跨端实测']=='PASS',f'{key} 缺真联调证据')
        if row['接口状态']=='待实现':
            require('PASS' not in (row['服务实测'],row['跨端实测']),f'{key} 未实现不能通过')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--id',help='输出指定行，仍校验全部映射')
    args=parser.parse_args()
    rows=read()
    validate(rows)
    if args.id:
        matches=[r for r in rows if r['编号']==args.id]
        require(len(matches)==1,'没有该编号')
        print(json.dumps(matches[0],ensure_ascii=False,indent=2))
    else:
        for label in ('级别','接口状态','服务实测','Web模拟','跨端实测'):
            print(label,dict(Counter(r[label] for r in rows)))
    print(f'{len(rows)} 行索引与 {len(PROPOSALS)} 项提案核对完成，未调用 HTTP 或操作客户端。')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
