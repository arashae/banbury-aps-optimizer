from pathlib import Path
from zipfile import ZipFile

from lxml import etree

path = Path("model_revised_reviewed_FA.docx")
with ZipFile(path) as package:
    assert package.testzip() is None
    xml = package.read("word/document.xml")
root = etree.fromstring(xml)
ns = {
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}
math = root.xpath(".//m:oMath", namespaces=ns)
display = root.xpath(".//m:oMathPara", namespaces=ns)
wrong_align = []
for paragraph in root.xpath(".//w:p", namespaces=ns):
    properties = paragraph.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr")
    if properties is None:
        continue
    justification = properties.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}jc")
    if justification is None or justification.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val") != "right":
        wrong_align.append(paragraph)
assert not wrong_align, len(wrong_align)
assert len(math) > 40 and len(display) > 25
assert (chr(36) * 2).encode() not in xml
assert b"Aspose" not in xml
print("OK", len(math), "math objects;", len(display), "display equations; all paragraphs right aligned")
