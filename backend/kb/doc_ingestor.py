"""多格式文档解析器（.txt/.md/.docx/.pdf）、多参考书冲突并存检测与错题草稿 OCR 分离器。"""
from __future__ import annotations

import io
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET

_ERROR_CAUSE_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("@math_domain_bound", "定义域/分母为零未讨论", ("分母", "定义域", "x≠", "≠0", "边界", "端点", "开区间", "闭区间")),
    ("@math_limit_equiv", "等价无穷小/洛必达前提错误", ("洛必达", "等价", "无穷小", "0/0", "∞/∞", "泰勒")),
    ("@math_coord_bound", "积分换序/极坐标定限错误", ("极坐标", "雅可比", "定限", "交换积分", "r dr", "上下限", "区域")),
    ("@math_aux_construct", "未构造辅助函数/证明断链", ("中值定理", "罗尔", "拉格朗日", "辅助函数", "证明", "构造")),
    ("@math_calc_precision", "粗心计算/符号遗漏", ("负号", "漏乘", "抄错", "算错", "粗心", "系数", "少乘", "漏了")),
    ("@math_concept_blur", "概念定义混淆", ("概念", "混淆", "定义", "误以为", "充要", "必要", "充分")),
    ("@math_strategy_slow", "选填巧法缺失/超时", ("超时", "太慢", "卡住", "止损", "不会切入", "思路卡")),
    ("@major_rubric_miss", "主观采分点遗漏", ("漏写", "未分点", "采分", "例子", "复杂度", "前提没写")),
]


def extract_text_from_bytes(filename: str, raw: bytes) -> tuple[str, str]:
    """零第三方依赖提取上传文档正文，返回 (extracted_text, extract_mode_used)。"""
    lower = (filename or "").lower()
    if lower.endswith((".txt", ".md", ".csv", ".json")):
        for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                return raw.decode(enc), "text"
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="ignore"), "text"

    if lower.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            lines: list[str] = []
            for p in root.findall(".//w:p", ns):
                texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
                if texts:
                    lines.append("".join(texts).strip())
            return "\n\n".join(lines), "docx_xml"
        except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
            return f"DOCX 解析失败：{exc}", "docx_error"

    if lower.endswith(".pdf"):
        # 纯 Python 轻量 PDF 文本流抽取（支持未压缩与 FlateDecode ASCII/UTF-8 片段）
        extracted_chunks: list[str] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
            blob = m.group(1)
            try:
                data = zlib.decompress(blob)
            except zlib.error:
                data = blob
            for tm in re.finditer(rb"\(([^()\\]{2,240})\)", data):
                try:
                    txt = tm.group(1).decode("utf-8")
                except UnicodeDecodeError:
                    txt = tm.group(1).decode("latin-1", errors="ignore")
                cleaned = re.sub(r"\s+", " ", txt).strip()
                if len(cleaned) >= 2 and re.search(r"[A-Za-z0-9\u4e00-\u9fff]", cleaned):
                    extracted_chunks.append(cleaned)
        joined = "\n".join(extracted_chunks[:400]).strip()
        if len(joined) >= 20:
            return joined, "pdf_text"
        return (
            f"检测到「{filename}」可能是扫描版 PDF 或内嵌压缩字体（未直接抽到足够可读文本）。"
            "建议切换「逐页 OCR 识别」粘贴识别文字，或上传 .docx / .md / .txt 讲义以获得完整章节编译。",
            "pdf_ocr_needed",
        )

    return raw.decode("utf-8", errors="ignore"), "raw_text"


def detect_multibook_perspectives(new_sections: list[dict], existing_docs: list[dict]) -> list[dict]:
    """检测同一学科已导入多本参考书之间是否存在同名章节/定义，并存保留多版本视角。"""
    perspectives: list[dict] = []
    existing_titles: list[tuple[str, str, str]] = []
    for doc in existing_docs:
        fname = str(doc.get("filename") or doc.get("title") or "已有教材")
        for sec in doc.get("sections") or []:
            stitle = str(sec.get("title") or "").strip()
            if stitle:
                existing_titles.append((fname, stitle, str(sec.get("excerpt") or "")[:120]))

    for sec in new_sections:
        ntitle = str(sec.get("title") or "").strip()
        if not ntitle or len(ntitle) < 2:
            continue
        for fname, etitle, excerpt in existing_titles:
            if ntitle == etitle or (len(ntitle) >= 4 and (ntitle in etitle or etitle in ntitle)):
                perspectives.append({
                    "topic": ntitle,
                    "existing_source": fname,
                    "existing_excerpt": excerpt,
                    "new_excerpt": str(sec.get("content") or "")[:120],
                    "note": "检测到多本参考书覆盖同一章节，已并存保留不同表述供对照。",
                })
                break
    return perspectives[:12]


def separate_stem_and_handwriting(raw_text: str) -> dict:
    """将拍照 OCR / 混合草稿文本结构化分离为干净题干、手写错步、行级断点与 8 大错因标签。"""
    text = (raw_text or "").replace("\r\n", "\n").strip()
    if not text:
        return {
            "stem_md": "",
            "user_wrong_process": "",
            "breakpoint_diagnosis": "",
            "error_causes": [],
            "line_diff": [],
        }

    markers = ("我的解答", "我的步骤", "错误步骤", "错解", "解：", "解答：", "草稿：", "手写：")
    split_idx = -1
    matched_marker = ""
    for mk in markers:
        pos = text.find(mk)
        if pos > 4 and (split_idx == -1 or pos < split_idx):
            split_idx = pos
            matched_marker = mk

    if split_idx != -1:
        stem = text[:split_idx].strip()
        wrong = text[split_idx + len(matched_marker):].strip()
    else:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if len(lines) >= 2:
            stem = lines[0]
            wrong = "\n".join(lines[1:])
        else:
            stem = text
            wrong = ""

    causes: list[dict] = []
    scan_target = f"{stem}\n{wrong}"
    for cluster, label, kwds in _ERROR_CAUSE_RULES:
        hits = [k for k in kwds if k in scan_target]
        if hits:
            causes.append({"cluster": cluster, "cause": label, "matched": hits[:2]})
    if not causes:
        causes.append({"cluster": "@math_calc_precision", "cause": "待补充具体错误步骤定位", "matched": []})

    wrong_lines = [ln.strip() for ln in wrong.splitlines() if ln.strip()]
    breakpoint_line = ""
    line_diff: list[dict] = []
    for idx, ln in enumerate(wrong_lines, start=1):
        suspicious = any(k in ln for _, _, kwds in _ERROR_CAUSE_RULES for k in kwds) or ("直接" in ln) or ("漏" in ln)
        if suspicious and not breakpoint_line:
            breakpoint_line = f"第 {idx} 行疑似断点：{ln[:60]}"
        line_diff.append({"line": idx, "text": ln, "is_breakpoint": bool(suspicious)})

    if not breakpoint_line:
        breakpoint_line = f"核心错因疑似：{causes[0]['cause']}"

    return {
        "stem_md": stem,
        "user_wrong_process": wrong,
        "breakpoint_diagnosis": breakpoint_line,
        "error_causes": causes[:4],
        "line_diff": line_diff,
    }
