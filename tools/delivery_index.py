"""Refresh cross-links and per-batch changelog without replacing the course originals."""
import argparse
import csv
import json
from pathlib import Path
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
DOC=ROOT/'docs/delivery'
FORMS=ROOT/'docs/course/forms'
GITHUB='https://github.com/caizifeng06-lab/campus-bites-android/issues/'
LIVE=(f"[当前验收进度]({GITHUB}56#issuecomment-7923550075) · "
      f"[GitHub 里程碑]({GITHUB.removesuffix('issues/')}milestones)")
BEGIN='<!-- CampusBites:delivery -->'
END='<!-- /CampusBites:delivery -->'


def output(path,text,write):
    old=path.read_text('utf8') if path.exists() else None
    if old!=text:
        if not write:
            raise ValueError('outdated '+str(path.relative_to(ROOT)))
        path.write_text(text,'utf8')


def update(rows,write=False):
    progress=Counter()
    for row in rows:
        assert (ROOT/row['evidence']).resolve().is_relative_to(ROOT)
        assert (ROOT/row['evidence']).is_file() and row['tests'] and row['observed']
    with (FORMS/'分级迭代.csv').open(encoding='utf-8-sig') as f:
        for case in csv.DictReader(f):
            if case['结论'] in ('通过','未通过','PASS','FAIL'):
                progress[case['级别']]+=1
    status=' · '.join(f"{level} 已记录 {progress[level]} 轮" for level in ('P0','P1','P2'))
    integration=any(row['evidence']=='docs/reviews/P1-integration.md' for row in rows)
    if integration:
        status+=' · P1 整体验证通过（单列）'
    lines=['# 食间 0.6.0 开发与复验证据','',LIVE+' · [P0 定向复验](../reviews/P0-targeted.md)','',
           status+'。只统计已有结论的轮次，含未通过的轮次。进行中的实测见上方进度记录。','',
           '这里记录分支开发进展。已实现、单测通过、真机或模拟器实测和正式验收分别记录。历史 0.5.0 的结果只作对照。各批次所列提交为功能修订，实测包摘要以对应复核记录为准。','',
           '[逐项索引与执行命令](trace.md) · [128 项条件](trace.csv) · [课程验收表](../course/forms/逐项验收.csv) · [轮次](../course/forms/分级迭代.csv) · [隔离演示](demo.md) · [试点与演练](field.md) · [接口变更](api.md) · [供给与配料](supply-contract.md) · [推荐重放](rank-replay.md) · [记餐回执](receipt-api.md) · [反馈](feedback-api.md) · [会话恢复](account-recovery.md) · [维护小组](group-api.md) · [店铺和菜品评价](reviews-api.md) · [跨端交接](web-api.md) · [逐项接口验收](web-api.csv) · [课程稿同步](课程稿同步.md)','',
           '实地核价与真人部分保留 FIELD_PENDING。暂缓的外部调用保留 DEFERRED_EXTERNAL。生产未发布，管理网页由独立协作者开发。','']
    if (DOC.parent/'reviews/Audit-delivery.md').is_file():
        lines[2:2]=['[独立审计后整改与双端启动](../reviews/Audit-delivery.md) · [128 项复核范围](../reviews/Audit-scope.csv) · [逐场景设备证据](../reviews/Audit-devices.csv)。下方保留原分级验收历史。','']
    if integration:
        lines.extend(['[P1 整体验证](../reviews/P1-integration.md) · [32 项验收](../reviews/P1-acceptance.csv) · [实测摘要](../reviews/P1-evidence.csv) · [P1 服务接口](P1-api.md)',''])
    for row in reversed(rows):
        evidence=Path('..','..',row['evidence']).as_posix()
        links='、'.join(f'[#{i}]({GITHUB}{i})' for i in row['issues'])
        lines.extend([f"## {row['id']}　{row['title']}",'',
            f"{row['date']} · {row['head']} · "+'、'.join(row['stories'])+' · '+links,'',
            row['changes'],'',row['tests'],'',row['observed'],'',row['pending'],'',
            f'[详细记录与证据位置]({evidence})',''])
    output(DOC/'README.md','\n'.join(lines),write)
    pages={'README.md':'docs/delivery','docs/README.md':'delivery','server/README.md':'../docs/delivery'}
    pages.update({p.relative_to(ROOT).as_posix():'../delivery' for p in (ROOT/'docs/course').glob('*.md')})
    for name,url in pages.items():
        file=ROOT/name
        content=file.read_text('utf8')
        title,body=content.split('\n',1)
        if BEGIN in body:
            assert body.count(BEGIN)==1 and body.count(END)==1
            body=body.split(END,1)[1]
        recent=rows[-1]
        tag=f"> [0.6.0 开发记录]({url}/README.md) · {recent['id']} {recent['title']} · {status}。下文 0.5.0 部分保留为历史基线。"
        if name=='README.md':
            tag='> '+LIVE+'\n>\n'+tag
        output(file,title+'\n\n'+BEGIN+'\n'+tag+'\n'+END+'\n\n'+body.lstrip('\n'),write)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    data=json.loads((DOC/'batches.json').read_text('utf8'))
    update(data,args.write)
    print(len(data),'开发批次及文档入口已核对')
