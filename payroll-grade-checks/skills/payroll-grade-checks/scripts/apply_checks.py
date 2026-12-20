#!/usr/bin/env python3
"""בקרות דור ודרגה בקובץ שכר חודשי (openpyxl).

מוסיף לגיליון העובדים שלוש עמודות בקרה עם נוסחות חיות:
  1. דור צפוי לפי תאריך קליטה (מתוך הגיליון "טבלת דורות").
  2. אי התאמה בין הדור המדווח לדור הצפוי.
  3. דרגה מחוץ לסולם (מתוך הגיליון "טבלת סולמות").

אם גיליונות הפרמטרים חסרים, נוצרות תבניות ריקות למילוי מתוך ההסכמים.
הקובץ המקורי אינו נדרס: הפלט נשמר בקובץ חדש.

שימוש:
  python3 apply_checks.py input.xlsx [-o output.xlsx] [--sheet עובדים]
         [--col-date X] [--col-dor X] [--col-grade X] [--col-dirug X]
         [--header-row 1]
"""
import argparse
import re
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import column_index_from_string, get_column_letter

GEN_SHEET = "טבלת דורות"
SCALE_SHEET = "טבלת סולמות"
TABLE_END = 1000  # שורה אחרונה בטבלאות הפרמטרים

GEN_HEADERS = ["דירוג / הסכם", "מתאריך קליטה", "עד תאריך קליטה", "דור",
               "מקור (הסכם, סעיף, עמוד)"]
SCALE_HEADERS = ["דירוג / הסכם", "דור", "דרגה מותרת", "מקור (הסכם, סעיף, עמוד)"]

# כותרות אפשריות לכל שדה. ההתאמה לפי הכלה, אחרי הסרת רווחים מיותרים.
SYNONYMS = {
    "date": ["תאריך קליטה", "תאריך תחילת עבודה", "תחילת עבודה", "תאריך כניסה",
             "מועד קליטה"],
    "dor": ["דור"],
    "grade": ["דרגה"],
    "dirug": ["דירוג", "סולם", "הסכם קיבוצי", "הסכם"],
}
# כותרות שמכילות מילת מפתח אבל אינן השדה המבוקש
EXCLUDE = {
    "dor": ["צפוי", "אי התאמת", "אי התאמה"],
    "grade": ["מחוץ", "דרגת שכר מינימום", "ותק בדרגה", "תאריך"],
    "dirug": ["תאריך"],
}

FLAG_FONT = Font(name="David", size=12, bold=True, color="C00000")
BODY_FONT = Font(name="David", size=12)
HEAD_FONT = Font(name="David", size=12, bold=True)
HEAD_FILL = PatternFill("solid", fgColor="DDEBF7")
RTL = Alignment(horizontal="right", vertical="center", readingOrder=2,
                wrap_text=True)


def norm_header(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()


def find_employee_sheet(wb, name):
    if name:
        if name not in wb.sheetnames:
            sys.exit(f"שגיאה: הגיליון '{name}' לא נמצא. גיליונות: {wb.sheetnames}")
        return wb[name]
    for ws in wb.worksheets:
        if "עובד" in ws.title:
            return ws
    return wb.worksheets[0]


def locate_columns(ws, header_row, overrides):
    headers = {c: norm_header(ws.cell(header_row, c).value)
               for c in range(1, ws.max_column + 1)}
    found, problems = {}, []
    for key, words in SYNONYMS.items():
        if overrides.get(key):
            found[key] = column_index_from_string(overrides[key])
            continue
        hits = []
        for c, h in headers.items():
            if not h or h.startswith("ב") and re.match(r"^ב\d+:", h):
                continue
            if any(x in h for x in EXCLUDE.get(key, [])):
                continue
            if any(w in h for w in words):
                hits.append(c)
        if len(hits) == 1:
            found[key] = hits[0]
        elif len(hits) > 1:
            # עדיפות לכותרת שזהה בדיוק לאחת המילים
            exact = [c for c in hits if headers[c] in words]
            if len(exact) == 1:
                found[key] = exact[0]
            else:
                problems.append(f"{key}: כמה עמודות מתאימות "
                                f"{[get_column_letter(c) + '=' + headers[c] for c in hits]}")
        elif key != "dirug":
            problems.append(f"{key}: לא נמצאה עמודה ({' / '.join(words)})")
    return found, headers, problems


def last_data_row(ws, header_row, cols):
    last = header_row
    for r in range(header_row + 1, ws.max_row + 1):
        if any(ws.cell(r, c).value not in (None, "") for c in cols):
            last = r
    return last


def ensure_param_sheets(wb):
    created = []
    for title, heads, widths in ((GEN_SHEET, GEN_HEADERS, [22, 16, 16, 10, 40]),
                                 (SCALE_SHEET, SCALE_HEADERS, [22, 10, 14, 40])):
        if title in wb.sheetnames:
            continue
        ws = wb.create_sheet(title)
        ws.sheet_view.rightToLeft = True
        for i, (h, w) in enumerate(zip(heads, widths), start=1):
            cell = ws.cell(1, i, h)
            cell.font, cell.fill, cell.alignment = HEAD_FONT, HEAD_FILL, RTL
            ws.column_dimensions[get_column_letter(i)].width = w
        for r in range(2, 201):
            for i in range(1, len(heads) + 1):
                ws.cell(r, i).font = BODY_FONT
                ws.cell(r, i).alignment = RTL
        if title == GEN_SHEET:
            for r in range(2, 201):
                ws.cell(r, 2).number_format = "dd/mm/yyyy"
                ws.cell(r, 3).number_format = "dd/mm/yyyy"
        created.append(title)
    return created


def rng(sheet, col):
    return f"'{sheet}'!${col}$2:${col}${TABLE_END}"


def norm_dor(expr):
    """נרמול דור: הסרת המילה 'דור', גרש, גרשיים ורווחים."""
    e = f"TRIM({expr}&\"\")"
    for s in ("דור", "'", "׳", '""', "״", " "):
        e = f'SUBSTITUTE({e},"{s}","")'
    return e


def formulas(r, c_date, c_dor, c_grade, c_dirug, c_exp):
    d = f"{c_date}{r}"
    dirug = f"TRIM({c_dirug}{r}&\"\")" if c_dirug else '""'
    gA, gB, gC, gD = (rng(GEN_SHEET, x) for x in "ABCD")
    date_ok = f"({gB}<={d})*((({gC}=\"\")+({gC}>={d}))>0)*(TRIM({gD}&\"\")<>\"\")"
    spec = f"(TRIM({gA}&\"\")={dirug})*(TRIM({gA}&\"\")<>\"\")*{date_ok}"
    gen = f"(TRIM({gA}&\"\")=\"\")*{date_ok}"
    exp = (
        f'=IF(TRIM({d}&"")="","",IF(NOT(ISNUMBER({d})),"! תאריך קליטה לא תקין",'
        f'IF(SUMPRODUCT({spec})=1,LOOKUP(2,1/({spec}),{gD}),'
        f'IF(SUMPRODUCT({spec})>1,"! כפילות בטבלת דורות",'
        f'IF(SUMPRODUCT({gen})=1,LOOKUP(2,1/({gen}),{gD}),'
        f'IF(SUMPRODUCT({gen})>1,"! כפילות בטבלת דורות","! לא נמצא בטבלת דורות"))))))'
    )
    e = f"{c_exp}{r}"
    rep = f"{c_dor}{r}"
    mismatch = (
        f'=IF(OR({e}="",LEFT({e},1)="!"),"",'
        f'IF(TRIM({rep}&"")="","דור לא דווח",'
        f'IF({norm_dor(rep)}<>{norm_dor(e)},"אי התאמה: דווח "&TRIM({rep}&"")&", צפוי "&{e},"")))'
    )
    sA, sB, sC = (rng(SCALE_SHEET, x) for x in "ABC")
    g = f"{c_grade}{r}"
    # הדור שלפיו בודקים את הסולם: המדווח, ואם חסר – הצפוי
    dor_used = (f'IF(TRIM({rep}&"")<>"",{norm_dor(rep)},'
                f'IF(LEFT({e}&" ",1)="!","",{norm_dor(e)}))')
    match_dirug = f"((TRIM({sA}&\"\")={dirug})+(TRIM({sA}&\"\")=\"\")>0)"
    match_dor = f"((TRIM({sB}&\"\")=\"\")+({norm_dor(sB)}={dor_used})>0)"
    has_scale = f"SUMPRODUCT({match_dirug}*{match_dor}*(TRIM({sC}&\"\")<>\"\"))"
    in_scale = f"SUMPRODUCT({match_dirug}*{match_dor}*(TRIM({sC}&\"\")=TRIM({g}&\"\")))"
    grade = (
        f'=IF(TRIM({g}&"")="","",IF({has_scale}=0,"! סולם לא מוגדר בטבלה",'
        f'IF({in_scale}=0,"מחוץ לסולם","")))'
    )
    return exp, mismatch, grade


def next_check_number(headers):
    nums = [int(m.group(1)) for h in headers.values()
            if (m := re.match(r"^ב(\d+):", h))]
    return max(nums) + 1 if nums else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--sheet")
    ap.add_argument("--header-row", type=int, default=1)
    for k in ("date", "dor", "grade", "dirug"):
        ap.add_argument(f"--col-{k}")
    a = ap.parse_args()

    src = Path(a.input)
    out = Path(a.output) if a.output else src.with_name(f"{src.stem}_בקרת_דור_דרגה{src.suffix}")
    keep_vba = src.suffix.lower() == ".xlsm"
    wb = load_workbook(src, keep_vba=keep_vba)
    ws = find_employee_sheet(wb, a.sheet)
    hr = a.header_row

    overrides = {k: getattr(a, f"col_{k}") for k in ("date", "dor", "grade", "dirug")}
    cols, headers, problems = locate_columns(ws, hr, overrides)
    if problems:
        print("עצירה: לא ניתן לזהות עמודות באופן חד-משמעי:")
        for p in problems:
            print("  -", p)
        print("הרץ שוב עם --col-date / --col-dor / --col-grade / --col-dirug.")
        sys.exit(2)

    L = {k: get_column_letter(v) for k, v in cols.items()}
    last = last_data_row(ws, hr, list(cols.values()))

    # עמודות יעד: שימוש בכותרות קיימות של הסקיל, אחרת הוספה בסוף
    titles = ["דור צפוי לפי תאריך קליטה", "אי התאמת דור", "דרגה מחוץ לסולם"]
    existing = {}
    for c, h in headers.items():
        for t in titles:
            if h.endswith(t) and re.match(r"^ב\d+:", h):
                existing[t] = c
    n = next_check_number(headers)
    col = max([c for c, h in headers.items() if h] or [0]) + 1
    target = {}
    for t in titles:
        if t in existing:
            target[t] = existing[t]
        else:
            target[t] = col
            ws.cell(hr, col, f"ב{n}: {t}")
            n += 1
            col += 1
        cell = ws.cell(hr, target[t])
        cell.font, cell.fill, cell.alignment = HEAD_FONT, HEAD_FILL, RTL
        ws.column_dimensions[get_column_letter(target[t])].width = 26

    # בדיקת דריסה: תא יעד עם ערך שאינו נוסחה של הסקיל
    for t, c in target.items():
        for r in range(hr + 1, last + 1):
            v = ws.cell(r, c).value
            if v not in (None, "") and not (isinstance(v, str) and v.startswith("=")):
                sys.exit(f"עצירה: בעמודה {get_column_letter(c)} ({t}) קיימים נתונים "
                         f"שאינם נוסחות (שורה {r}). לא נדרס דבר.")

    created = ensure_param_sheets(wb)
    c_exp = get_column_letter(target[titles[0]])
    for r in range(hr + 1, last + 1):
        f1, f2, f3 = formulas(r, L["date"], L["dor"], L["grade"], L.get("dirug"), c_exp)
        for t, f in zip(titles, (f1, f2, f3)):
            cell = ws.cell(r, target[t], f)
            cell.font = BODY_FONT if t == titles[0] else FLAG_FONT
            cell.alignment = RTL
    ws.sheet_view.rightToLeft = True
    wb.save(out)

    print(f"גיליון: {ws.title} | שורות {hr + 1}-{last}")
    print("עמודות מקור: " + ", ".join(f"{k}={v}" for k, v in L.items()))
    if "dirug" not in L:
        print("הערה: לא נמצאה עמודת דירוג; ייעשה שימוש רק בשורות טבלה שבהן עמודת הדירוג ריקה.")
    print("עמודות בקרה: " + ", ".join(f"{get_column_letter(c)}={t}" for t, c in target.items()))
    if created:
        print("נוצרו תבניות ריקות למילוי מתוך ההסכמים: " + ", ".join(created))
    print(f"נשמר: {out}")


if __name__ == "__main__":
    main()
