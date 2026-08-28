"""
Step 5: Assemble final rows (scraped identity + key dates + extracted stats) and write a NEW
review workbook 'Broadway_Plan_Tracker_AUTO.xlsx' mirroring the tracker's 68 columns.
- 'Stall' is written as a LIVE Excel formula (elapsed-days-at-current-stage), not a frozen number.
- Excel serial dates are written as real dates.
This NEVER touches the original .xlsb. (Production option: xlwings into a new sheet of the live book.)
"""
import os, json, datetime
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font

HERE=os.path.dirname(os.path.abspath(__file__))

COLUMNS = ['Plan','Area','Address','Current Zoning','Proposed Zoning','Asset Class','Developer',
 'Developer Tier','Architect','Rezoning Application','UDP','Referral to Public Hearing','Public Hearing',
 'Rezoning Approval','DP Application','Stall','Prior-to Letter','DP Issued','Demo Permit Application',
 'Demo Permit Issued','Site Area (sf)','Total GFA (sf)','FSR','FSR Area (sf)','Height (Storeys)',
 'Total Market Rental Units','Market Rental Studios','Market Rental 1 Bedroom','Market Rental 2 Bedroom',
 'Market Rental 3 Bedroom','Market Rental 4 Bedroom','Market Rental TH','Total Non-Market Rental Units',
 'Non-Market Rental Studio','Non-Market Rental 1 Bedroom','Non-Market Rental 2 Bedroom','Non-Market Rental 3 Bedroom',
 'Non-Market Rental 4 Bedroom','Total Supportive Housing Units','Supportive Studios','Supportive 1 Bedroom',
 'Supportive 2 Bedroom','Supportive 3 Bedroom','Supportive TH','Total Strata Residential Units','Strata Studio',
 'Strata 1 Bedroom','Strata 2 Bedroom','Strata 3 Bedroom','Strata TH','Total Seniors Housing Units',
 'Long Term Care Units','Assisted Living Units','Independent Living Units','Total Live-Work Units','Total Hotel Units',
 'Total Commercial Area','Grocery Store Area','Childcare Area','Retail Commercial Area','Total Office Area',
 'Total Civic Area','Total Industrial Area','Total Institutional Area','Parking Stalls','Bike Stalls','Reference']

# columns whose date should render as a date
DATE_COLS=['Rezoning Application','UDP','Referral to Public Hearing','Public Hearing','Rezoning Approval',
 'DP Application','Prior-to Letter','DP Issued','Demo Permit Application','Demo Permit Issued']

def col_letter(name): return get_column_letter(COLUMNS.index(name)+1)

def stall_formula(rownum):
    ra=col_letter('Rezoning Approval'); dpa=col_letter('DP Application'); rz=col_letter('Rezoning Application')
    r=rownum
    # date subtraction (not DAYS()) — DAYS is a post-2007 "future function" that openpyxl writes without
    # the _xlfn. prefix, which makes Excel show #NAME?. Subtracting dates gives the same elapsed-days number.
    return (f"=IF({ra}{r}>0,IF({dpa}{r}>0,{dpa}{r}-{ra}{r},TODAY()-{ra}{r}),"
            f"IF({rz}{r}>0,TODAY()-{rz}{r},\"\"))")

def build_rows():
    manifest={m['slug']:m for m in json.load(open(os.path.join(HERE,'manifest.json'),encoding='utf-8'))}
    exdir=os.path.join(HERE,'extracted')
    rows=[]
    for slug,m in manifest.items():
        exf=os.path.join(exdir,slug+'.json')
        ex=json.load(open(exf,encoding='utf-8')) if os.path.exists(exf) else {}
        row={'Plan':'Broadway Plan','Address':m['address'],'Reference':m['url']}
        for f in COLUMNS:
            if f in ex and ex[f] is not None: row[f]=ex[f]
        rows.append(row)
    return rows

def main():
    rows=build_rows()
    wb=Workbook(); ws=wb.active; ws.title='Data_Auto'
    ws.append(COLUMNS)
    for i,row in enumerate(rows, start=2):
        out=[]
        for c in COLUMNS:
            if c=='Stall': out.append(stall_formula(i))
            else: out.append(row.get(c))
        ws.append(out)
    # Reference column -> clickable hyperlink
    link_font = Font(color='0563C1', underline='single'); ref_ci = COLUMNS.index('Reference') + 1
    for r in range(2, len(rows) + 2):
        cell = ws.cell(r, ref_ci)
        if isinstance(cell.value, str) and cell.value.startswith('http'):
            cell.hyperlink = cell.value; cell.font = link_font
    out=os.path.join(HERE,'Broadway_Plan_Tracker_AUTO.xlsx')
    wb.save(out)
    print("WROTE", out, "with", len(rows), "rows")

if __name__=='__main__':
    main()
