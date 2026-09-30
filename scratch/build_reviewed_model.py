from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
from latex2mathml.converter import convert as latex_to_mathml
from lxml import etree

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "model_revised_reviewed_FA.docx"
MATH_XSL = etree.XSLT(etree.parse(r"C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL"))


def math_node(latex):
    mathml = etree.fromstring(latex_to_mathml(latex).encode("utf-8"))
    return MATH_XSL(mathml).getroot()


def rich(paragraph, value, *, size=10.5, bold=False, color=None):
    parts = re.split(r"(\$[^$]+\$)", value)
    for part in parts:
        if not part:
            continue
        if part.startswith("$") and part.endswith("$"):
            paragraph._p.append(math_node(part[1:-1]))
        else:
            font(paragraph.add_run(part), name="Tahoma", size=size, bold=bold, color=color)


def rtl(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ppr = paragraph._p.get_or_add_pPr()
    bidi = ppr.find(qn("w:bidi"))
    if bidi is None:
        bidi = OxmlElement("w:bidi")
        ppr.append(bidi)
    bidi.set(qn("w:val"), "1")
    return paragraph


def font(run, name="Tahoma", size=10.5, bold=False, color=None, ltr=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor(*color)
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rf.set(qn("w:" + attr), name)
    rr = rpr.find(qn("w:rtl"))
    if rr is None:
        rr = OxmlElement("w:rtl")
        rpr.append(rr)
    rr.set(qn("w:val"), "0" if ltr else "1")
    return run


def para(text="", *, bold=False, size=10.5, after=9):
    p = rtl(doc.add_paragraph())
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.38
    rich(p, text, size=size, bold=bold)
    return p


def title(text):
    p = rtl(doc.add_paragraph())
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(14)
    font(p.add_run(text), size=19, bold=True, color=(21, 53, 78))


def heading(text, level=1):
    p = rtl(doc.add_paragraph())
    p.paragraph_format.space_before = Pt(22 if level == 1 else 13)
    p.paragraph_format.space_after = Pt(9 if level == 1 else 7)
    p.paragraph_format.keep_with_next = True
    font(p.add_run(text), size=14 if level == 1 else 11.5, bold=True,
         color=(21, 53, 78) if level == 1 else (36, 71, 95))


def eq(latex):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(9)
    p.paragraph_format.keep_together = True
    p.paragraph_format.right_indent = Cm(0.35)
    p.paragraph_format.left_indent = Cm(0.2)
    container = OxmlElement("m:oMathPara")
    properties = OxmlElement("m:oMathParaPr")
    justification = OxmlElement("m:jc")
    justification.set(qn("m:val"), "right")
    properties.append(justification)
    container.append(properties)
    container.append(math_node(latex))
    p._p.append(container)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F1F5F8")
    p._p.get_or_add_pPr().append(shd)
    border = OxmlElement("w:pBdr")
    right = OxmlElement("w:right")
    for key, value in (("val", "single"), ("sz", "12"), ("color", "8AA9BA"), ("space", "5")):
        right.set(qn("w:" + key), value)
    border.append(right)
    p._p.get_or_add_pPr().append(border)
    gap = rtl(doc.add_paragraph())
    gap.paragraph_format.space_before = Pt(0)
    gap.paragraph_format.space_after = Pt(0)
    gap.paragraph_format.line_spacing = Pt(3)
    font(gap.add_run("\u200b"), size=2)


def bullet(text):
    p = rtl(doc.add_paragraph())
    p.style = "List Bullet"
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.line_spacing = 1.35
    rich(p, text, size=10.5)


def table(headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.style = "Table Grid"
    t.autofit = False
    bidi = OxmlElement("w:bidiVisual")
    bidi.set(qn("w:val"), "1")
    t._tbl.tblPr.append(bidi)
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        c.text = ""
        p = rtl(c.paragraphs[0])
        p.paragraph_format.keep_with_next = True
        rich(p, h, size=10, bold=True, color=(255, 255, 255))
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), "254B68")
        c._tc.get_or_add_tcPr().append(shd)
    for row in rows:
        cells = t.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = ""
            p = rtl(cells[i].paragraphs[0])
            p.paragraph_format.space_after = Pt(5)
            p.paragraph_format.line_spacing = 1.3
            rich(p, str(value), size=9.5)
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if len(t.rows) % 2 == 0:
                shd = OxmlElement("w:shd")
                shd.set(qn("w:fill"), "F7F9FB")
                cells[i]._tc.get_or_add_tcPr().append(shd)
    if widths:
        for row in t.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Cm(width)
    for row in t.rows:
        for cell in row.cells:
            tcpr = cell._tc.get_or_add_tcPr()
            mar = OxmlElement("w:tcMar")
            for side in ("top", "start", "bottom", "end"):
                child = OxmlElement("w:" + side)
                child.set(qn("w:w"), "150")
                child.set(qn("w:type"), "dxa")
                mar.append(child)
            tcpr.append(mar)
    header_row = t.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "1")
    header_row.append(repeat)
    for row in t.rows:
        cant_split = OxmlElement("w:cantSplit")
        row._tr.get_or_add_trPr().append(cant_split)
    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    return t


doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin = sec.bottom_margin = Cm(2.35)
sec.left_margin = sec.right_margin = Cm(2.15)
normal = doc.styles["Normal"]
normal.font.name = "Tahoma"
normal.font.size = Pt(10.5)
normal.paragraph_format.space_after = Pt(8)
footer = sec.footer.paragraphs[0]
rtl(footer)
font(footer.add_run("مدل ریاضی بنبوری  |  نسخه بازبینی‌شده  |  "), size=8, color=(95, 108, 120))
field = OxmlElement("w:fldSimple")
field.set(qn("w:instr"), "PAGE")
footer._p.append(field)

title("مدل ریاضی بازبینی‌شده برنامه‌ریزی و زمان‌بندی بنبوری")
para("بازنویسی فایل model.docx پس از بررسی دو گزارش اصلاحی و تطبیق با کد فعلی؛ ۲۸ سپتامبر ۲۰۲۶", size=9)
para("دامنه این سند: تقاضای محصول نهایی، سه میکسر A/B/C، مسیرهای چندمرحله‌ای، افق خدمت و بازیابی، موجودی مشترک، توقف ماشین و قواعد تمیزکاری. زمان برحسب ثانیه و مقدار برحسب بچ است.")

heading("۱. نتیجه بررسی اصلاحات پیشنهادی")
para("اصلِ جدا کردن افق تعهد مشتری از افق تولید، مدل کردن مسیر به‌صورت عملیات و یال، کران‌گذاری واقعی تعداد بچ، ستاپ وابسته به توالی، پایستگی موجودی و استفاده از پنجره‌های دسترسی ماشین منطقی است. با این حال دو گزارش را نمی‌توان بدون اصلاح به‌عنوان مدل نهایی پذیرفت:")
bullet("مدل «کار با مقدار ثابت» توصیف‌کننده مسیر قدیمی v3/v5 است؛ exact-v6 فعلی مقدار $Q$ را در خود MILP تصمیم می‌گیرد و هنوز از اولویت‌های بالقوه $p$ استفاده می‌کند.")
bullet("قید یک کامپاند در هر اولویت و فعال‌سازی متوالی ذاتاً غلط نیستند. برآوردهای ۹۰هزار قید، کاهش ۹۵٪ فضا و زمان حل ۱ تا ۳۰ ثانیه در گزارش‌ها پشتوانه اندازه‌گیری برای این مسئله ندارند.")
bullet("عبارت $Q-1$ فقط برای فاصله بین بچ‌ها درست است. اگر Load/Unload بخشی از زمان هر بچ باشد، نباید آن را به $Q-1$ تبدیل کرد.")
bullet("مدل کردن FCQRW و ZFLAP به شکل زمان تمیزکاری، ظرفیت زمانی را لحاظ می‌کند؛ تولید واقعی، مصرف ماده و ثبت بچ تمیزکننده را خودبه‌خود اثبات نمی‌کند.")
bullet("نسخه exact-v6 فعلی direct_requirements و line_rework_requested مثبت را رد می‌کند. فاصله ۱۲۰ دقیقه برای سه Final حساس در داده تعریف شده، اما در بلوک exact-v6 فعلی اعمال نشده است.")
bullet("یک متغیر تصمیم برای هر توقف ماشین با اندیسِ توقف می‌تواند چند توقف را درست مدل کند؛ ادعای ناسازگاری قطعی همه صورت‌بندی‌های Big-M در گزارش ممیزی درست نیست. پنجره مؤثر انتخاب ساده‌تر و شفاف‌تری است.")
bullet("جریمه Makespan و setup شروع فوری همه کارها را تضمین نمی‌کند. تأخیر ناشی از ماده، aging، توقف یا افق خدمت ممکن است فاصله زمانی ایجاد کند.")

heading("۲. تصمیم‌های پایه از یادداشت‌های فایل اصلی")
bullet("تقاضای مشتری فقط برای Final وارد می‌شود؛ نیاز Master1 و Master2 از ضرایب مسیر و جریان ماده محاسبه می‌شود. تولید Master در افق بعدی می‌تواند مفید باشد، ولی نباید به‌عنوان خدمت Final پایان روز شمرده شود.")
bullet("برای محصولی که Final آن تا پایان ۲۴ ساعت شدنی نیست، کمبود در $H_{service}$ ثبت و زمان‌بندی تا $H_{plan}$ ادامه می‌یابد. ۳۲ ساعت فقط یک مثال است و باید با تقویم واقعی و سیاست کارخانه تعیین شود.")
bullet("در بازبرنامه‌ریزی، مهلت توزین دو ساعته فقط برای Heavy Master1 با توزین باقی‌مانده اعمال می‌شود؛ Master2 آماده از Master1 نباید دوباره همان توزین را بگیرد.")
bullet("بازه‌های تعمیرات برنامه‌ریزی‌شده و توقف‌های جدید باید با شروع/پایان دقیق برای هر ماشین وارد شوند. ظرفیت صرفاً به‌صورت مجموع ساعت روزانه کافی نیست.")
bullet("هر $M$ بزرگ باید از کران معتبر زمان یا مقدار برای همان قید محاسبه و ثبت شود؛ عدد بی‌نهایت یا ثابت دلخواه مجاز نیست.")


heading("۳. مجموعه‌ها، داده‌ها و واحدها")
para("برای حفظ زبان فایل اصلی، $m$ میکسر، $c$ کامپاند و $p$ اولویت تولید است. فقط $r=(f,s,c)$ برای هویت مسیر/مرحله افزوده می‌شود؛ $f$ محصول Final است. بنابراین نمادهای اصلی $Q$، $X$، $Y$، $S$ و $E$ حفظ می‌شوند، اما اندیس مسیر به آن‌ها اضافه می‌شود تا کامپاند مشترک بین چند محصول مبهم نباشد.")
table(["نماد", "تعریف"], [
    (r"$M,\ C,\ F$", "میکسرها، کامپاندها و محصولات نهایی دارای تقاضا"),
    (r"$R,\ A^R$", "عملیات مسیر $r$ با هویت محصول، مرحله و کامپاند؛ یال‌های مجاز پیش‌نیازی"),
    (r"$P_r,\ W_m$", "اولویت‌های بالقوه عملیات و پنجره‌های مؤثر ماشین پس از کسر توقف سخت"),
    (r"$H_{service},\ H_{plan}$", "زمان سنجش تعهد مشتری و انتهای افق تولید/بازیابی؛ افق دوم از اول کوتاه‌تر نیست"),
    (r"$ConversionRatio_{u,v}$", "بچ عملیات بالادست لازم برای یک بچ پایین‌دست"),
    (r"$\gamma_r$", "بچ Final لازم برای یک واحد معادل محصول"),
    (r"$Mixingtime_{c,m}$", "ثانیه میکس هر بچ"),
    (r"$LoadUnload_{c,m}$", "فاصله بین بچ‌های یک اولویت"),
    (r"$Prep_{r,m}$", "آماده‌سازی ثابت همان اولویت"),
    (r"$L_{m,r},\ U_{m,r}$", "حداقل و حداکثر تعداد بچ اولویت فعال روی ماشین مجاز"),
    (r"$I_{c,k},\ RemainAge_{c,k}$", "مقدار بچ دسته موجودی اولیه و زمان آزادشدن آن پس از aging"),
    (r"$D_f$", "تقاضای Final"),
    (r"$ChangeoverTime_{i,j,m}$", "زمان تعویض وابسته به توالی؛ صورت عمومی‌تر از زمان ثابت فایل اصلی"),
], [6.2, 10.4])
para(r"هویت عملیات باید به مسیر وابسته باشد؛ یک کد کامپاند مشترک ممکن است خوراک چند محصول شود. نوع فیزیکی Master/Final از داده کامپاند خوانده می‌شود، نه از شماره مرحله. در معادله مدت، $t_{rm}=Mixingtime_{c_r,m}$ و $g_{rm}=LoadUnload_{c_r,m}$ است. شیفت برای تقویم و گزارش لازم است، ولی اندیس اجباریِ مقدار تولید نیست.")

heading("۴. متغیرهای تصمیم")
table(["متغیر", "معنا"], [
    (r"$Y_{r,p},\ X_{m,r,p},\ Q_{m,r,p}$", "فعال بودن اولویت، انتساب ماشین و مقدار صحیح بچ روی ماشین"),
    (r"$S_{r,p},\ E_{r,p},\ Z^{window}_{m,r,p,w}$", "شروع، پایان و انتخاب پنجره مؤثر"),
    ("$arc_{mij}$", "مجاورت مستقیم دو اولویت فعال روی ماشین"),
    (r"$F_{uv},\ f_{\ell j}$", "جریان ماده روی یال مسیر و تخصیص دسته موجودی/تولیدی به مصرف‌کننده"),
    (r"$A_{f,c},\ Q^{service}_{r,p}$", "تخصیص موجودی Final مشترک به محصول و مقدار تولید قابل اعتبار به خدمت"),
    (r"$short_{f,h},\ T_{r,p},\ C_{max}$", "کمبود محصول در checkpoint، دیرکرد و زمان پایان کل برنامه"),
], [6.2, 10.4])
para("$Y_{r,p}$ همان فعال بودن اولویت است که در فایل اولیه با $Y_{p,m}$ بیان شده بود؛ در این مدل اولویت به عملیات مسیر تعلق دارد و انتساب ماشین جداگانه با $X_{m,r,p}$ مشخص می‌شود. این تفاوت برای حفظ معنای مدل جدید ضروری است.")

heading("۵. قیود اصلی مدل")
heading("۵.۱. فعالیت، مقدار و ظرفیت اولویت", 2)
eq(r"\sum_{m\in M_r}X_{m,r,p}=Y_{r,p}")
eq(r"Q^{tot}_{r,p}=\sum_{m\in M_r}Q_{m,r,p}")
eq(r"L_{m,r}X_{m,r,p}\le Q_{m,r,p}\le U_{m,r}X_{m,r,p}")
eq(r"Q_{m,r,p}\in\mathbb Z_{\ge0}")
eq(r"Y_{r,p+1}\le Y_{r,p}\quad(p<|P_r|)")
para("کران U از سقف قاعده‌ای، طول بزرگ‌ترین پنجره قابل استفاده، زمان میکس/فاصله بچ و سقف تقاضا مشتق می‌شود. متغیر برای جفت عملیات/ماشین نامجاز ساخته نمی‌شود. فعال‌سازی متوالی فقط اسلات‌های خالی میانی را حذف می‌کند؛ ترتیب واقعی ماشین با arc تعیین می‌شود.")

heading("۵.۲. مدت، آزادسازی و پنجره دسترسی", 2)
eq(r"E_{r,p}-S_{r,p}=\sum_{m\in M_r}\big[(t_{rm}+g_{rm})Q_{m,r,p}+(Prep_{r,m}-g_{rm})X_{m,r,p}\big]")
eq(r"\sum_{w\in W_m}Z^{window}_{m,r,p,w}=X_{m,r,p}")
eq(r"S_{r,p}\ge a_{m,w}Z^{window}_{m,r,p,w}")
eq(r"E_{r,p}\le b_{m,w}+(H_{plan}-b_{m,w})(1-Z^{window}_{m,r,p,w})")
eq(r"S_{r,p}\ge release_r\,Y_{r,p}")
eq(r"0\le S_{r,p},E_{r,p}\le H_{plan}Y_{r,p}")
para("در مدت بالا، فاصله بین بچ‌ها به تعداد یک کمتر از تعداد بچ‌های اولویت فعال حساب می‌شود. پنجره‌های مؤثر از شیفت مجاز منهای توقف سخت ساخته می‌شوند؛ چند توقف نیز با همین روش پوشش می‌یابد. اگر extension انتخابی باشد، پایان پنجره باید به tier انتخاب‌شده وصل شود.")

heading("۵.۳. توالی و ستاپ", 2)
para("برای هر ماشین، arcهای source→اولین کار، کار→کار و آخرین کار→sink یک مسیر روی اولویت‌های فعال می‌سازند. هر اولویت فعال یک ورودی و یک خروجی دارد. رابطه زمانی زیر دورهای غیرممکن را حذف می‌کند:")
eq(r"S_j\ge E_i+ChangeoverTime_{i,j,m}-M^{seq}_{ijm}(1-arc_{mij})")
eq(r"M^{seq}_{ijm}=\max\{0,\overline E_i+ChangeoverTime_{i,j,m}-\underline S_j\}")
para(r"در اینجا $i$ و $j$ هر کدام یک اولویت مشخص از یک عملیات مسیر هستند. $ChangeoverTime_{i,j,m}$ از جفت کامپاند، ماشین و وضعیت تمیزکاری به دست می‌آید. کران بالا و پایین باید از پنجره، زمان آزادسازی، افق و مدت واقعی هر اولویت محاسبه شود.")

heading("۵.۴. جریان ماده، aging و موجودی مشترک", 2)
eq(r"F_{uv}=ConversionRatio_{u,v}\sum_{p\in P_v}Q^{tot}_{v,p}\qquad((u,v)\in A^R)")
eq(r"I^0_c+Q^{prod}_c-F^{out}_c-Q^{service,phys}_c=I^{end}_c\ge0")
eq(r"Q^{prod}_c=\sum_{r:\,comp(r)=c}\sum_{p\in P_r}Q^{tot}_{r,p}")
eq(r"F^{out}_c=\sum_{(u,v):\,comp(u)=c}F_{uv}")
eq(r"\sum_j f_{\ell j}\le q_\ell")
eq(r"f_{\ell j}>0\Rightarrow S_j\ge ready_\ell")
eq(r"ready_\ell=RemainAge_{c,k}\quad(\ell=(c,k)\in L^0_c)")
eq(r"ready_\ell=E_\ell+age_{comp(\ell)}\quad(\ell\in L^{prod})")
para("شرط جریان تجمیعی به‌تنهایی جلوی مصرف دوباره یا مصرف پیش از آماده‌شدن یک دسته را نمی‌گیرد؛ تخصیص منشأ به مقصد و قید زمانی برای هر لینک لازم است. اگر Final مشترک هم برای مشتری و هم برای مسیر دیگر استفاده شود، تخصیص آن باید از یک استخر فیزیکی مشترک کسر شود.")
eq(r"\sum_f A_{f,c}+I^{unallocated}_c=I^0_c")
eq(r"Q^{service}_{r,p}+Q^{outflow}_{r,p}\le Q^{tot}_{r,p}")

heading("۵.۵. خدمت مشتری، دو افق و دیرکرد", 2)
eq(r"short_{f,h}\ge D_{f,h}-A^{equiv}_f-F^{usable}_{f,h}")
eq(r"short_{f,h}\ge0")
eq(r"F^{usable}_{f,h}=\sum_{(r,p)\in Final(f)}Q^{usable}_{r,p,h}/\gamma_r")
eq(r"Q^{usable}_{r,p,h}>0\Rightarrow E_{r,p}+age_r\le h")
eq(r"T_{r,p}\ge E_{r,p}+age_r-due_f-M^{due}_{r,p}(1-Y_{r,p})")
eq(r"T_{r,p}\ge0")
eq(r"C_{max}\ge E_{r,p}\quad\forall(r,p)")
para("کمبود $H_{service}$ حتی اگر تولید در $H_{plan}$ تکمیل شود پاک نمی‌شود. بازیابی پس از سررسید جداگانه اندازه‌گیری می‌شود. کمبود باید به تقاضای Final متصل باشد؛ ایجاد تقاضای مصنوعی Master برای جبران ناتوانی تحویل Final، معنای خدمت مشتری را تغییر می‌دهد.")

heading("۶. قواعد عملیاتی و وضعیت اجرایی")
table(["قاعده", "صورت‌بندی/وضعیت"], [
    ("سقف لات", "BHLVX=۱۱؛ CIKUX و DIKUX جداگانه=۲۰؛ سه Final حساس=۸؛ سقف پیش‌فرض Final=۶۰. هر سقف با ظرفیت پنجره و ماشین مجاز قطع می‌شود."),
    ("فاصله Final حساس", "برای GIKUW/GILUW/GJKVW اگر دو لات فعال باشند، فاصله ۷۲۰۰ ثانیه بین پایان قبلی و شروع بعدی لازم است. در exact-v6 فعلی این قید هنوز پیاده نشده است."),
    ("Final/Rework→Master روی B", "دو بچ ZFLAP در زمان ستاپ جفت‌کار مستقیم لحاظ شده است؛ ثبت فیزیکی/مصرف پاک‌کننده نیازمند قرارداد جداست."),
    ("FCQRW و ZFLAP", "FCQRW قبل CCQRW/CKUW روی B و ZFLAP بعد AHSUW/AHTUW روی C در کد به‌صورت زمان ثابت داخل اولویت منظور می‌شوند؛ زمان جایگزین رهگیری ماده نیست."),
    ("Line Rework", "در مسیر قدیمی درخواست به ۳۰٪ موجودی + main_compound_planned_batches بریده می‌شود؛ exact-v6 درخواست مثبت را رد می‌کند."),
    ("توزین Heavy", "release باقیمانده توزین فقط برای Master1 سنگین در replan؛ وضعیت heavy و reset شدن با Master2 روی توالی مدل می‌شود."),
    ("شیفت و توقف", "توقف سخت از پنجره مؤثر کسر می‌شود. extension با tier و هزینه همان tier مدل می‌شود؛ هزینه لزوماً به ازای هر دقیقه اضافه نیست."),
], [4.2, 12.4])
para("قید فاصله Final حساس برای دو لات فعال، حتی روی دو ماشین، به ترتیب واقعی نیاز دارد. در هر جهت، زمان شروع لات بعدی باید دست‌کم ۷۲۰۰ ثانیه پس از پایان قبلی باشد. برای غیرفعال‌سازی باید کران همان جفت از زمان‌های معتبر محاسبه شود.")
eq(r"b_{ij}+b_{ji}\ge Y_i+Y_j-1")
eq(r"b_{ij}\le Y_i,\ b_{ij}\le Y_j")
eq(r"b_{ji}\le Y_i,\ b_{ji}\le Y_j")
eq(r"S_j\ge E_i+7200-M^{sep}_{ij}(1-b_{ij})")
eq(r"S_i\ge E_j+7200-M^{sep}_{ji}(1-b_{ji})")

heading("۷. تابع هدف و مرز ادعای بهینگی")
para("برای دامنه exact-v6، معیارها مرحله‌ای و با بستن مقدار مرحله قبلی به ترتیب زیر کمینه می‌شوند. این ترتیب با سند fixed-job قدیمی که ۱۳ مرحله و بدون recovery داشت یکی نیست:")
table(["مرحله", "معیار"], [
    ("۱–۳", "کمبود کل $H_{service}$؛ بیشینه نسبت کمبود؛ مساحت کمبود در checkpointهای بازیابی (تقریب انتهای راست)"),
    ("۴–۶", "منفی سود تولید قابل استفاده تا $H_{plan}$؛ دیرکرد Final؛ هزینه tier تمدید شیفت"),
    ("۷–۱۰", "بچ‌های انتساب اضطراری؛ بچ‌های آلودگی C؛ نقض relief توزین؛ همجواری سنگین"),
    ("۱۱–۱۴", "تغییر ماشین نسبت به baseline؛ انحراف شروع؛ زمان ستاپ؛ makespan"),
], [3.1, 13.5])
eq(r"\min_{lex}(Z_1,Z_2,Z_3,\ldots,Z_{14})")
eq(r"Z_1=\sum_f short_{f,H_{service}}")
eq(r"Z_2=\max_{f:D_f>0}short_{f,H_{service}}/D_f")
eq(r"Z_3=\sum_{h>H_{service}}\Delta_h\sum_f short_{f,h}\quad\text{(checkpoint right endpoint)}")
para("ادعای OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6 فقط به مراحل بسته‌شده مدل checkpoint مربوط است؛ بهینگی انتگرال پیوسته کمبود یا همه سیاست‌های کارخانه را اثبات نمی‌کند. برای انصاف، محصول با $D_f=0$ از کسر حذف می‌شود.")

heading("۸. موارد باز برای تأیید کارخانه و توسعه")
bullet("دامنه فاصله ۱۲۰ دقیقه سه Final حساس و زمان مبنای آن باید تأیید شود. همچنین روشن شود آیا شستشو بچ واقعی با ثبت موجودی و گزارش است یا صرفاً زمان ظرفیت را می‌گیرد.")
bullet("وضعیت running WIP، مواد خام، QC، اپراتور و پالت باید به‌صورت داده و ظرفیت مستقل تعریف شود؛ در مدل فعلی کامل نیست.")
bullet("قاعده ۳۰٪ Line Rework و امکان اضطراری B باید به قرارداد exact-v6 وصل شوند؛ افق بازیابی، هزینه tierهای شیفت و ماتریس ستاپ نیز به تأیید کارخانه نیاز دارند.")

for p in doc.paragraphs:
    if p._p.find(qn("m:oMathPara")) is None:
        rtl(p)
for t in doc.tables:
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                rtl(p)

doc.save(OUTPUT)
print(OUTPUT)
