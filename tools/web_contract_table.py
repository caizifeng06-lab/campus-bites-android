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
    'P0':"""HEALTH REGISTER LOGIN LOGOUT ME LEGACY-GET LEGACY-PUT LEGACY-DELETE
    GROUPS GROUP-CREATE GROUP-JOIN GROUP-LEAVE GROUP-SUBMIT CHANGE-READ CHANGE-WITHDRAW
    BOOT CATALOG MENUS OFFER COMPARE DIRECTORY SELECT TRIAL INSPECT PREVIEW FEEDBACK MEALS HISTORY
    RECEIPT CHANGES DETAIL PRICE WINDOW SOLD DECIDE MEDIA GAPS SUBMIT REPORT PHOTOS PRIVATE-PHOTO
    PHOTO-REVIEW WITHDRAW PLACE-REVIEWS PLACE-RATE PLACE-WITHDRAW OFFER-REVIEWS OFFER-RATE
    OFFER-WITHDRAW REVIEW-REPORT REVIEW-APPEAL REVIEW-QUEUE REVIEW-DECIDE REVIEW-MINE""",
    'P1':"""SESSION USERS ACCESS SUMMARY HEAT QUEUE QUEUE-ONE VENUES VENUE-PREVIEW VENUE-CHANGE
    VENUE-REVIEW ADMIN-SOLD ADMIN-MEDIA ADMIN-ACTION EFFECTIVE DRAFTS DRAFT-ONE CONFIG-PREVIEW
    CONFIG-SAVE CONFIG-CANCEL CONFIG-REVIEW CONFIG-HISTORY REVIEW-REPORTS AUDIT REVERT LINK""",
    'P2':"ORDER SIGN ADAPTER CONFIRM CONTRIBUTE CAMPUS QUOTES",
}
PROPOSALS=['#41 身份复核','#41 账号列表','#41 变更授权','#41 工作台','#42 申请分页','#42 场所层级',
           '#42 售罄','#45 图片投稿','#45 审核、举报、撤图','#57 配置与回退','#42 #58 审计与恢复']
ISSUE=r'https://github\.com/caizifeng06-lab/campus-bites-android/issues/[1-9]\d*'
SCENARIOS='成功 空数据 拒绝 冲突 超时 限流 服务异常'.split()
REVIEW_WRITE='id revision replay status rating_version'
REVIEW_PAGE='target.id target.kind target.campus target.name target.branchHint summary.count summary.average summary.distribution summary.sample items.id items.stars next mine rating_version'
RATINGS={
    **{kind.upper()+'-'+key:(method,'/v2/reviews/'+kind+'/{'+kind+'Id}',fields)
       for kind in ('place','offer') for key,method,fields in (
           ('REVIEWS','GET',REVIEW_PAGE),('RATE','PUT',REVIEW_WRITE),('WITHDRAW','DELETE',REVIEW_WRITE))},
    **{'REVIEW-'+op.upper():('POST','/v2/reviews/{reviewId}/'+op,REVIEW_WRITE)
       for op in ('report','appeal','decide')},
    'REVIEW-MINE':('GET','/v2/reviews/mine','campus items.id items.target.kind items.target.id items.mine items.canEdit next rating_version'),
    'REVIEW-QUEUE':('GET','/v2/reviews/queue','campus items.id items.target.kind items.target.id items.actions items.reason next rating_version'),
}
# Samples are excerpts showing the changed behavior, not schemas for all valid responses.
EXCERPTS={
    **RATINGS,
    'REVIEW-REPORTS':('GET','/v2/admin/review-reports','items nextCursor'),
    'REGISTER':('POST','/v1/register','role scopes expires revision'),
    'LOGIN':('POST','/v1/login','role scopes expires revision'),
    'LOGOUT':('POST','/v1/logout','ok'),
    'ME':('GET','/v2/me','revision profile favorites blocked history meals'),
    **{'LEGACY-'+method:(method,'/v1/data/{user}','error') for method in ('GET','PUT','DELETE')},
    'GROUPS':('GET','/v2/groups','campus items.id items.revision changes.groupId changes.mine changes.canWithdraw changes.unread unread'),
    'GROUP-CREATE':('POST','/v2/groups','group.id group.revision group.joined group.founder group.members replay'),
    **{'GROUP-'+verb.upper():('POST','/v2/groups/{id}/'+verb,'group.id group.revision group.joined group.founder group.members replay')
       for verb in ('join','leave')},
    'GROUP-SUBMIT':('POST','/v1/changes','id requestId traceId groupId groupName result'),
    'CHANGE-WITHDRAW':('POST','/v1/changes/{id}/withdraw','id result canWithdraw unread'),
    'CHANGE-READ':('POST','/v1/changes/{id}/read','id result canWithdraw unread'),
    'CHANGES':('GET','/v1/changes','items.mine items.result items.canReview items.canWithdraw items.unread'),
    'DETAIL':('GET','/v1/changes/{id}','id traceId requestId old.price item.price result'),
    'DECIDE':('POST','/v1/changes/{id}/review','id requestId traceId result conflictReason old.priceCents item.priceCents '
              'current.revision current.priceCents current.status current.checked current.period current.id'),
    'PRICE':('POST','/v1/changes','item.price item.priceCents ingredients.mode'),
    'WITHDRAW':('POST','/v2/media-changes/{id}/withdraw','state withdrawal withdrawn explanation'),
    'SELECT':('POST','/v2/selection','items.shortReason items.budgetGapCents items.factors requestVersion explanationVersion '
              'feedbackSuggestion.action feedbackSuggestion.mealId feedbackSuggestion.sources feedbackSuggestion.threshold '
              'feedbackSuggestion.config_version feedbackSuggestion.campus effective.lessOilSources effective.avoidedMealSources'),
    'PREVIEW':('POST','/v2/preview','base before after next message'),
    'FEEDBACK':('POST','/v2/me/feedback','resource requestId revision replay result.mealId result.action result.rating result.note'),
    'TRIAL':('POST','/v2/selection','trials.addedCount trials.deltaCents suggestion.priceOverCents'),
    'INSPECT':('POST','/v2/selection/inspect','items.matches items.matchReason items.budgetGapCents'),
    'MEALS':('POST','/v2/me/meals','result.id revision replay'),
    'RECEIPT':('GET','/v2/me/requests/{requestId}','liveMealId revision currentRevision'),
}


# US31. Keep the historical proposal IDs, but test actual service routes and minimum samples.
ADMIN={
    'SESSION':('GET','session','permissions expires authRevision role scopes'),
    'USERS':('GET','users','items nextCursor total'),
    'ACCESS':('POST','users/{uid}/access','revision revokedSessions traceId'),
    'SUMMARY':('GET','summary','campus day period total verified missingImages pending asOf heat'),
    'HEAT':('GET','summary','heat.items.views24h heat.items.consentedToday heat.threshold heat.updatedAt'),
    'QUEUE':('GET','changes','items nextCursor total'),
    'QUEUE-ONE':('GET','changes/{id}','mine canReview old.price item.price current.price'),
    'VENUES':('GET','venues','campus items nextCursor total catalog_version'),
    'VENUE-PREVIEW':('POST','venue-changes/preview','preview diff affectedOffers requiresVerification withdrawMedia'),
    'VENUE-CHANGE':('POST','venue-changes','id state base affectedOffers traceId'),
    'VENUE-REVIEW':('POST','venue-changes/{id}/review','state catalog_version media_version traceId'),
    'ADMIN-SOLD':('POST','/v1/changes','result'),
    'ADMIN-MEDIA':('GET','media','items.actions items.base items.assetRevision items.applicationState items.state media_version total nextCursor'),
    'ADMIN-ACTION':('POST','media/{id}/actions','state media_version assetRevision traceId'),
    'EFFECTIVE':('GET','config','campus config_version starts ends editable values.defaultBudget'),
    'DRAFTS':('GET','config/drafts','items total nextCursor config_version campus'),
    'DRAFT-ONE':('GET','config/drafts/{id}','state diff base revision canReview stale'),
    'CONFIG-PREVIEW':('POST','config/preview','base campus warnings diff.field diff.before diff.after diff.unit'),
    'CONFIG-SAVE':('POST','config/drafts','id revision state base traceId'),
    'CONFIG-CANCEL':('POST','config/drafts/{id}/withdraw','state revision traceId'),
    'CONFIG-REVIEW':('POST','config/drafts/{id}/review','state config_version effectiveVersion traceId'),
    'CONFIG-HISTORY':('GET','config/history','items.canRestore items.config_version total nextCursor config_version'),
    'REVIEW-REPORTS':('GET','review-reports','items.reviewId items.category items.traceId items.count items.status items.decisions total nextCursor rating_version'),
    'AUDIT':('GET','audit','items nextCursor total'),
    'REVERT':('POST','audit/{id}/revert','original state traceId'),
    'LINK':('POST','/v1/changes/{id}/review','result item.priceCents'),
}
EXCERPTS.update({k:(method,path if path.startswith('/') else '/v2/admin/'+path,keys)
                 for k,(method,path,keys) in ADMIN.items()})
ADMIN_SUITES={
    'test_admin_api.py':'SESSION USERS ACCESS SUMMARY HEAT QUEUE QUEUE-ONE AUDIT REVERT LINK',
    'test_admin_config.py':'EFFECTIVE DRAFTS DRAFT-ONE CONFIG-PREVIEW CONFIG-SAVE CONFIG-CANCEL CONFIG-REVIEW CONFIG-HISTORY',
    'test_admin_media.py':'ADMIN-MEDIA ADMIN-ACTION REVIEW-REPORTS',
    'test_admin_venues.py':'VENUES VENUE-PREVIEW VENUE-CHANGE VENUE-REVIEW',
    'test_supply.py':'ADMIN-SOLD',
}


def validate_admin(row,sample):
    key=row['编号']
    suite=next(name for name,keys in ADMIN_SUITES.items() if key in keys.split())
    require('US31' in row['故事'].split() and suite in row['测试命令'] and '提案' not in row['版本与兼容性'],
            f'{key} 缺 P1 服务测试入口或实际版本')
    if row['服务实测']=='PASS':
        require('P1-api.md' in row['实测证据'] and suite in row['实测证据'],f'{key} 缺服务专项证据')
    if row['路径'].startswith('/v2/admin/') and row['Web接入']!='lab 未放行':
        require('代理证据=' in row['实测证据'],f'{key} 管理路由开放须有单独代理证据')
    for case in ('超时','限流','服务异常'):
        if re.search(r'已实测|实测通过|已复测|已通过|已测|PASS',row[case]):
            require(case+'=' in row['实测证据'],f'{key} 需单独记录故障注入')
    if row['方法']=='POST' and row['路径'].startswith('/v2/admin/') and not key.endswith('-PREVIEW'):
        require(all(k in row['参数类型与单位'] for k in ('requestId','base','reason')) and
                identifier(sample.get('traceId')) and 'traceId' in row['幂等及重试'],f'{key} 缺写入、修订或跟踪')
    if key=='HEAT':
        heat=sample['heat']
        require(isinstance(heat,dict) and version(heat['threshold']) and heat['threshold']>=5
                and isinstance(heat['items'],list) and heat['items'],'缺有效热度阈值或窗口样例')
        for item in heat['items']:
            require(isinstance(item,dict) and {'views24h','consentedToday'}<=item.keys(),'窗口样本字段不全')
            require(all(v is None or (version(v) and v>=heat['threshold'])
                        for v in (item['views24h'],item['consentedToday'])),'热度小样本必须隐藏')
    if key=='DRAFT-ONE':
        require(version(sample['base']) and sample['base']>0 and version(sample['revision'])
                and sample['revision']==1 and sample['state']=='pending','待审草稿区分策略基准和草稿修订')
    if key=='REVIEW-REPORTS':
        require(not re.search(r'"(?:stars|comment|actor|reason|mealId|appeal|author)"\s*:',row['返回样例'],re.I),
                '管理举报清单不能回显评价、申诉、操作者或私密记录')


def require(ok,message):
    if not ok:
        raise ValueError(message)


def read():
    with TABLE.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream)
        require(reader.fieldnames==COLUMNS,'表头与接口交接要求不符')
        return list(reader)


def version(value):
    return type(value) is int and value>=0


def validate_feedback_example(key,sample):
    # The table illustrates a *pending* suggestion, a read-only trial and an
    # explicitly confirmed single-meal change. Other legal replies are in the API guide.
    if key=='SELECT':
        suggestion=sample['feedbackSuggestion']
        effective=sample['effective']
        require(isinstance(suggestion,dict) and isinstance(effective,dict),'SELECT 建议与有效条件必须是对象')
        sources=suggestion['sources']
        require(isinstance(sources,list) and all(isinstance(i,str) and i for i in sources)
                and len(set(sources))==len(sources) and suggestion['mealId'] in sources
                and version(suggestion['threshold']) and 2<=suggestion['threshold']<=len(sources)
                and suggestion['action']=='以后少油' and effective['lessOilSources']==[],
                'SELECT 须示范不同来源产生待确认建议，不能提前生效')
        require(version(suggestion['config_version']) and suggestion['config_version']==sample.get('config_version')
                and version(sample.get('config_version')) and isinstance(suggestion['campus'],str) and suggestion['campus']
                and suggestion['campus']==sample.get('campus'),'SELECT 建议与当前校区配置不符')
        avoided=effective['avoidedMealSources']
        require(isinstance(avoided,list) and all(isinstance(r,dict) and r.get('offer') and r.get('mealId')
                and r['mealId']!=suggestion['mealId'] for r in avoided),'SELECT 不得覆盖只避开一道的来源')
    elif key=='PREVIEW':
        pins=('schema_version','catalog_version','media_version','config_version')
        scope=('campus','day','period')
        require(version(sample['base']) and all(version(sample.get(k)) for k in pins)
                and all(isinstance(sample.get(k),str) and sample[k] for k in scope),
                'PREVIEW 缺个人版本、餐境或版本')
        blocks=[sample['before'],sample['after']]
        if sample['next'] is not None:
            blocks.append(sample['next'])
        for block in blocks:
            require(isinstance(block,dict) and all(version(block.get(k)) for k in pins)
                    and all(block.get(k)==sample[k] for k in pins+scope),
                    'PREVIEW 不可混用餐次、校区或版本')
    elif key=='FEEDBACK':
        result=sample['result']
        require(isinstance(result,dict) and sample['resource']=='feedback' and type(sample['replay']) is bool
                and version(sample['revision']) and sample['revision']>0
                and isinstance(sample['requestId'],str) and re.fullmatch('[A-Za-z0-9_-]{16,64}',sample['requestId'])
                and isinstance(result['mealId'],str) and result['mealId'] and result['action']=='以后少油',
                'FEEDBACK 需本人单餐确认回执示例')


RECOVERY={'REGISTER','LOGIN','LOGOUT','ME','LEGACY-GET','LEGACY-PUT','LEGACY-DELETE'}
MAINTENANCE={'GROUPS','GROUP-CREATE','GROUP-JOIN','GROUP-LEAVE','GROUP-SUBMIT',
             'CHANGE-WITHDRAW','CHANGE-READ','CHANGES','DETAIL','DECIDE'}
PRIVATE=(RECOVERY|MAINTENANCE)-{'LOGIN','LOGOUT','CHANGES','DETAIL','DECIDE'}


def identifier(value):
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',value)


def validate_handoff(row,sample):
    key=row['编号']
    story,test,evidence=(('US09','test_account_recovery.py','account-recovery.md') if key in RECOVERY
                         else ('US05','test_maintenance_groups.py','web-api.md'))
    require(story in row['故事'].split() and any(url.endswith('/'+str(int(story[2:]))) for url in row['Issue'].split())
            and test in row['测试命令'] and (row['服务实测']!='PASS' or evidence in row['实测证据']),
            f'{key} 缺对应故事、任务、专项或证据')
    require(key not in PRIVATE or row['Web接入']=='禁止代理',f'{key} 本人操作不可交给管理端')
    if key in ('REGISTER','LOGIN','ME'):
        require(version(sample['revision']),f'{key} 个人版本无效')
    if key in ('REGISTER','LOGIN'):
        require(version(sample['expires']) and sample['expires']>0 and
                (sample['role'],sample['scopes'])==(('student',[]) if key=='REGISTER' else ('maintainer',['粤海'])),
                f'{key} 会话期限或示例权限错误')
    if key=='LOGOUT':
        require(sample['ok'] is True,'LOGOUT 应说明单会话退出示例')
    if key.startswith('LEGACY-'):
        require(sample=={'error':'upgrade_required'} and '410' in row['错误码'],f'{key} 禁止恢复旧备份')
    if key=='GROUPS' or key in ('GROUP-CREATE','GROUP-JOIN','GROUP-LEAVE'):
        if key=='GROUPS':
            require(all(isinstance(sample[k],list) and len(sample[k])==1 for k in ('changes','items')),
                    'GROUPS 组卡和进度须各有一条示例')
        card=sample['items'][0] if key=='GROUPS' else sample['group']
        require(set(card)=={'id','campus','name','revision','members','founder','joined'} and
                identifier(card['id']) and version(card['revision']) and card['revision']>=1 and
                version(card['members']) and type(card['founder']) is bool and type(card['joined']) is bool,
                f'{key} 仅可给组卡和人数，不能返回成员名单')
        if key=='GROUPS':
            activity=sample['changes'][0]
            require(len(sample['changes'])==len(sample['items'])==1 and
                    not activity.keys()-set('id campus period checked name place stall groupId groupName operation result at reviewed mine canWithdraw unread'.split())
                    and activity['groupId']==card['id'] and sample['campus']==card['campus']
                    and all(activity[k] is False for k in ('mine','canWithdraw','unread'))
                    and version(sample['unread']) and sample['unread']==0,
                    'GROUPS 组员进度不得带证据、审核意见、私有状态或身份')
        else:
            expected={'GROUP-CREATE':(1,1,True,True),'GROUP-JOIN':(2,2,True,False),'GROUP-LEAVE':(3,1,False,False)}
            require(sample['replay'] is False and
                    tuple(card[k] for k in ('revision','members','joined','founder'))==expected[key],
                    f'{key} 示例应反映一次建组、入组或退出')
    if key in ('DETAIL','DECIDE','GROUP-SUBMIT'):
        require(identifier(sample['id']) and sample['id']==sample['requestId']==sample['traceId'],
                f'{key} 应按同一申请号查证')
    if key=='GROUP-SUBMIT':
        require(identifier(sample['groupId']) and sample['result']=='待审核','GROUP-SUBMIT 须保留组号，提交不直接发布')
    if key=='CHANGES':
        require(isinstance(sample['items'],list) and len(sample['items'])==2 and
                all(isinstance(item,dict) for item in sample['items']),'CHANGES 须分列本人和异人示例')
        item,peer=sample['items']
        require(item['mine'] is True and item['canReview'] is False and item['canWithdraw'] is True
                and item['unread'] is False and item['result']=='待审核','CHANGES 本人待核不可自审')
        require(peer.get('mine') is False and peer.get('canReview') is True and peer.get('canWithdraw') is False
                and peer.get('unread') is False and peer.get('result')=='待审核','CHANGES 审核者不能代为撤回')
    if key in ('CHANGE-READ','CHANGE-WITHDRAW'):
        require(sample['unread'] is sample['canWithdraw'] is False and identifier(sample['id']) and
                sample['result']==('已驳回' if key=='CHANGE-READ' else '已撤回'),f'{key} 终态不可再撤回')
    if key=='DECIDE':
        current=sample['current']
        require(sample['result']=='版本冲突' and sample['conflictReason']=='changed' and current['status']=='供应'
                and identifier(current['id']) and version(current['revision']) and current['revision']>0
                and (sample['old']['priceCents'],sample['item']['priceCents'],current['priceCents'])==(1000,1100,1400),
                'DECIDE 同餐价格竞争示例须区分原值、申请值与审核时快照')


def validate_rating(row,sample):
    key=row['编号']
    offer=key.startswith('OFFER-') or key=='REVIEW-MINE'
    place=key.startswith('PLACE-')
    pairs=[('US25','59')] if place else [('US26','60')] if offer else [('US25','59'),('US26','60')]
    suite='test_reviews.py' if place else 'test_offer_reviews.py' if offer else 'test*reviews.py'
    require(all(story in row['故事'].split() and any(url.endswith('/'+issue) for url in row['Issue'].split())
                for story,issue in pairs) and suite in row['测试命令'],f'{key} 缺对应故事、Issue 或评价专项')
    if row['服务实测']=='PASS':
        source='development-place-reviews.md' if place else 'development-offer-reviews.md'
        require(source in row['实测证据'] and 'reviews-api.md' in row['实测证据'],f'{key} 缺独立评价证据')
    if key not in ('PLACE-REVIEWS','OFFER-REVIEWS','REVIEW-QUEUE','REVIEW-DECIDE'):
        require(row['Web接入']=='禁止代理',f'{key} 不得代学生操作或读取本人记录')
    require(not re.search(r'"(?:mealId|uid|actor|owner|author|reviewer|user|feedback|profile|order)"\s*:',
                          row['返回样例'],re.I),f'{key} 不得展示身份或私密来源')
    require(version(sample['rating_version']) and sample['rating_version']>0,f'{key} 评分版本无效')
    fields=row['参数类型与单位']
    if row['方法']!='GET':
        require('requestId' in fields and 'baseRevision' in fields and
                (row['方法']!='POST' or 'reason' in fields),f'{key} 写入参数不完整')
        status={'REVIEW-APPEAL':'appealed','REVIEW-DECIDE':'hidden'}.get(key,
                   'withdrawn' if key.endswith('-WITHDRAW') else 'visible')
        require(identifier(sample['id']) and version(sample['revision']) and sample['revision']>0
                and type(sample['replay']) is bool and sample['status']==status,f'{key} 回执状态或修订错误')
        return
    require('cursor' in fields and isinstance(sample['next'],str) and type(sample['items']) is list
            and sample['items'] and all(type(i) is dict and identifier(i.get('id')) for i in sample['items']),
            f'{key} 需有效分页与合成条目')
    item=sample['items'][0]
    if key in ('REVIEW-QUEUE','REVIEW-MINE'):
        require('campus' in fields and identifier(item['target']['id']) and item['target']['kind'] in ('place','offer')
                and item['target'].get('campus')==sample['campus'],f'{key} 校区或目标不匹配')
        if key=='REVIEW-MINE':
            require(item['mine'] is True and type(item['canEdit']) is bool,f'{key} 只列本人')
        else:
            require(item['actions']==['dismiss','hide'] and item['reason']=='隐私',f'{key} 应为待处理隐私举报')
        return
    target=sample['target']
    require(identifier(target['id']) and target['kind']==('offer' if offer else 'place') and
            (not offer or (identifier(target.get('placeId')) and all(k in target for k in ('place','stall','windowId','spec')))),
            f'{key} 对象类型或分店定位不符')
    summary=sample['summary']
    require(sample['mine'] is None and summary['sample']=='充足' and summary['count']==5
            and summary['distribution']==[0,1,0,2,2] and summary['average']==4.0
            and all(type(x['stars']) is int and 1<=x['stars']<=5 for x in sample['items']),
            f'{key} 游客示例与五人实际分布不符')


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
    if key in RECOVERY|MAINTENANCE:
        validate_handoff(row,sample)
    if key in RATINGS:
        validate_rating(row,sample)
    if key in ('SELECT','FEEDBACK','PREVIEW'):
        require('US04' in row['故事'].split() and any(url.endswith('/4') for url in row['Issue'].split()),
                f'{key} 缺 US04 或原反馈 Issue')
        require('test_feedback_scope.py' in row['测试命令'] and
                (row['服务实测']!='PASS' or 'feedback-api.md' in row['实测证据']),f'{key} 缺反馈专项或独立证据')
        require(row['Web接入']=='禁止代理',f'{key} 本人反馈和建议不开放管理代理')
        validate_feedback_example(key,sample)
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
        if key in ADMIN:
            validate_admin(row,sample)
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
        if row['路径'] in ('/v2/me','/v2/preview') or row['路径'].startswith('/v2/me/'):
            require(row['Web接入']=='禁止代理',f'{key} 管理端不得访问私人资源')
        for lane in ('服务实测','Web模拟','跨端实测'):
            require(row[lane] in ('PASS','FAIL','BLOCKED','NOT_RUN'),f'{key} {lane} 不得以外部暂缓跳过本期')
            if row[lane]!='NOT_RUN':
                require(lane+'=' in row['实测证据'],f'{key} 缺独立 {lane} 证据')
        if row['接口状态']=='已验证':
            require(row['服务实测']=='PASS',f'{key} 缺服务证据')
            require(not any(re.search('待测|未测|待验|未验|NOT_RUN|BLOCKED|FAIL',row[s]) for s in SCENARIOS),
                    f'{key} 七类条件仍有未验证项')
            require(all(re.search('已测|已复测|已通过|实测通过|PASS',row[s])
                        and not re.search('待联调|待复测|未覆盖|未执行|需复验|未通过',row[s]) for s in SCENARIOS),
                    f'{key} 七类条件须分别明确实测结论')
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
