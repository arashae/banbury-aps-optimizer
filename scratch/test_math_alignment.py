import sys
from pathlib import Path

sys.path.insert(0, str(Path('scratch/vendor').resolve()))
import aspose.words as aw
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from latex2mathml.converter import convert
from lxml import etree

xsl = etree.XSLT(etree.parse(r'C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL'))
d = Document()
for index, (align, bidi, mathpara, math_align) in enumerate([
    (WD_ALIGN_PARAGRAPH.RIGHT, True, True, 'right'),
    (WD_ALIGN_PARAGRAPH.LEFT, True, True, 'right'),
    (WD_ALIGN_PARAGRAPH.RIGHT, False, True, 'right'),
    (WD_ALIGN_PARAGRAPH.RIGHT, True, False, ''),
    (WD_ALIGN_PARAGRAPH.LEFT, False, True, 'right'),
], 1):
    d.add_paragraph(f'{index}: p={align} bidi={bidi} mathpara={mathpara}')
    p = d.add_paragraph()
    p.alignment = align
    if bidi:
        b = OxmlElement('w:bidi')
        b.set(qn('w:val'), '1')
        p._p.get_or_add_pPr().append(b)
    math = xsl(etree.fromstring(convert(r'Q_{rkm}=\sum_{m\in M_r}x_{rkm}').encode())).getroot()
    if mathpara:
        outer = OxmlElement('m:oMathPara')
        pr = OxmlElement('m:oMathParaPr')
        jc = OxmlElement('m:jc')
        jc.set(qn('m:val'), math_align)
        pr.append(jc)
        outer.append(pr)
        outer.append(math)
        p._p.append(outer)
    else:
        p._p.append(math)
d.save('scratch/test_math_alignment.docx')
a = aw.Document('scratch/test_math_alignment.docx')
a.save('scratch/test_math_alignment.pdf', aw.SaveFormat.PDF)
print(a.page_count)
