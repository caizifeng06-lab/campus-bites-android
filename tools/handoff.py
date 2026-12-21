"""Seal the review index only after reconciling the 24 upstream results."""
from datetime import datetime
from html import escape as esc
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import quote, unquote

from verify import ROOT, EV, STAGES, ORDER, artifact, gate, read, save, source, valid_result, prefix, cmd
from suite import CASES, devices
from baseline import require


def collect(out):
    head, sig = source()
    art = out.parent
    progress = read(EV/'progress.json')
    require(progress['case']=='HANDOFF' and progress['status']=='RUNNING' and
            progress['head']==head and progress['source']==sig and not cmd('git','status','--porcelain'),
            'handoff outside clean acceptance run')
    require(prefix(EV,head,sig)==5, 'incomplete S0 through S4')
    attempts = read(EV/'attempts.json')
    audit = read(art/'SUITE/audit.json')
    checksum = gate.digest(art/'candidate.apk')
    require((audit['commit'],audit['source'])==(head,sig) and audit['preflight'] is False and
            audit['debug']['signed'] and audit['debug']['sha256']==checksum and
            audit['oldCertificate']==audit['debug']['certificate'] and not audit['release']['signed'],
            'unbound or incorrectly signed candidate')
    require(devices(art/'SUITE',head,sig,checksum)==audit['devices'], 'device audit changed')
    trace = read(art/'BASE/trace-check.json')
    require(trace['baseline_counts']==dict(android=79,backend=15,extra=13)
            and set(trace['expected_old_failures'].values())=={'A1','A2','A3','B'}, 'wrong baseline')
    results, pictures = {}, {}
    for key in ORDER[:-1]:
        d = art/key
        history = read(EV/'history'/f'{key}-{attempts[key]}.json')
        result = read(d/'result.json')
        valid_result(key,result)
        require(history['case']==key and history['head']==head and history['source']==sig
                and history['attempt']==attempts[key] and history['status']=='PASS'
                and history['observed']==result['observed'] and history['exit']==0,
                'wrong run or failed '+key)
        records = {row['file']:row['sha256'] for row in history['evidence']}
        files = {p.relative_to(EV).as_posix():gate.digest(p) for p in d.rglob('*')
                 if p.is_file() and p.stat().st_size}
        require(files==records and artifact(EV,d/'result.json') in history['evidence']
                and artifact(EV,d/'command.log') in history['evidence'], 'unsealed files '+key)
        results[key] = result['observed']
        shots = sorted(p for p in d.rglob('*.png') if p.stat().st_size)
        if key in CASES:
            traffic=read(d/'http.json')
            # Upgrade must stop at the welcome gate without sending any legacy data.
            require(shots and (traffic==[] if key=='UPGRADE' else len(traffic)>0)
                    and read(d/'details.json'), 'missing device evidence '+key)
            if key in ('PAIR','FAULT'):
                require(len(set(result['devices']))==2, 'missing peer')
        if key=='UI':
            require(len(shots)>=54 and len(read(d/'matrix.json'))==9, 'incomplete UI matrix')
        for shot in shots:
            raw=shot.read_bytes()
            require(raw.startswith(b'\x89PNG\r\n\x1a\n') and raw[-8:-4]==b'IEND', 'invalid image '+str(shot))
        if shots:
            pictures[key]=shots
    for file in EV.rglob('*'):
        if file.is_file():
            require(file.suffix.lower() not in ('.key','.pem','.p12','.jks','.keystore','.db','.sqlite','.sqlite3')
                    and not re.search(rb'-----BEGIN [A-Z ]*PRIVATE KEY-----',file.read_bytes()),'sensitive file '+str(file))
    return head, sig, audit, results, pictures


class Links(HTMLParser):
    def __init__(self,here):
        super().__init__()
        self.here=here
        self.images=0
        self.rows=0

    def handle_starttag(self,tag,attrs):
        if tag=='details':
            self.rows+=1
        if tag in ('img','a'):
            name=dict(attrs)['src' if tag=='img' else 'href']
            if name.startswith('#'):
                return
            p=(self.here/unquote(name)).resolve(strict=True)
            require(EV.resolve() in p.parents and p.is_file() and p.stat().st_size, 'broken link '+name)
            self.images+=int(tag=='img')


STYLE="""
*{box-sizing:border-box}body{margin:0;background:#f4f5ee;color:#202e29;font:15px/1.7 system-ui,"Microsoft Yahei",sans-serif}
main{max-width:1060px;margin:auto;padding:4vw 20px}header{background:#173d34;padding:26px;border-radius:22px;color:white}
small{letter-spacing:.12em;color:#ebb87b}h1{font-size:26px;margin:8px 0}h2{margin:32px 0 12px;font-size:19px}
p{overflow-wrap:anywhere}a{color:#16614b;text-underline-offset:4px;margin-right:16px}
details{background:white;margin:6px 0;padding:14px 18px;border-radius:12px}summary{cursor:pointer}
summary b{display:inline-block;width:105px;color:#196148}summary span{float:right;color:#316a51}
section{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(164px,1fr));margin-top:12px}
section a{margin:0;font-size:12px;overflow-wrap:anywhere;text-decoration:none}
img{width:100%;height:340px;object-fit:contain;background:#faf9f6;border-radius:10px}
nav{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}code{font-family:Consolas,monospace}
@media print{section{display:none}details{break-inside:avoid}}
"""


def render(out,head,sig,audit,results,pictures):
    stamp = datetime.now().astimezone().isoformat(timespec='seconds')
    tests=audit['tests']
    sha=audit['debug']['sha256']
    count=sum(map(len,pictures.values()))
    intro=[
        f'生成时间 {stamp} · Windows / API 35 · 11 条 Android 设备流程 · 共 {count} 张 PNG（含旧基线）',
        '提交 '+head, '源码摘要 '+sig, '隔离候选 APK SHA-256 '+sha, '签名证书 SHA-256 '+audit['oldCertificate'],
        f"Android 单测 {tests['android']} 项，服务端 {tests['backend']} 项，统计自测 {tests['study']} 项，审计反测 {tests['controls']} 项。{tests['lint']} 未报告问题。正式配置仅构建与审计，未签发。",
        '展开项目查看实际观察与截图。BASE 成功表示已准确复现旧错误。PREF 和 SWAP 对应修复后的检查。每项独立计数，部分测试有重叠。',
        '报告生成于最后一项检查期间。提交验收以同目录树的 S0 至 S5 清单及原始 gate.py 复核为准。独立审查与正式发布另行决定。']
    notes=[
        '双客户端通过端口反向映射访问同一个隔离 HTTPS 服务。时钟、账号和核实供应为测试条件。应用联网读取云端配置，进程结束后重新登录。候选包仅用于配套实验环境。',
        '先在一致副本逐行比对 545 个来源、媒体权限和 UID 迁移。保留删除版本与回执。失败事务回滚，已有新写入时按新修订恢复配置并重新审核，禁止整体回灌旧库。',
        '参考图、参考价和当餐核实分开。422 个缺图条目保留缺图状态。未验证真实窗口库存、配料安全、用户试点、实体机或公网部署。未发布正式版。',
        '在新的完整检出中运行 python tools/verify.py --all，随后用 python tools/gate.py build/acceptance '+head+' 检查。证书、签名和原件核查步骤见复验手册。']
    resources=[('report.md','Markdown 报告'),('../candidate.apk','候选 APK'),('../SUITE/audit.json','包审计'),
               ('S5.md','双端与故障复测'),('handoff.md','两轮复测与课程修订'),('review.md','复验手册'),('migration.md','目录迁移'),
               ('private-migration.md','账号迁移'),('contract.json','验收原表')]
    md=['# 食间 0.6.0（6）候选版验收记录','',*intro,'',
        ' · '.join(f'[{title}]({path})' for path,title in resources[1:]),'',
        '| 阶段 | 检查 | 预期 | 状态 | 观察 |','|---|---|---|---|---|']
    html=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
          '<title>食间 · 候选版验收记录</title><style>'+STYLE+'</style><main>',
          '<header><small>CAMPUS BITES　 /　 0.6.0　 ·　 06</small><h1>食间 · 候选版验收记录</h1>',
          *['<p>'+esc(s)+'</p>' for s in intro[:5]],'</header><nav>',
          *[f'<a href="{p}">{t}</a>' for p,t in resources],'</nav>',*['<p>'+esc(s)+'</p>' for s in intro[5:]]]
    results['HANDOFF']='已核对前 24 项记录、签名与设备包、迁移回退和复验资料。报告链接和图像经生成器自检后才写入本项结果。'
    for stage in gate.CONTRACT:
        sid=stage['id']
        html.append(f'<h2>{sid}　{stage["name"]}</h2>')
        for key,expected in STAGES[sid].items():
            observed=results[key].replace('\n',' ')
            status='通过' if key!='HANDOFF' else '见 S5.json'
            md.append(f'| {sid} | [{key}](../{key}/result.json) | {expected} | {status} | '+observed.replace('|','／')+' |')
            html.extend([f'<details><summary><span>{status}</span><b>{key}</b> {esc(expected)}</summary>',
                         f'<p>{esc(observed)}</p>'])
            if key!='HANDOFF':
                for name,title in [('result.json','结果'),('command.log','命令日志'),('details.json','断言记录'),
                                   ('http.json','请求轨迹'),('matrix.json','屏幕矩阵'),('tests.log','测试明细')]:
                    if (out.parent/key/name).is_file():
                        html.append(f'<a href="../{key}/{name}">{title}</a>')
            if key in pictures:
                html.append('<section>')
                for path in pictures[key]:
                    uri='../'+quote(path.relative_to(out.parent).as_posix())
                    title=esc(path.stem)
                    html.append(f'<a href="{uri}"><img loading="lazy" alt="{title}" src="{uri}">{title}</a>')
                html.append('</section>')
            html.append('</details>')
    md+=['','## 复验与使用边界','',*['- '+note for note in notes]]
    html+=['<h2>复验与使用边界</h2>',*['<p>'+esc(n)+'</p>' for n in notes],'</main></html>']
    (out/'report.md').write_text('\n\n'.join(md[:9])+'\n'+'\n'.join(md[9:])+'\n',encoding='utf8')
    (out/'index.html').write_text('\n'.join(html),encoding='utf8')
    check=Links(out)
    check.feed((out/'index.html').read_text(encoding='utf8'))
    check.close()
    require(check.images==count and check.rows==25 and sum(line.startswith('| S') for line in md)==25,'report incomplete')
    return count


def main(out):
    require(out.resolve()==(EV/'artifacts/HANDOFF').resolve(),'wrong output')
    head,sig,audit,results,pictures=collect(out)
    docs=ROOT/'docs/050'
    sources=[docs/name for name in ('S5.md','handoff.md','review.md','migration.md','private-migration.md','trace.csv',
                                     'audit-trace.csv','public-status.json')]+[ROOT/'tools/contract.json']
    for file in sources:
        require(file.stat().st_size>100, 'missing documentation')
        shutil.copyfile(file,out/file.name)
    guide=(docs/'handoff.md').read_text(encoding='utf8')
    require(all(word in guide for word in ('1 号','3 号','5 号','7 号','回退','A1','A2','A3','旧断言','风险')),
            'missing course, defects or rollback notes')
    count=render(out,head,sig,audit,results,pictures)
    observed=f'已核验同提交的 24 份前置结果、11 条设备流程与签名包，交接文档、25 项索引及 {count} 张图像链接检查通过。'
    save(out/'result.json',dict(id='HANDOFF',observed=observed,count=24,skipped=0,commit=head,apk=audit['debug']['sha256']))
    print(observed)


if __name__=='__main__':
    require(len(sys.argv)==3 and sys.argv[2]=='HANDOFF' and __debug__,'invalid invocation')
    main(Path(sys.argv[1]))
