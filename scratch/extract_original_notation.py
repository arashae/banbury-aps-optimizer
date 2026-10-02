from docx import Document
from docx.oxml.ns import qn

source = r"C:\Users\Arian\Downloads\Telegram Desktop\model.docx"
document = Document(source)
for table_index, table in enumerate(document.tables):
    print(f"TABLE {table_index}")
    for row_index, row in enumerate(table.rows):
        values = []
        for cell in row.cells:
            words = " ".join(cell.text.split())[:100]
            equations = []
            for math in cell._tc.iter(qn("m:oMath")):
                equations.append("".join(node.text or "" for node in math.iter(qn("m:t"))))
            values.append(f"{words} [MATH: {' | '.join(equations)}]")
        print(row_index, " || ".join(values))
