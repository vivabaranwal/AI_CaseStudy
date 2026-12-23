# exporter.py — Professional academic case study formatter

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import re

SECTION_HEADERS = [
    'BACKGROUND',
    'CHALLENGE',
    'THEMES',
    'ROOT CAUSE ANALYSIS',
    'INTERVENTION / APPROACH',
    'INTERVENTION',
    'APPROACH',
    'IMPLEMENTATION',
    'RESULTS AND IMPACT',
    'RESULTS',
    'RECOMMENDATIONS',
    'FUTURE SCOPE',
    'INDUSTRY CONTEXT',
    'THE CHALLENGE',
    'COMPETITIVE LANDSCAPE',
    'THE DECISION',
    'ANALYSIS',
    'INTRODUCTION',
    'COMPANY OVERVIEW',
    'INDUSTRY ANALYSIS',
    'THE PROBLEM',
    'STRATEGIC OPTIONS',
    'OUTCOMES',
    'DISCUSSION QUESTIONS',
    'EXHIBITS',
    'TEACHING NOTE',
    'REFERENCES',
    'WORKS CITED',
    'BIBLIOGRAPHY',
    'SOURCES'
]

TEACHING_HEADERS = [
    'LEARNING OUTCOMES',
    'DISCUSSION QUESTIONS',
    'TEACHING PLAN',
    'KEY CONCEPTS',
    'SUGGESTED FURTHER READING',
    'SYNOPSIS',
    'ANALYSIS',
    'CLASSROOM GUIDANCE'
]


def xml_safe(text: str) -> str:
    """Remove control characters that Word files cannot contain."""
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]', '', text)


def download_name(company_name: str, suffix: str) -> str:
    """Filename offered to the browser. Files on disk never use it."""
    safe = re.sub(r'[^\w-]+', '_', company_name, flags=re.ASCII).strip('_')[:60]
    return f"{safe or 'case'}_{suffix}"


def _clean_line(line: str) -> str:
    """Strip markdown the model may add despite the prompt."""
    line = re.sub(r'^#{1,6}\s*', '', line.strip())
    line = re.sub(r'\*\*(.*?)\*\*', r'\1', line)
    line = re.sub(r'\*(.*?)\*', r'\1', line)
    line = re.sub(r'<[^>]+>', '', line).strip()
    return '' if re.fullmatch(r'[-*_=]{3,}', line) else line


def _add_heading(doc, name):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(name)
    r.font.name = 'Times New Roman'
    r.font.size = Pt(12)
    r.font.bold = True
    r.font.underline = True
    r.font.color.rgb = RGBColor(0x8B, 0x00, 0x00)


def _add_item(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.left_indent = Inches(0.25)
    r = p.add_run(text)
    r.font.name = 'Times New Roman'
    r.font.size = Pt(11)


def _add_body(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.first_line_indent = Inches(0.3)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run(text)
    r.font.name = 'Times New Roman'
    r.font.size = Pt(11)
    r.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)


def _render(doc, text, headers):
    for line in xml_safe(text).split('\n'):
        line = _clean_line(line)
        if not line:
            continue
        header, _, rest = line.partition(':')
        if header.strip().upper() in headers:
            _add_heading(doc, header.strip().upper())
            line = rest.strip()  # text on the same line as the header
            if not line:
                continue
        if re.match(r'[•*-]\s*', line):
            _add_item(doc, '• ' + line.lstrip('•*- '))
        elif re.match(r'\d{1,3}[.)]\s', line):
            _add_item(doc, line)  # keep question and footnote numbers
        else:
            _add_body(doc, line)

def add_horizontal_rule(doc):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '6')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), 'CCCCCC')
    pBdr.append(bottom)
    pPr.append(pBdr)
    return p

def export(company_name: str, case_text: str, citation_style: str, path: str) -> None:
    company_name = xml_safe(company_name)
    doc = Document()

    # Page setup
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.25)
        section.right_margin = Inches(1.25)

    # Running header
    header = doc.sections[0].header
    header_para = header.paragraphs[0]
    header_para.text = f"CaseIQ  |  {company_name}  |  IFQM Business Case Study"
    header_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if header_para.runs:
        r = header_para.runs[0]
        r.font.size = Pt(9)
        r.font.name = 'Times New Roman'
        r.font.color.rgb = RGBColor(0x88, 0x88, 0x88)

    # Institution line
    inst = doc.add_paragraph('IFQM Bangalore  |  SRM Q Club')
    inst.alignment = WD_ALIGN_PARAGRAPH.CENTER
    inst.paragraph_format.space_before = Pt(12)
    inst.paragraph_format.space_after = Pt(2)
    if inst.runs:
        r = inst.runs[0]
        r.font.size = Pt(10)
        r.font.name = 'Times New Roman'
        r.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
        r.font.italic = True

    # Company title
    title_para = doc.add_paragraph()
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_para.paragraph_format.space_before = Pt(6)
    title_para.paragraph_format.space_after = Pt(2)
    title_run = title_para.add_run(company_name.upper())
    title_run.font.name = 'Times New Roman'
    title_run.font.size = Pt(24)
    title_run.font.bold = True
    title_run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x2E)

    # Subtitle
    subtitle = doc.add_paragraph('Business Case Study')
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_before = Pt(2)
    subtitle.paragraph_format.space_after = Pt(2)
    if subtitle.runs:
        r = subtitle.runs[0]
        r.font.name = 'Times New Roman'
        r.font.size = Pt(12)
        r.font.italic = True
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    # Citation line
    cite_line = doc.add_paragraph(
        f'Citations: {citation_style.upper()}  |  Generated by CaseIQ'
    )
    cite_line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cite_line.paragraph_format.space_before = Pt(2)
    cite_line.paragraph_format.space_after = Pt(10)
    if cite_line.runs:
        r = cite_line.runs[0]
        r.font.name = 'Times New Roman'
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0xAA, 0xAA, 0xAA)

    add_horizontal_rule(doc)

    # Small spacer
    spacer = doc.add_paragraph('')
    spacer.paragraph_format.space_before = Pt(6)
    spacer.paragraph_format.space_after = Pt(0)

    _render(doc, case_text, SECTION_HEADERS)

    # Footer rule
    doc.add_paragraph('')
    add_horizontal_rule(doc)

    footer_para = doc.add_paragraph(
        f'Prepared for educational purposes only. '
        f'CaseIQ | IFQM Bangalore & SRM Q Club | {citation_style.upper()}'
    )
    footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_para.paragraph_format.space_before = Pt(4)
    footer_para.paragraph_format.space_after = Pt(0)
    if footer_para.runs:
        r = footer_para.runs[0]
        r.font.size = Pt(8)
        r.font.name = 'Times New Roman'
        r.font.italic = True
        r.font.color.rgb = RGBColor(0xAA, 0xAA, 0xAA)

    doc.save(path)


def export_teaching_note(
    company_name: str,
    teaching_content: str,
    citation_style: str,
    path: str
) -> None:
    """
    Export teaching note as a clean Word document.
    Uses only basic python-docx operations — no custom XML — to avoid corruption.
    """
    company_name = xml_safe(company_name)
    doc = Document()

    # Page setup
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.25)
        section.right_margin = Inches(1.25)

    # Title block
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(12)
    title.paragraph_format.space_after = Pt(4)
    title_run = title.add_run(f'{company_name.upper()} — TEACHING NOTE')
    title_run.font.name = 'Times New Roman'
    title_run.font.size = Pt(16)
    title_run.font.bold = True
    title_run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x2E)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_before = Pt(2)
    subtitle.paragraph_format.space_after = Pt(16)
    sub_run = subtitle.add_run('For Instructor Use Only | IFQM Bangalore & SRM Q Club')
    sub_run.font.name = 'Times New Roman'
    sub_run.font.size = Pt(10)
    sub_run.font.italic = True
    sub_run.font.color.rgb = RGBColor(0x88, 0x88, 0x88)

    _render(doc, teaching_content, TEACHING_HEADERS)

    # Footer
    footer_para = doc.add_paragraph()
    footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_para.paragraph_format.space_before = Pt(20)
    footer_run = footer_para.add_run(
        f'Teaching Note | CaseIQ | IFQM Bangalore & SRM Q Club | {citation_style.upper()}'
    )
    footer_run.font.size = Pt(8)
    footer_run.font.name = 'Times New Roman'
    footer_run.font.italic = True
    footer_run.font.color.rgb = RGBColor(0xAA, 0xAA, 0xAA)

    doc.save(path)
