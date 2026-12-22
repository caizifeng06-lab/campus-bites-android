"""Synchronize four course appendices without replacing the authors' original pages.

Run with bundled document Python. prepare renders candidates outside the repo.
After checking PNGs, apply the exact reviewed files. check is read-only.
"""
import argparse
import csv
from contextlib import closing
from copy import copy
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from xml.sax.saxutils import escape
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
COURSE=ROOT/'docs/course'
BATCHES=ROOT/'docs/delivery/batches.json'
XML='word/document.xml'
START=b'<!--campus-batches '
END=b'<!--campus-end-->'
PAGES={1:18,3:15,5:9,7:11}
HEADINGS={1:'食间项目 用户故事',3:'食间 产品功能设计文档',5:'食间 系统设计与实现',7:'软件测试用例'}
ROLES={1:'用户故事进展',3:'产品操作复核',5:'系统实现进展',7:'隔离测试记录'}


def require(condition,message):
    if not condition:
        raise ValueError(message)


def documents():
    files={}
    for n in ROLES:
        doc,=COURSE.glob(f'{n}.食间-*.docx')
        files[n]=doc
    return files


def validate(rows):
    ids=set()
    require(isinstance(rows,list) and rows,'缺开发和验收记录')
    for r in rows:
        require(isinstance(r,dict) and all(isinstance(r.get(k),str) and r[k].strip()
                for k in 'id date title head changes tests observed pending evidence'.split()),'批次字段不完整')
        key=r['id']
        require(re.fullmatch(r'(?:D\d{2,}|P[012]/R\d{2,})',key) and key not in ids,'批次号重复或错误')
        ids.add(key)
        date.fromisoformat(r['date'])
        require(re.fullmatch('[a-f0-9]{7,40}',r['head']),f'{key} 提交号不符合要求')
        require(isinstance(r.get('stories'),list) and r['stories'] and
                all(s in {f'US{i:02}' for i in range(1,33)} for s in r['stories']),f'{key} 故事编号错误')
        require(isinstance(r.get('issues'),list) and all(type(i) is int and i>0 for i in r['issues']),
                f'{key} Issue 编号错误')
        require(not re.search(r'[A-Za-z]:[\\/]|/Users/|/home/|PRIVATE KEY|gh[pousr]_\w{30,}|github_pat_',
                              json.dumps(r,ensure_ascii=False)),f'{key} 记录须先脱敏')
    return rows


def history():
    return validate(json.loads(BATCHES.read_text(encoding='utf-8-sig')))


def digest(data):
    return sha256(data).hexdigest()


def original(raw):
    if START not in raw and END not in raw:
        return raw
    require(raw.count(START)==raw.count(END)==1,'附页标记不完整')
    before,fragment=raw.split(START)
    code,rest=fragment.split(b'-->',1)
    body,after=rest.split(END)
    require(code==digest(body).encode(),'附页已被单独修改，先人工对照保留改动')
    return before+after


def rewrite(data,body):
    with ZipFile(BytesIO(data)) as doc:
        raw=doc.read(XML)
        base=original(raw)
        require(base.count(b'<w:sectPr>')==1,'课程稿分节已变化，请重新检查')
        old=set(re.findall(rb'<!--batch:([^>]+)-->',raw))
        new=set(re.findall(rb'<!--batch:([^>]+)-->',body))
        require(old<=new,'不可移除已有批次')
        fragment=START+digest(body).encode()+b'-->'+body+END
        updated=base.replace(b'<w:sectPr>',fragment+b'<w:sectPr>')
        if raw==updated:
            return data
        out=BytesIO()
        with ZipFile(out,'w') as result:
            for entry in doc.infolist():
                result.writestr(copy(entry),updated if entry.filename==XML else doc.read(entry))
        return out.getvalue()


def paragraph(text,role='body'):
    # Preserve the appendix typography. The main document, headers and footers belong to the supplied original.
    size,color,bold,spacing,before,after={
        'title':(36,'1A3049',1,530,0,120),
        'meta':(20,'4E6276',0,320,0,70),
        'body':(22,'1A3049',0,360,0,70),
        'label':(25,'AF351E',1,400,125,45),
    }[role]
    return (f'<w:p><w:pPr><w:keepNext w:val="{bold}"/><w:keepLines w:val="0"/>'
            f'<w:pageBreakBefore w:val="{int(role=="title")}"/><w:widowControl/>'
            f'<w:spacing w:line="{spacing}" w:lineRule="exact" w:before="{before}" w:after="{after}"/>'
            '<w:ind w:left="0" w:firstLine="0"/><w:jc w:val="left"/></w:pPr><w:r><w:rPr>'
            '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="微软雅黑"/>'
            f'<w:b w:val="{bold}"/><w:color w:val="{color}"/><w:sz w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(" ".join(text.split()))}</w:t></w:r></w:p>')


def appendix(number,rows):
    prose=(COURSE/'用户故事与验收.md').read_text(encoding='utf8')
    stories=dict(re.findall(r'^## (US\d{2})　(.*?)(?=^<a id=|\Z)',prose,re.M|re.S))
    chunks=[]
    for r in rows:
        key=r['id']
        dev=key.startswith('D')
        lead='开发批次，不计入正式验收轮次。' if dev else '验收轮次，逐项结论见本轮证据。'
        topics='、'.join(r['stories'])
        ranges='，'.join(f'{us}-01 至 {us}-04' for us in r['stories'])
        issues='  '.join('#'+str(i) for i in r['issues']) or '未关联新问题'
        parts=[f'<!--batch:{key}-->',paragraph(f"{ROLES[number]}    {key}",'title'),
               paragraph(f"{r['date']} · {topics} · 代码提交 {r['head']} · 关联问题 {issues}",'meta'),
               paragraph(r['title'],'label'),paragraph(r['changes'])]
        refs=[]
        for us in r['stories']:
            block=stories[us]
            summary=block.splitlines()[0]
            if number==1:
                line=re.search(r'^\*\*预期效果\*\*　(.+)',block,re.M)[1]
            elif number==3:
                line=''.join(re.findall(r'^\d+\. (.+)',block,re.M))
            elif number==5:
                line=re.search(r'^\*\*异常与恢复\*\*　(.+)',block,re.M)[1]
            else:
                line=re.search(r'^\*\*交付证据\*\*　(.+)',block,re.M)[1]
            refs.append(paragraph(f"{us}    {summary}。{line}"))
        if dev:
            parts.append(paragraph({1:'学生希望得到的结果',3:'对应操作路径',5:'异常处理与恢复要求',7:'故事要求的证据'}[number],'label'))
            parts.extend(refs)
        else:
            report=r['evidence'].removesuffix('.md')+'.csv'
            ranges=f'上述 {len(r["stories"])} 条用户故事，每条按编号核对 01 至 04 四项条件。逐项证据见 {report}'
        parts.extend([paragraph('已观察到的结果','label'),paragraph(r['observed']),
                      paragraph('测试范围','label'),paragraph(r['tests']),
                      paragraph('尚需复核','label'),paragraph(r['pending']),
                      paragraph('复核依据','label'),paragraph('对应《逐项验收》中的 '+ranges+'。'),
                      paragraph(lead+'现场核价、真人试用、外部服务实测与正式发布单列。','meta'),
                      paragraph('证据    '+r['evidence'],'meta')])
        chunks.extend(parts)
    return ''.join(chunks).encode()


def verify_page(n,i,value):
    compact=' '.join(value.split())
    if n==7 and i==0:
        require(compact.startswith('食间软件测试用例 ') and '第 1 页' not in compact,'测试封面有变化')
    else:
        number=f'第 {i+1} 页' if n==7 else str(i+1)
        require(compact.startswith(f'{HEADINGS[n]} {number} '),f'{n} 号文档第 {i+1} 页页眉或页码异常')
    if n==1 and 2<=i<PAGES[n]:
        ids=re.findall(r'【(US\d+)】',value)
        require(ids==[f'US{i*2-3:02}',f'US{i*2-2:02}'],f'第 {i+1} 页故事顺序或数量有变化')


def pdf_check(path,n,rows,reference=None):
    import pypdfium2 as pdf
    from PIL import ImageChops
    base=PAGES[n]
    with pdf.PdfDocument(str(path)) as new:
        require(len(new)>=base+len(rows),f'{path.name} 新附页缺失')
        pages=[]
        for i in range(len(new)):
            with closing(new[i]) as page:
                with closing(page.get_textpage()) as text:
                    value=text.get_text_bounded()
            verify_page(n,i,value)
            pages.append(''.join(value.split()))
        appendix=''.join(pages[base:])
        for r in rows:
            for f in ('id','head','title','changes','observed','tests','pending','evidence'):
                require(''.join(r[f].split()) in appendix,f"{n} 号文档 {r['id']} 缺 {f}")
        if reference:
            with pdf.PdfDocument(str(reference)) as prior:
                for i in range(base):
                    with closing(prior[i]) as first, closing(new[i]) as second:
                        require(first.get_size()==second.get_size(),'原页面尺寸变化')
                        # The 2.1 footer uses the page number only. Even footer pixels must agree.
                        diff=ImageChops.difference(first.render(scale=1.5).to_pil(),second.render(scale=1.5).to_pil()).getbbox()
                        require(not diff,
                                f'{n} 号稿第 {i+1} 页原排版有变化 {diff}')
        return len(new)


def preserve_original_pages(reference,candidate,n):
    """Keep the original 2.1 PDF pages, including its links and embedded fonts."""
    import pypdfium2 as pdf
    from pypdf import PdfWriter
    count=PAGES[n]
    with pdf.PdfDocument(str(reference)) as prior, pdf.PdfDocument(str(candidate)) as new:
        require(len(prior)>=count and len(new)>count,'原件或附页数不符')
        for i in range(count):
            with closing(prior[i]) as a,closing(new[i]) as b:
                require(a.get_size()==b.get_size(),'原页面尺寸变化')
                with closing(a.get_textpage()) as left,closing(b.get_textpage()) as right:
                    require(left.get_text_bounded()==right.get_text_bounded()
                            and left.count_chars()==right.count_chars(),f'{n} 号稿第 {i+1} 页正文变动')
                    # Writer moves the old final page by one screen pixel when a page follows it.
                    delta=max((abs(x-y) for k in range(left.count_chars())
                               for x,y in zip(left.get_charbox(k),right.get_charbox(k))),default=0)
                    require(delta <= (0.751 if i==count-1 else 0),f'第 {i+1} 页字符位置异常')
        end=len(new)
    result=PdfWriter(clone_from=str(reference))
    if len(result.pages)>count:
        del result.pages[count:]
    result.append(str(candidate),pages=(count,end),import_outline=False)
    out=BytesIO()
    result.write(out)
    result.close()
    candidate.write_bytes(out.getvalue())


def prepare(folder,renderer):
    rows=history()
    folder.mkdir(parents=True,exist_ok=False)
    for n,doc in documents().items():
        output=folder/doc.name
        pdf=doc.with_suffix('.pdf')
        xml=appendix(n,rows)
        candidate=rewrite(doc.read_bytes(),xml)
        output.write_bytes(candidate)
        # Child reads localized messages from Windows LibreOffice.
        env=dict(os.environ,PYTHONUTF8='0' if os.name=='nt' else '1')
        print(f'Rendering {n}',flush=True)
        image_dir=folder/str(n)
        subprocess.run([sys.executable,renderer,output,'--output_dir',image_dir,'--emit_pdf','--dpi','80'],
                       check=True,cwd=folder,env=env,timeout=240)
        new_pdf=output.with_suffix('.pdf')
        (image_dir/pdf.name).replace(new_pdf)
        preserve_original_pages(pdf,new_pdf,n)
    review(folder)


def review(folder):
    rows=history()
    files={}
    for n,doc in documents().items():
        candidate=(folder/doc.name).read_bytes()
        require(candidate==rewrite(doc.read_bytes(),appendix(n,rows)),f'{n} 号稿输入已变化')
        pdf=doc.with_suffix('.pdf')
        new_pdf=folder/pdf.name
        image_dir=folder/str(n)
        count=pdf_check(new_pdf,n,rows,pdf)
        require(len(list(image_dir.glob('page-*.png')))==count,'缺渲染图')
        # Identical DOCX on rerun: retain the exact PDF bytes if already current.
        if candidate==doc.read_bytes():
            pdf_check(pdf,n,rows)
            new_pdf.write_bytes(pdf.read_bytes())
        for current in (doc,pdf):
            files[current.name]=dict(source=digest(current.read_bytes()),candidate=digest((folder/current.name).read_bytes()))
        print(f'{n} 号稿 原 {PAGES[n]} 页，更新后 {count} 页',flush=True)
    manifest=dict(files=files,history=digest(BATCHES.read_bytes()))
    (folder/'review.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')


def apply(folder):
    manifest=json.loads((folder/'review.json').read_text(encoding='utf8'))
    require(manifest['history']==digest(BATCHES.read_bytes()),'批次记录有变化，请重新准备')
    rows=history()
    updates={}
    for n,doc in documents().items():
        original=doc.read_bytes()
        require(rewrite(original,appendix(n,rows))==(folder/doc.name).read_bytes(),'附页与记录不匹配')
        pdf_check((folder/doc.name).with_suffix('.pdf'),n,rows,doc.with_suffix('.pdf'))
        for current in (doc,doc.with_suffix('.pdf')):
            hashes=manifest['files'][current.name]
            before=current.read_bytes()
            candidate=(folder/current.name).read_bytes()
            require(digest(before)==hashes['source'] and digest(candidate)==hashes['candidate'],
                    f'{current.name} 已变更，禁止覆盖')
            if before!=candidate:
                updates[current]=(before,candidate)
    saved={}
    try:
        for path,(old,data) in updates.items():
            require(path.read_bytes()==old,f'{path.name} 出现并行改动')
            saved[path]=old
            path.write_bytes(data)
        check()
    except BaseException:
        for path,data in saved.items():
            path.write_bytes(data)
        raise


def course_tables():
    tables=[]
    for name in ('用户故事登记','开发顺序','需求追踪'):
        with (COURSE/'forms'/(name+'.csv')).open(encoding='utf-8-sig',newline='') as stream:
            tables.append(list(csv.DictReader(stream)))
    return tables


def verify_tables(stories,order,links):
    expected=[f'US{i:02}' for i in range(1,33)]
    require([r['故事编号'] for r in links]==expected,'需求追踪必须按故事编号排序')
    require(sorted(s['编号'] for s in stories)==expected and len(order)==32,'缺故事或排期')
    for ix,(s,job) in enumerate(zip(stories,order,strict=True),1):
        key=s['编号']
        num=int(key[2:])
        link=links[num-1]
        require(job['开发顺序']==str(ix) and job['故事编号']==key
                and job['优先级']==s['优先级'],'登记与开发顺序不一致')
        require(link['用户任务']==s['标题']==job['标题']
                and job['1号稿页码']==link['1号稿页码']==str(3+(num-1)//2)
                and job['验收条件起止']==link['验收条件']==f'{key}-01 至 {key}-04',
                f'{key} 需求追踪与正文页码不符')


def check():
    verify_tables(*course_tables())
    rows=history()
    for n,doc in documents().items():
        content=doc.read_bytes()
        require(rewrite(content,appendix(n,rows))==content,f'{n} 号稿需同步')
        total=pdf_check(doc.with_suffix('.pdf'),n,rows)
        print(f'{n} 号稿 {len(rows)} 条开发或验收记录，共 {total} 页')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('check')
    render=commands.add_parser('prepare')
    render.add_argument('folder',type=Path)
    render.add_argument('--renderer',type=Path,required=True)
    commands.add_parser('apply').add_argument('folder',type=Path)
    args=parser.parse_args()
    if args.command=='check':
        check()
    else:
        folder=args.folder.resolve()
        require(folder!=ROOT and ROOT not in folder.parents,'渲染目录放在工作树外')
        if args.command=='prepare':
            prepare(folder,args.renderer.resolve())
        else:
            apply(folder)


if __name__=='__main__':
    main()
