# -*- coding: utf-8 -*-
"""
Script to generate the updated m321odel.docx incorporating:
1. docs/CORRECTED_MODEL_FORMULATION_FA.md
2. docs/CONSTRAINTS_AUDIT_CROSS_REFERENCE_FA.md
3. Original notes, feature requirements, and tables from m321odel.docx
"""

import zipfile
import xml.etree.ElementTree as ET
import os
import shutil

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"

def qn_w(tag):
    return f"{{{W_NS}}}{tag}"

def qn_m(tag):
    return f"{{{M_NS}}}{tag}"

def qn_w14(tag):
    return f"{{{W14_NS}}}{tag}"

class DocxBuilder:
    def __init__(self):
        self.elements = []
        self.para_id_counter = 1000

    def get_id(self):
        self.para_id_counter += 1
        return f"{self.para_id_counter:08X}"

    def add_p(self, text="", bold=False, italic=False, size=22, color="000000", 
              align="right", rtl=True, space_after=120, space_before=60, 
              bg_color=None, border_left=False, bullet=False):
        p = ET.Element(qn_w("p"))
        p.attrib[qn_w14("paraId")] = self.get_id()
        pPr = ET.SubElement(p, qn_w("pPr"))
        
        if align:
            ET.SubElement(pPr, qn_w("jc"), {qn_w("val"): align})
            
        sp = ET.SubElement(pPr, qn_w("spacing"), {
            qn_w("before"): str(space_before),
            qn_w("after"): str(space_after),
            qn_w("line"): "280",
            qn_w("lineRule"): "auto"
        })
        
        if rtl:
            ET.SubElement(pPr, qn_w("bidi"))
            
        if bg_color:
            ET.SubElement(pPr, qn_w("shd"), {
                qn_w("val"): "clear",
                qn_w("color"): "auto",
                qn_w("fill"): bg_color
            })
            
        if border_left:
            pBdr = ET.SubElement(pPr, qn_w("pBdr"))
            ET.SubElement(pBdr, qn_w("left"), {
                qn_w("val"): "single",
                qn_w("sz"): "24",
                qn_w("space"): "15",
                qn_w("color"): "1F4E79"
            })
            
        if bullet:
            # indent for bullet
            ET.SubElement(pPr, qn_w("ind"), {qn_w("right"): "360", qn_w("hanging"): "240"})
            
        rPr_p = ET.SubElement(pPr, qn_w("rPr"))
        ET.SubElement(rPr_p, qn_w("rFonts"), {
            qn_w("ascii"): "Vazir",
            qn_w("hAnsi"): "Vazir",
            qn_w("cs"): "Vazir"
        })
        ET.SubElement(rPr_p, qn_w("sz"), {qn_w("val"): str(size)})
        ET.SubElement(rPr_p, qn_w("szCs"), {qn_w("val"): str(size)})
        if rtl:
            ET.SubElement(rPr_p, qn_w("rtl"))
            
        if text:
            r = ET.SubElement(p, qn_w("r"))
            rPr = ET.SubElement(r, qn_w("rPr"))
            ET.SubElement(rPr, qn_w("rFonts"), {
                qn_w("ascii"): "Vazir",
                qn_w("hAnsi"): "Vazir",
                qn_w("cs"): "Vazir"
            })
            ET.SubElement(rPr, qn_w("sz"), {qn_w("val"): str(size)})
            ET.SubElement(rPr, qn_w("szCs"), {qn_w("val"): str(size)})
            if bold:
                ET.SubElement(rPr, qn_w("b"))
                ET.SubElement(rPr, qn_w("bCs"))
            if italic:
                ET.SubElement(rPr, qn_w("i"))
                ET.SubElement(rPr, qn_w("iCs"))
            if color:
                ET.SubElement(rPr, qn_w("color"), {qn_w("val"): color})
            if rtl:
                ET.SubElement(rPr, qn_w("rtl"))
                
            t = ET.SubElement(r, qn_w("t"))
            if text.startswith(" ") or text.endswith(" "):
                t.attrib["{http://www.w3.org/XML/1998/namespace}space"] = "preserve"
            t.text = text
            
        self.elements.append(p)
        return p

    def add_heading(self, text, level=1):
        sizes = {1: 34, 2: 28, 3: 24, 4: 22}
        colors = {1: "1F4E79", 2: "2E75B6", 3: "1F4E79", 4: "333333"}
        space_before = {1: 360, 2: 240, 3: 180, 4: 120}
        space_after = {1: 160, 2: 120, 3: 80, 4: 60}
        
        p = ET.Element(qn_w("p"))
        p.attrib[qn_w14("paraId")] = self.get_id()
        pPr = ET.SubElement(p, qn_w("pPr"))
        ET.SubElement(pPr, qn_w("pStyle"), {qn_w("val"): f"Heading{level}"})
        ET.SubElement(pPr, qn_w("jc"), {qn_w("val"): "right"})
        ET.SubElement(pPr, qn_w("spacing"), {
            qn_w("before"): str(space_before.get(level, 180)),
            qn_w("after"): str(space_after.get(level, 80))
        })
        ET.SubElement(pPr, qn_w("bidi"))
        
        rPr_p = ET.SubElement(pPr, qn_w("rPr"))
        ET.SubElement(rPr_p, qn_w("rFonts"), {
            qn_w("ascii"): "Vazir",
            qn_w("hAnsi"): "Vazir",
            qn_w("cs"): "Vazir"
        })
        ET.SubElement(rPr_p, qn_w("sz"), {qn_w("val"): str(sizes.get(level, 24))})
        ET.SubElement(rPr_p, qn_w("szCs"), {qn_w("val"): str(sizes.get(level, 24))})
        ET.SubElement(rPr_p, qn_w("b"))
        ET.SubElement(rPr_p, qn_w("bCs"))
        ET.SubElement(rPr_p, qn_w("color"), {qn_w("val"): colors.get(level, "1F4E79")})
        ET.SubElement(rPr_p, qn_w("rtl"))
        
        r = ET.SubElement(p, qn_w("r"))
        rPr = ET.SubElement(r, qn_w("rPr"))
        ET.SubElement(rPr, qn_w("rFonts"), {
            qn_w("ascii"): "Vazir",
            qn_w("hAnsi"): "Vazir",
            qn_w("cs"): "Vazir"
        })
        ET.SubElement(rPr, qn_w("sz"), {qn_w("val"): str(sizes.get(level, 24))})
        ET.SubElement(rPr, qn_w("szCs"), {qn_w("val"): str(sizes.get(level, 24))})
        ET.SubElement(rPr, qn_w("b"))
        ET.SubElement(rPr, qn_w("bCs"))
        ET.SubElement(rPr, qn_w("color"), {qn_w("val"): colors.get(level, "1F4E79")})
        ET.SubElement(rPr, qn_w("rtl"))
        
        t = ET.SubElement(r, qn_w("t"))
        t.text = text
        self.elements.append(p)
        return p

    def add_math(self, eq_text, eq_num=None, align="center"):
        p = ET.Element(qn_w("p"))
        p.attrib[qn_w14("paraId")] = self.get_id()
        pPr = ET.SubElement(p, qn_w("pPr"))
        ET.SubElement(pPr, qn_w("jc"), {qn_w("val"): align})
        ET.SubElement(pPr, qn_w("spacing"), {qn_w("before"): "100", qn_w("after"): "100"})
        ET.SubElement(pPr, qn_w("bidi"), {qn_w("val"): "0"}) # math is LTR
        
        omp = ET.SubElement(p, qn_m("oMathPara"))
        om = ET.SubElement(omp, qn_m("oMath"))
        
        r = ET.SubElement(om, qn_m("r"))
        rPr = ET.SubElement(r, qn_w("rPr"))
        ET.SubElement(rPr, qn_w("rFonts"), {
            qn_w("ascii"): "Cambria Math",
            qn_w("hAnsi"): "Cambria Math",
            qn_w("cs"): "Cambria Math"
        })
        ET.SubElement(rPr, qn_w("sz"), {qn_w("val"): "22"})
        ET.SubElement(rPr, qn_w("szCs"), {qn_w("val"): "22"})
        t = ET.SubElement(r, qn_m("t"))
        t.text = eq_text
        
        if eq_num:
            r_num = ET.SubElement(om, qn_m("r"))
            rPr_num = ET.SubElement(r_num, qn_w("rPr"))
            ET.SubElement(rPr_num, qn_w("rFonts"), {
                qn_w("ascii"): "Cambria Math",
                qn_w("hAnsi"): "Cambria Math"
            })
            ET.SubElement(rPr_num, qn_w("sz"), {qn_w("val"): "20"})
            t_num = ET.SubElement(r_num, qn_m("t"))
            t_num.attrib["{http://www.w3.org/XML/1998/namespace}space"] = "preserve"
            t_num.text = f"    ({eq_num})"
            
        self.elements.append(p)
        return p

    def add_callout(self, text, title=None, border_color="1F4E79", bg_color="F2F5F8"):
        p = ET.Element(qn_w("p"))
        p.attrib[qn_w14("paraId")] = self.get_id()
        pPr = ET.SubElement(p, qn_w("pPr"))
        ET.SubElement(pPr, qn_w("jc"), {qn_w("val"): "right"})
        ET.SubElement(pPr, qn_w("spacing"), {qn_w("before"): "120", qn_w("after"): "120", qn_w("line"): "280"})
        ET.SubElement(pPr, qn_w("bidi"))
        
        ET.SubElement(pPr, qn_w("shd"), {
            qn_w("val"): "clear",
            qn_w("color"): "auto",
            qn_w("fill"): bg_color
        })
        
        pBdr = ET.SubElement(pPr, qn_w("pBdr"))
        ET.SubElement(pBdr, qn_w("right"), {
            qn_w("val"): "single",
            qn_w("sz"): "24",
            qn_w("space"): "15",
            qn_w("color"): border_color
        })
        
        rPr_p = ET.SubElement(pPr, qn_w("rPr"))
        ET.SubElement(rPr_p, qn_w("rFonts"), {
            qn_w("ascii"): "Vazir",
            qn_w("hAnsi"): "Vazir",
            qn_w("cs"): "Vazir"
        })
        ET.SubElement(rPr_p, qn_w("sz"), {qn_w("val"): "20"})
        ET.SubElement(rPr_p, qn_w("szCs"), {qn_w("val"): "20"})
        ET.SubElement(rPr_p, qn_w("rtl"))
        
        if title:
            r_title = ET.SubElement(p, qn_w("r"))
            rPr_t = ET.SubElement(r_title, qn_w("rPr"))
            ET.SubElement(rPr_t, qn_w("rFonts"), {
                qn_w("ascii"): "Vazir",
                qn_w("hAnsi"): "Vazir",
                qn_w("cs"): "Vazir"
            })
            ET.SubElement(rPr_t, qn_w("sz"), {qn_w("val"): "20"})
            ET.SubElement(rPr_t, qn_w("szCs"), {qn_w("val"): "20"})
            ET.SubElement(rPr_t, qn_w("b"))
            ET.SubElement(rPr_t, qn_w("bCs"))
            ET.SubElement(rPr_t, qn_w("color"), {qn_w("val"): border_color})
            ET.SubElement(rPr_t, qn_w("rtl"))
            t_title = ET.SubElement(r_title, qn_w("t"))
            t_title.text = title + " "
            
        r = ET.SubElement(p, qn_w("r"))
        rPr = ET.SubElement(r, qn_w("rPr"))
        ET.SubElement(rPr, qn_w("rFonts"), {
            qn_w("ascii"): "Vazir",
            qn_w("hAnsi"): "Vazir",
            qn_w("cs"): "Vazir"
        })
        ET.SubElement(rPr, qn_w("sz"), {qn_w("val"): "20"})
        ET.SubElement(rPr, qn_w("szCs"), {qn_w("val"): "20"})
        ET.SubElement(rPr, qn_w("rtl"))
        t = ET.SubElement(r, qn_w("t"))
        t.text = text
        
        self.elements.append(p)
        return p

    def add_table(self, headers, rows, col_widths=None, header_bg="1F4E79", alt_bg="F9FAFB"):
        tbl = ET.Element(qn_w("tbl"))
        tblPr = ET.SubElement(tbl, qn_w("tblPr"))
        ET.SubElement(tblPr, qn_w("tblW"), {qn_w("w"): "0", qn_w("type"): "auto"})
        ET.SubElement(tblPr, qn_w("jc"), {qn_w("val"): "center"})
        ET.SubElement(tblPr, qn_w("bidiVisual")) # RTL table
        
        # Borders
        tblBorders = ET.SubElement(tblPr, qn_w("tblBorders"))
        for b_name in ["top", "left", "bottom", "right", "insideH", "insideV"]:
            ET.SubElement(tblBorders, qn_w(b_name), {
                qn_w("val"): "single",
                qn_w("sz"): "4",
                qn_w("space"): "0",
                qn_w("color"): "D3D3D3"
            })
            
        # Cell margins
        tblCellMar = ET.SubElement(tblPr, qn_w("tblCellMar"))
        ET.SubElement(tblCellMar, qn_w("top"), {qn_w("w"): "100", qn_w("type"): "dxa"})
        ET.SubElement(tblCellMar, qn_w("bottom"), {qn_w("w"): "100", qn_w("type"): "dxa"})
        ET.SubElement(tblCellMar, qn_w("left"), {qn_w("w"): "140", qn_w("type"): "dxa"})
        ET.SubElement(tblCellMar, qn_w("right"), {qn_w("w"): "140", qn_w("type"): "dxa"})
        
        # Grid
        if col_widths:
            tblGrid = ET.SubElement(tbl, qn_w("tblGrid"))
            for w in col_widths:
                ET.SubElement(tblGrid, qn_w("gridCol"), {qn_w("w"): str(w)})
                
        # Header Row
        header_tr = ET.SubElement(tbl, qn_w("tr"))
        trPr = ET.SubElement(header_tr, qn_w("trPr"))
        ET.SubElement(trPr, qn_w("tblHeader"))
        ET.SubElement(trPr, qn_w("jc"), {qn_w("val"): "center"})
        
        for c_idx, h_text in enumerate(headers):
            tc = ET.SubElement(header_tr, qn_w("tc"))
            tcPr = ET.SubElement(tc, qn_w("tcPr"))
            if col_widths and c_idx < len(col_widths):
                ET.SubElement(tcPr, qn_w("tcW"), {qn_w("w"): str(col_widths[c_idx]), qn_w("type"): "dxa"})
            ET.SubElement(tcPr, qn_w("shd"), {
                qn_w("val"): "clear",
                qn_w("color"): "auto",
                qn_w("fill"): header_bg
            })
            ET.SubElement(tcPr, qn_w("vAlign"), {qn_w("val"): "center"})
            
            p = ET.SubElement(tc, qn_w("p"))
            pPr = ET.SubElement(p, qn_w("pPr"))
            ET.SubElement(pPr, qn_w("jc"), {qn_w("val"): "center"})
            ET.SubElement(pPr, qn_w("spacing"), {qn_w("before"): "60", qn_w("after"): "60"})
            ET.SubElement(pPr, qn_w("bidi"))
            
            r = ET.SubElement(p, qn_w("r"))
            rPr = ET.SubElement(r, qn_w("rPr"))
            ET.SubElement(rPr, qn_w("rFonts"), {
                qn_w("ascii"): "Vazir",
                qn_w("hAnsi"): "Vazir",
                qn_w("cs"): "Vazir"
            })
            ET.SubElement(rPr, qn_w("sz"), {qn_w("val"): "20"})
            ET.SubElement(rPr, qn_w("szCs"), {qn_w("val"): "20"})
            ET.SubElement(rPr, qn_w("b"))
            ET.SubElement(rPr, qn_w("bCs"))
            ET.SubElement(rPr, qn_w("color"), {qn_w("val"): "FFFFFF"})
            ET.SubElement(rPr, qn_w("rtl"))
            t = ET.SubElement(r, qn_w("t"))
            t.text = h_text
            
        # Data Rows
        for r_idx, row in enumerate(rows):
            tr = ET.SubElement(tbl, qn_w("tr"))
            trPr = ET.SubElement(tr, qn_w("trPr"))
            ET.SubElement(trPr, qn_w("jc"), {qn_w("val"): "center"})
            row_bg = alt_bg if (r_idx % 2 == 1) else "FFFFFF"
            
            for c_idx, cell_data in enumerate(row):
                tc = ET.SubElement(tr, qn_w("tc"))
                tcPr = ET.SubElement(tc, qn_w("tcPr"))
                if col_widths and c_idx < len(col_widths):
                    ET.SubElement(tcPr, qn_w("tcW"), {qn_w("w"): str(col_widths[c_idx]), qn_w("type"): "dxa"})
                if row_bg != "FFFFFF":
                    ET.SubElement(tcPr, qn_w("shd"), {
                        qn_w("val"): "clear",
                        qn_w("color"): "auto",
                        qn_w("fill"): row_bg
                    })
                ET.SubElement(tcPr, qn_w("vAlign"), {qn_w("val"): "center"})
                
                # Check if cell_data is list of lines or single string
                lines = cell_data if isinstance(cell_data, list) else [cell_data]
                for line_idx, line in enumerate(lines):
                    p = ET.SubElement(tc, qn_w("p"))
                    pPr = ET.SubElement(p, qn_w("pPr"))
                    
                    # Alignment heuristic
                    is_math_or_code = any(k in line for k in ["<", ">", "=", "{", "}", "≤", "≥", "∀", "∈", "∑", "\\", "min", "max", "$", "http"]) or (col_widths and col_widths[c_idx] < 1200)
                    align_val = "center" if (is_math_or_code or c_idx == 0) else "right"
                    ET.SubElement(pPr, qn_w("jc"), {qn_w("val"): align_val})
                    ET.SubElement(pPr, qn_w("spacing"), {qn_w("before"): "40", qn_w("after"): "40"})
                    if not is_math_or_code:
                        ET.SubElement(pPr, qn_w("bidi"))
                        
                    r = ET.SubElement(p, qn_w("r"))
                    rPr = ET.SubElement(r, qn_w("rPr"))
                    font_family = "Cambria Math" if is_math_or_code else "Vazir"
                    ET.SubElement(rPr, qn_w("rFonts"), {
                        qn_w("ascii"): font_family,
                        qn_w("hAnsi"): font_family,
                        qn_w("cs"): font_family
                    })
                    ET.SubElement(rPr, qn_w("sz"), {qn_w("val"): "19"})
                    ET.SubElement(rPr, qn_w("szCs"), {qn_w("val"): "19"})
                    if not is_math_or_code:
                        ET.SubElement(rPr, qn_w("rtl"))
                    t = ET.SubElement(r, qn_w("t"))
                    if line.startswith(" ") or line.endswith(" "):
                        t.attrib["{http://www.w3.org/XML/1998/namespace}space"] = "preserve"
                    t.text = line
                    
        self.elements.append(tbl)
        # Empty paragraph after table
        self.add_p("", space_after=100, space_before=0)
        return tbl

print("DocxBuilder class defined.")
