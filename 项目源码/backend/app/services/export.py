"""Export an immutable saved revision to genuine OOXML or UTF-8 Markdown."""
from io import BytesIO
from math import ceil
from app.core.errors import AppError

GROUPS=[('decisions','已确定结论'),('open_questions','待确认议题'),('action_items','行动项')]

def fact(value):
    return value['value'] if value['status']=='specified' else '未提及' if value['status']=='not_mentioned' else '待确认'

def deadline(item):
    raw = fact(item['deadline'])
    resolved = item.get('deadline_resolution')
    if not resolved:
        return raw
    shown = resolved.get('value') or raw
    return shown + '（原始表达：' + resolved.get('original', raw) + '；' + resolved['note'] + '；基准：' + str(resolved.get('basis') or '未记录') + '）'


def mark(item):
    origin = '人工编辑或补充；引用仅为原提取依据，不证明补充内容' if item.get('edited') else '模型提取'
    review = '已核对（'+str(item.get('reviewed_at') or '时间未记录')+'）' if item.get('reviewed') else '待核查'
    return origin + '，' + review

def metadata(rev):
    return [('会议主题',rev.title),('会议时间',rev.meeting_time or rev.meeting_date or '未记录'),('参会人',rev.participants or '未填写'),('保存版本',str(rev.number)),('修订保存时间',rev.created_at or '旧记录未记录')]

def missing(result):
    return [f'行动{i+1}「{a["content"]}」：'+ '、'.join(label+' '+fact(a[key]) for key,label in [('owner','负责人'),('deadline','截止时间')] if a[key]['status']!='specified') for i,a in enumerate(result['action_items']) if any(a[k]['status']!='specified' for k in ('owner','deadline'))]

def refs(item):
    return '\n'.join('依据：'+r['quote']+' ['+r['segment_id']+']' for r in item['source_refs']) or '无原文依据'

def render(rev,source,format,include_refs=True,include_missing=False):
    r=rev.result
    if format not in ('md','docx','xlsx'):
        raise AppError('请选择 Word、Excel 或 Markdown 格式。',422)
    if format=='md':
        lines=['# '+rev.title,'']+[f'{k}：{v}' for k,v in metadata(rev)[1:]]+['','## 会议摘要',r['summary']+'（'+mark(dict(edited=r.get('summary_edited'),reviewed=r.get('summary_reviewed'),reviewed_at=r.get('summary_reviewed_at')))+'）']
        for key,label in GROUPS:
            lines+=['','## '+label]
            if not r[key]:lines+=['无']
            for item in r[key]:
                lines+=['- '+item['content'].replace('\n','\n  '),'  - 来源：'+mark(item)]
                if key=='action_items':lines+=['  - 负责人：'+fact(item['owner'])+'；截止时间：'+deadline(item)]
                if include_refs:lines+=['  - '+refs(item).replace('\n','\n  - ')]
        if include_missing:lines+=['','## 缺失信息汇总']+['- '+v for v in (missing(r) or ['无缺失信息'])]
        return ('\n'.join(lines)+'\n').encode('utf-8'),'text/markdown; charset=utf-8'
    if format=='docx':
        from docx import Document
        from docx.shared import Cm, Pt, RGBColor
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        doc=Document();section=doc.sections[0]
        section.page_width=Cm(21);section.page_height=Cm(29.7)
        section.top_margin=section.bottom_margin=Cm(2)
        section.left_margin=section.right_margin=Cm(2)
        for name in ('Normal','Title','Heading 1','Heading 2'):
            style=doc.styles[name];style.font.name='Microsoft YaHei';style.font.color.rgb=RGBColor(25,62,45) if name.startswith('Heading') else RGBColor(0,0,0)
            style.element.get_or_add_rPr().append(OxmlElement('w:rFonts'))
            style.element.rPr.rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
        doc.styles['Normal'].font.size=Pt(10.5)
        doc.styles['Normal'].paragraph_format.space_after=Pt(7)
        doc.add_paragraph(rev.title,'Title')
        for k,v in metadata(rev)[1:]:doc.add_paragraph(f'{k}：{v}')
        doc.add_heading('会议摘要',1);doc.add_paragraph(r['summary'])
        doc.add_paragraph(mark(dict(edited=r.get('summary_edited'),reviewed=r.get('summary_reviewed'),reviewed_at=r.get('summary_reviewed_at'))))
        for key,label in GROUPS:
            doc.add_heading(label+f'（{len(r[key])}）',1)
            if not r[key]:doc.add_paragraph('无')
            if key=='action_items' and r[key]:
                table=doc.add_table(rows=1,cols=4);table.style='Table Grid'
                for cell,text in zip(table.rows[0].cells,['任务内容','负责人','截止时间','内容来源']):cell.text=text
                repeat=OxmlElement('w:tblHeader');table.rows[0]._tr.get_or_add_trPr().append(repeat)
                for item in r[key]:
                    row=table.add_row()
                    for cell,text in zip(row.cells,[item['content'],fact(item['owner']),deadline(item),mark(item)]):cell.text=text
                if include_refs:
                    for i,item in enumerate(r[key]):doc.add_paragraph(f'行动{i+1} '+refs(item))
            else:
                for i,item in enumerate(r[key]):
                    doc.add_paragraph(f'{i+1}. '+item['content']);doc.add_paragraph(mark(item))
                    if include_refs:doc.add_paragraph(refs(item))
        if include_missing:
            doc.add_heading('缺失信息汇总',1)
            for line in missing(r) or ['无缺失信息']:doc.add_paragraph(line)
        footer=section.footer.paragraphs[0];footer.text='保存版本 '+str(rev.number)+' · 人工补充信息不等同于原文事实'
        out=BytesIO();doc.save(out)
        return out.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    book=Workbook();book.remove(book.active)
    def sheet(name,headers,rows,widths):
        ws=book.create_sheet(name);ws.append(headers)
        for row in rows:
            ws.append(row)
        if not rows:ws.append(['无']+['']*(len(headers)-1))
        ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
        ws.sheet_view.showGridLines=False
        for row in ws:
            height=1
            for cell in row:
                if isinstance(cell.value,str):cell.data_type='s'
                cell.alignment=Alignment(vertical='top',wrap_text=True)
                cell.font=Font(name='Microsoft YaHei',size=11)
                width=widths[cell.column-1]
                height=max(height,sum(max(1,ceil(len(line)*1.7/width)) for line in str(cell.value or '').split('\n')))
            ws.row_dimensions[row[0].row].height=min(409,max(30,height*17))
        for cell in ws[1]:
            cell.fill=PatternFill('solid',fgColor='193E2D');cell.font=Font(name='Microsoft YaHei',bold=True,color='FFFFFF',size=11)
        for i,width in enumerate(widths,1):ws.column_dimensions[get_column_letter(i)].width=width
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A4;ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
        ws.print_title_rows='1:1'
    sheet('会议摘要',['项目','内容'],metadata(rev)+[('会议摘要',r['summary']),('摘要来源与核查',mark(dict(edited=r.get('summary_edited'),reviewed=r.get('summary_reviewed'),reviewed_at=r.get('summary_reviewed_at'))))],[24,100])
    for key,label in GROUPS:
        action=key=='action_items'
        headers=['编号','任务内容' if action else '内容']+(['负责人','截止时间'] if action else [])+['内容来源']
        widths=[9,65]+([22,22] if action else [])+[45]
        rows=[[i+1,item['content']]+([fact(item['owner']),deadline(item)] if action else [])+[mark(item)] for i,item in enumerate(r[key])]
        sheet(label,headers,rows,widths)
    if include_refs:
        sheet('原文依据',['类别','编号','原文片段','片段标识','核查提示'],[[label,i+1,ref['quote'],ref['segment_id'],mark(item)] for key,label in GROUPS for i,item in enumerate(r[key]) for ref in item['source_refs']],[18,9,85,48,45])
    if include_missing:sheet('缺失信息汇总',['待补充信息'],[[v] for v in missing(r)] or [['无缺失信息']],[110])
    out=BytesIO();book.save(out)
    return out.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
