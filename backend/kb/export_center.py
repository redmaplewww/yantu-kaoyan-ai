"""零依赖原生 .docx (Word OOXML) 与 A4 宣纸排版可打印 HTML 导出中心。"""
from __future__ import annotations

import html
import io
import zipfile
from xml.sax.saxutils import escape as xml_escape

_CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def _w_para(text: str, *, bold: bool = False, size_half_pt: int = 22, color: str = "222222",
            space_after: int = 120, page_break_before: bool = False) -> str:
    safe = xml_escape(str(text or ""))
    ppr_parts: list[str] = [f'<w:spacing w:after="{space_after}"/>']
    if page_break_before:
        ppr_parts.append("<w:pageBreakBefore/>")
    rpr_parts: list[str] = [
        '<w:rFonts w:ascii="Georgia" w:hAnsi="Georgia" w:eastAsia="Microsoft YaHei"/>',
        f'<w:color w:val="{color}"/>',
        f'<w:sz w:val="{size_half_pt}"/>',
        f'<w:szCs w:val="{size_half_pt}"/>',
    ]
    if bold:
        rpr_parts.append("<w:b/>")
    return (
        f'<w:p><w:pPr>{"".join(ppr_parts)}</w:pPr>'
        f'<w:r><w:rPr>{"".join(rpr_parts)}</w:rPr>'
        f'<w:t xml:space="preserve">{safe}</w:t></w:r></w:p>'
    )


def build_docx_bytes(title: str, subtitle: str, sections: list[dict]) -> bytes:
    """用 Python 标准库 zipfile 生成合法 Word OOXML (.docx) 字节流。

    每个 section 结构：{"heading": str, "lines": list[str], "page_break": bool (可选)}。
    """
    body_parts: list[str] = [
        _w_para(title, bold=True, size_half_pt=36, color="1D4E6B", space_after=80),
    ]
    if subtitle:
        body_parts.append(_w_para(subtitle, size_half_pt=20, color="666666", space_after=200))

    for sec in sections:
        heading = str(sec.get("heading") or "").strip()
        if heading:
            body_parts.append(
                _w_para(
                    heading,
                    bold=True,
                    size_half_pt=26,
                    color="B54434" if sec.get("accent") else "1D4E6B",
                    space_after=100,
                    page_break_before=bool(sec.get("page_break")),
                )
            )
        for line in sec.get("lines") or []:
            text = str(line)
            if text == "---PAGE_BREAK---":
                body_parts.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
            else:
                body_parts.append(_w_para(text, size_half_pt=21, space_after=90))

    body_parts.append(
        '<w:sectPr>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080"/>'
        '</w:sectPr>'
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body_parts)}</w:body></w:document>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", _RELS_XML)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def build_printable_html(title: str, subtitle: str, sections: list[dict]) -> str:
    """生成 A4 宣纸排版、零外部 CDN 的可直接打印 HTML 卷面。"""
    sec_html: list[str] = []
    for sec in sections:
        pb = ' style="page-break-before: always;"' if sec.get("page_break") else ""
        h_cls = "sec-title accent" if sec.get("accent") else "sec-title"
        lines_html = []
        for line in sec.get("lines") or []:
            if line == "---BLANK---":
                lines_html.append('<div class="blank-space"></div>')
            else:
                lines_html.append(f"<p>{html.escape(str(line))}</p>")
        sec_html.append(
            f'<section class="sec"{pb}>'
            f'<h2 class="{h_cls}">{html.escape(str(sec.get("heading") or ""))}</h2>'
            f'{"".join(lines_html)}</section>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{html.escape(title)}</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  body {{ font-family: "Songti SC", "Noto Serif SC", "Microsoft YaHei", serif; background: #F4F1E8; color: #222; margin: 0; padding: 24px; line-height: 1.7; }}
  .sheet {{ max-width: 820px; margin: 0 auto; background: #FFFDF8; padding: 36px 42px; border: 1px solid #DDD5C5; border-radius: 4px; }}
  h1 {{ margin: 0 0 6px; color: #1D4E6B; font-size: 24px; border-bottom: 2px solid #1D4E6B; padding-bottom: 8px; }}
  .sub {{ color: #666; font-size: 13px; margin-bottom: 22px; }}
  .sec {{ margin-top: 22px; }}
  .sec-title {{ font-size: 16px; color: #1D4E6B; border-left: 4px solid #1D4E6B; padding-left: 10px; margin: 0 0 10px; }}
  .sec-title.accent {{ color: #B54434; border-left-color: #B54434; }}
  p {{ margin: 6px 0; font-size: 14px; white-space: pre-wrap; }}
  .blank-space {{ height: 78px; border-bottom: 1px dashed #C7BDA9; margin: 8px 0 16px; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ border: none; padding: 0; }} .no-print {{ display: none; }} }}
  .no-print {{ text-align: right; margin-bottom: 12px; }}
  button {{ background: #1D4E6B; color: #fff; border: none; padding: 6px 14px; border-radius: 4px; cursor: pointer; }}
</style>
</head>
<body>
<div class="sheet">
  <div class="no-print"><button onclick="window.print()">打印 / 另存为 PDF</button></div>
  <h1>{html.escape(title)}</h1>
  <div class="sub">{html.escape(subtitle)}</div>
  {"".join(sec_html)}
</div>
</body>
</html>"""


def render_error_paper(
    errors: list[dict],
    *,
    nickname: str = "考生",
    subject_label: str = "综合",
    include_answers: bool = True,
    include_variants: bool = False,
    fmt: str = "docx",
) -> tuple[bytes | str, str, str]:
    """构建无答案错题自测卷 + 分页独立解析卷。"""
    title = f"研途 · {subject_label}错题自测卷"
    subtitle = f"考生：{nickname} · 共 {len(errors)} 道题 · 先遮住答案独立重做，再用后页核对断点"

    blank_lines: list[str] = []
    if not errors:
        blank_lines.append("当前筛选条件下暂无待重刷错题，恭喜清空错题池！")
    for idx, err in enumerate(errors, start=1):
        blank_lines.append(f"{idx}. [{err.get('node_id') or err.get('subject') or '考点'}] {err.get('stem_md', '')}")
        if include_variants and err.get("variants"):
            v0 = err["variants"][0]
            blank_lines.append(f"   变式热身：{v0.get('question_md', '')}")
        blank_lines.append("   作答与前提核查区：__________________________________________")
        blank_lines.append("---BLANK---" if fmt == "html" else " ")

    sections: list[dict] = [
        {"heading": "第一部分：无答案自测卷（建议计时独立作答）", "lines": blank_lines},
    ]
    if include_answers and errors:
        ans_lines: list[str] = []
        for idx, err in enumerate(errors, start=1):
            ans_lines.append(f"{idx}. 断点诊断：{err.get('breakpoint_diagnosis') or '待补写卡壳步骤'}")
            ans_lines.append(f"   参考解析：{err.get('correct_solution_md') or '待补充完整步骤'}")
            ans_lines.append(f"   三振出狱进度：{err.get('strike_pass_count', 0)}/3")
            if include_variants and err.get("variants"):
                for v in err["variants"][:2]:
                    ans_lines.append(f"   [{v.get('tier')}] {v.get('answer_md', '')}（{v.get('analysis_md', '')}）")
            ans_lines.append(" ")
        sections.append({
            "heading": "第二部分：断点诊断与独立解析（做完再翻页）",
            "lines": ans_lines,
            "page_break": True,
            "accent": True,
        })

    if fmt == "html":
        return build_printable_html(title, subtitle, sections), "text/html; charset=utf-8", "yantu-error-paper.html"
    return build_docx_bytes(title, subtitle, sections), (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ), "yantu-error-paper.docx"


def render_pocket_cards(
    vocab_words: list[dict],
    math_nodes: list[dict],
    pol_nodes: list[dict],
    *,
    fmt: str = "docx",
) -> tuple[bytes | str, str, str]:
    """构建三科合一高频口袋背诵卡包。"""
    title = "研途 · 口袋背诵卡包"
    subtitle = "通勤碎片随身翻阅：熟词僻义 / 数学高频前提 / 政治定位词对照"
    sections: list[dict] = [
        {
            "heading": "一、英语高频熟词僻义卡",
            "lines": [
                f"• {w.get('lemma', '')} {w.get('phonetic', '')} — {w.get('base_meaning', '')} ｜ 例：{w.get('exam_sentence', '')}"
                for w in vocab_words[:16]
            ] or ["暂无词卡"],
        },
        {
            "heading": "二、数学核心考点与前提核查卡",
            "lines": [
                f"• [{n.get('chapter_title', '')}] {n.get('node_title', '')}（权重 {n.get('weight_stars', 3)}★）— 动笔前先核验定义域与适用条件"
                for n in math_nodes[:12]
            ] or ["暂无数学节点"],
            "accent": True,
        },
        {
            "heading": "三、政治高频定位词与时间线卡",
            "lines": [
                f"• [{n.get('chapter_title', '')}] {n.get('node_title', '')}（正确率 {round(float(n.get('accuracy_rate') or 0)*100)}%）"
                for n in pol_nodes[:10]
            ] or ["暂无政治节点"],
        },
    ]
    if fmt == "html":
        return build_printable_html(title, subtitle, sections), "text/html; charset=utf-8", "yantu-pocket-cards.html"
    return build_docx_bytes(title, subtitle, sections), (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ), "yantu-pocket-cards.docx"


def render_resume_doc(resume: dict, *, fmt: str = "docx") -> tuple[bytes | str, str, str]:
    """导出复试学术简历文档。"""
    title = str(resume.get("title") or "复试学术简历")
    subtitle = "研途复试工坊导出 · 建议按导师研究方向精简至一页 A4"
    sections: list[dict] = []
    for sec in resume.get("sections") or []:
        sections.append({
            "heading": str(sec.get("title") or ""),
            "lines": [ln for ln in str(sec.get("content") or sec.get("prefill") or "").splitlines() if ln.strip()],
        })
    if fmt == "html":
        return build_printable_html(title, subtitle, sections), "text/html; charset=utf-8", "yantu-reexam-resume.html"
    return build_docx_bytes(title, subtitle, sections), (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ), "yantu-reexam-resume.docx"
