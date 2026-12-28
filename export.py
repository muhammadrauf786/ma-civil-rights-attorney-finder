"""
export.py – Export final attorney leads to CSV and XLSX
"""

import os
import csv
import json
import logging
from typing import List, Dict

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from config import CSV_COLUMNS, CSV_OUTPUT, XLSX_OUTPUT, OUTPUT_DIR

logger = logging.getLogger(__name__)


def _ensure_output_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def _clean_record(rec: Dict) -> Dict:
    """Ensure all required columns exist with at least empty strings."""
    out = {}
    for col in CSV_COLUMNS:
        val = rec.get(col, "")
        out[col] = str(val).strip() if val is not None else ""
    return out


def export_csv(records: List[Dict], path: str = CSV_OUTPUT) -> str:
    _ensure_output_dir()
    cleaned = [_clean_record(r) for r in records]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(cleaned)
    logger.info(f"CSV exported: {path} ({len(cleaned)} rows)")
    return path


def export_xlsx(records: List[Dict], path: str = XLSX_OUTPUT) -> str:
    _ensure_output_dir()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Boston Attorneys"

    # ── Header style ─────────────────────────────────────────────
    hdr_fill  = PatternFill("solid", fgColor="1F3A5F")   # dark navy
    hdr_font  = Font(bold=True, color="FFFFFF", size=11)
    hdr_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin      = Side(style="thin", color="CCCCCC")
    border    = Border(left=thin, right=thin, top=thin, bottom=thin)

    for col_idx, col_name in enumerate(CSV_COLUMNS, 1):
        cell = ws.cell(row=1, column=col_idx, value=col_name.replace("_", " "))
        cell.fill  = hdr_fill
        cell.font  = hdr_font
        cell.alignment = hdr_align
        cell.border = border

    # ── Data rows ────────────────────────────────────────────────
    alt_fill = PatternFill("solid", fgColor="F0F4FA")   # light blue-grey
    for row_idx, rec in enumerate(records, 2):
        cleaned = _clean_record(rec)
        fill = alt_fill if row_idx % 2 == 0 else None
        for col_idx, col_name in enumerate(CSV_COLUMNS, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=cleaned[col_name])
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=False)
            if fill:
                cell.fill = fill
            # Hyperlink for Website
            if col_name == "Website" and cleaned[col_name].startswith("http"):
                cell.hyperlink = cleaned[col_name]
                cell.font = Font(color="0563C1", underline="single")
            # Color-code Email_Status
            if col_name == "Email_Status":
                status = cleaned[col_name]
                if status == "valid":
                    cell.font = Font(color="006400", bold=True)
                elif status in ("invalid_syntax", "no_mx", "smtp_fail"):
                    cell.font = Font(color="CC0000")
                elif status in ("unverifiable", "valid_syntax_mx"):
                    cell.font = Font(color="B8860B")

    # ── Auto-fit column widths ───────────────────────────────────
    col_widths = {
        "Name": 25, "Firm": 30, "Email": 30, "Email_Status": 14,
        "Phone": 16, "Website": 35, "Address": 35,
        "Practice_Areas": 35, "Federal_Experience": 18,
        "Years_Experience": 14, "Rating": 8, "Review_Count": 12,
        "Source": 14, "Notes": 40,
    }
    for col_idx, col_name in enumerate(CSV_COLUMNS, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = col_widths.get(col_name, 20)

    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"             # freeze header row
    ws.auto_filter.ref = ws.dimensions  # enable auto-filter

    # ── Safe Save (Handle PermissionError if file is open) ───────
    final_path = path
    counter = 1
    base, ext = os.path.splitext(path)
    
    while True:
        try:
            wb.save(final_path)
            break
        except PermissionError:
            final_path = f"{base}_{counter}{ext}"
            counter += 1
            if counter > 100: # safety break
                logger.error("Could not save Excel after 100 attempts. Please close the file!")
                return path
                
    logger.info(f"XLSX exported: {final_path} ({len(records)} rows)")
    return final_path


def print_stats(records: List[Dict]):
    total    = len(records)
    with_email  = sum(1 for r in records if r.get("Email"))
    with_phone  = sum(1 for r in records if r.get("Phone"))
    federal_yes = sum(1 for r in records if r.get("Federal_Experience") == "Yes")
    valid_email = sum(1 for r in records if r.get("Email_Status") == "valid")

    print("\n" + "═" * 55)
    print("  📊  EXPORT SUMMARY – Boston Federal Attorneys")
    print("═" * 55)
    print(f"  Total leads          : {total:>6,}")
    print(f"  With Email           : {with_email:>6,}  ({with_email/max(total,1)*100:.1f}%)")
    print(f"  Valid Email (SMTP)   : {valid_email:>6,}  ({valid_email/max(total,1)*100:.1f}%)")
    print(f"  With Phone           : {with_phone:>6,}  ({with_phone/max(total,1)*100:.1f}%)")
    print(f"  Federal Exp. = Yes   : {federal_yes:>6,}  ({federal_yes/max(total,1)*100:.1f}%)")
    print("═" * 55 + "\n")


def export_all(records: List[Dict]):
    """Run CSV + XLSX export and print stats."""
    csv_path  = export_csv(records)
    xlsx_path = export_xlsx(records)
    print_stats(records)
    print(f"  📁 CSV  → {csv_path}")
    print(f"  📁 XLSX → {xlsx_path}\n")
    return csv_path, xlsx_path


def export_dashboard(records: List[Dict], path: str = None) -> str:
    """Generates a premium HTML dashboard for real-time lead inspection."""
    _ensure_output_dir()
    if path is None:
        path = os.path.join(OUTPUT_DIR, "dashboard.html")
    
    total = len(records)
    with_email = sum(1 for r in records if r.get("Email"))
    with_phone = sum(1 for r in records if r.get("Phone"))
    
    # Relative path for the Excel file (since both are in output/)
    excel_file = os.path.basename(XLSX_OUTPUT)
    
    html_template = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Lawyer Leads Dashboard</title>
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
        <style>
            :root {{
                --bg: #0f172a; --card: #1e293b; --accent: #38bdf8; --text: #f1f5f9; --muted: #94a3b8;
            }}
            body {{ font-family: 'Inter', sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 20px; }}
            .container {{ max-width: 1400px; margin: 0 auto; }}
            .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 30px; flex-wrap: wrap; gap: 20px; }}
            .header-info {{ display: flex; flex-direction: column; }}
            .download-btn {{ 
                background: #0284c7; color: white; padding: 10px 20px; border-radius: 8px; 
                text-decoration: none; font-weight: 600; font-size: 0.9rem; transition: 0.3s;
                display: flex; align-items: center; gap: 8px;
            }}
            .download-btn:hover {{ background: #0ea5e9; transform: translateY(-2px); }}
            .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 20px; margin-bottom: 30px; }}
            .stat-card {{ background: var(--card); padding: 20px; border-radius: 12px; border: 1px solid #334155; text-align: center; }}
            .stat-card h3 {{ margin: 0; color: var(--muted); font-size: 0.9rem; text-transform: uppercase; }}
            .stat-card .val {{ font-size: 2rem; font-weight: 700; color: var(--accent); margin: 10px 0; }}
            .search-box {{ width: 100%; padding: 12px; border-radius: 8px; border: 1px solid #334155; background: #0f172a; color: white; margin-bottom: 20px; font-size: 1rem; }}
            table {{ width: 100%; border-collapse: collapse; background: var(--card); border-radius: 12px; overflow: hidden; }}
            th {{ background: #334155; padding: 15px; text-align: left; font-size: 0.85rem; text-transform: uppercase; color: var(--muted); }}
            td {{ padding: 15px; border-bottom: 1px solid #334155; font-size: 0.9rem; }}
            tr:hover {{ background: #1e293b; }}
            .badge {{ padding: 4px 8px; border-radius: 4px; font-size: 0.75rem; font-weight: 600; background: #0ea5e9; color: white; }}
            a {{ color: var(--accent); text-decoration: none; }}
            .live-indicator {{ display: flex; align-items: center; gap: 8px; font-size: 0.8rem; color: #10b981; }}
            .dot {{ width: 8px; height: 8px; background: #10b981; border-radius: 50%; animation: pulse 1.5s infinite; }}
            @keyframes pulse {{ 0% {{ opacity: 1; }} 50% {{ opacity: 0.3; }} 100% {{ opacity: 1; }} }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="header-info">
                    <h1>⚖️ MA Civil Rights Leads</h1>
                    <div class="live-indicator"><div class="dot"></div> LIVE DASHBOARD (Last updated {time.strftime('%H:%M:%S')})</div>
                </div>
                <a href="{excel_file}" class="download-btn">📥 Download Excel (.xlsx)</a>
            </div>
            
            <div class="stats">
                <div class="stat-card"><h3>Total Discovered</h3><div class="val">{total}</div></div>
                <div class="stat-card"><h3>With Email</h3><div class="val">{with_email}</div></div>
                <div class="stat-card"><h3>With Phone</h3><div class="val">{with_phone}</div></div>
            </div>

            <input type="text" id="searchInput" class="search-box" placeholder="Search by name, firm, or practice area..." onkeyup="filterTable()">

            <table id="leadsTable">
                <thead>
                    <tr>
                        <th>Name</th>
                        <th>Firm</th>
                        <th>Phone</th>
                        <th>Email</th>
                        <th>Practice Area</th>
                        <th>Source</th>
                    </tr>
                </thead>
                <tbody>
    """
    
    for r in records:
        email = r.get('Email', '-')
        phone = r.get('Phone', '-')
        site = r.get('Website', '#')
        html_template += f"""
                    <tr>
                        <td><b><a href="{site}" target="_blank">{r.get('Name', 'Unknown')}</a></b></td>
                        <td>{r.get('Firm', '-')}</td>
                        <td>{phone}</td>
                        <td style="color: {('#38bdf8' if r.get('Email') else '#94a3b8')}">{email}</td>
                        <td><span class="badge">{r.get('Practice_Areas', 'Civil Rights')}</span></td>
                        <td style="color: #94a3b8; font-size: 0.8rem;">{r.get('Source', 'Google')}</td>
                    </tr>
        """
    
    html_template += """
                </tbody>
            </table>
        </div>
        <script>
            function filterTable() {
                let input = document.getElementById("searchInput");
                let filter = input.value.toUpperCase();
                let table = document.getElementById("leadsTable");
                let tr = table.getElementsByTagName("tr");
                for (let i = 1; i < tr.length; i++) {
                    let text = tr[i].textContent || tr[i].innerText;
                    tr[i].style.display = text.toUpperCase().indexOf(filter) > -1 ? "" : "none";
                }
            }
        </script>
    </body>
    </html>
    """
    
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_template)
    return path


if __name__ == "__main__":
    import sys
    import json
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) < 2:
        print("Usage: python export.py --input output/checkpoint.json")
        sys.exit(1)
    with open(sys.argv[sys.argv.index("--input") + 1], encoding="utf-8") as f:
        data = json.load(f)
    export_all(data)
