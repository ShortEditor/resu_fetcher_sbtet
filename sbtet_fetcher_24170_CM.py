import csv
import time
import os
import requests
# pyrefly: ignore [missing-import]
from bs4 import BeautifulSoup

filename      = "./result_24170_CM.csv"
droppers_list = []

start_roll_no  = 2
end_roll_no    = 60
branch_code    = 'CM'
clg_code       = '24170'
SEMESTER_VALUE = '4SEM'  # 1YR | 2SEM | 3SEM | 4SEM | 5SEM

# Custom PIN list (optional). If non-empty, the script will ONLY fetch these PINs.
# Set to empty list [] to use the college/roll range instead.
PIN_LIST = []

# Extra individual PINs to always append to the fetch list (e.g. from other colleges)
EXTRA_PINS = ['24057-CM-006','24382-AIM-006']

URL = "https://sbtet.ap.gov.in/APSBTET/gradeWiseResults.xls"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/148.0 Safari/537.36",
    "Referer": URL,
    "Origin": "https://sbtet.ap.gov.in",
}

# ── Build target PIN list ─────────────────────────────────────────────────────
if PIN_LIST:
    target_pins = PIN_LIST.copy()
else:
    target_pins = []
    for i in range(start_roll_no, end_roll_no + 1):
        if i < 10:
            target_pins.append(f"{clg_code}-{branch_code}-00{i}")
        elif i < 100:
            target_pins.append(f"{clg_code}-{branch_code}-0{i}")
        else:
            target_pins.append(f"{clg_code}-{branch_code}-{i}")

for ep in EXTRA_PINS:
    if ep not in target_pins:
        target_pins.append(ep)

# ── Skip already-fetched PINs ─────────────────────────────────────────────────
file_exists = os.path.exists(filename) and os.path.getsize(filename) > 0

existing_pins = set()
if file_exists:
    try:
        with open(filename, "r", encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader, None)  # skip header
            for row in reader:
                if row:
                    existing_pins.add(row[0].strip())
    except Exception as e:
        print(f"Warning: Could not read existing CSV: {e}")

original_count = len(target_pins)
if not PIN_LIST:
    target_pins = [p for p in target_pins if p not in existing_pins]
skipped_count = original_count - len(target_pins)

# ── CSV header state ──────────────────────────────────────────────────────────
# We discover subject codes from the first successful fetch and write the header
# dynamically so that real paper codes (501, 502, …) appear as column names.
# Format: PIN, NAME, BRANCH, <CODE>_EXT, <CODE>_INT, <CODE>_TOT, …, GRAND_TOTAL, GPA, STATUS
header_written = file_exists   # if file already exists we assume header is there

def parse_result(html: str):
    """
    Parse SBTET gradeWiseResults HTML and return a dict with:
      pin, name, branch,
      subjects: [{'code': '501', 'ext': '80', 'int': '20', 'tot': '100'}, …],
      grand_total, gpa, status
    Returns None if printDiv is not found.
    """
    soup      = BeautifulSoup(html, 'html.parser')
    print_div = soup.find('div', id='printDiv')
    if not print_div:
        return None

    data = {
        'pin': '', 'name': '', 'branch': '', 'month_year': '',
        'subjects': [],
        'grand_total': '', 'gpa': '', 'status': ''
    }

    rows = print_div.find_all('tr')
    for row in rows:
        th      = row.find('th')
        all_tds = row.find_all('td')
        if not th or not all_tds:
            continue

        th_text = th.get_text(strip=True)
        td_text = all_tds[0].get_text(strip=True)

        if th_text == 'PIN':
            data['pin'] = td_text
        elif th_text == 'Name':
            data['name'] = td_text
        elif th_text == 'Branch Name':
            data['branch'] = td_text
        elif th_text == 'Grand Total':
            data['grand_total'] = td_text
        elif th_text == 'GPA':
            data['gpa'] = td_text
        elif th_text == 'Result':
            data['status'] = td_text
        elif th_text == 'Month & Year':
            data['month_year'] = td_text
        elif th_text.isdigit() and len(th_text) == 3:
            # Subject row: External | Internal | Total | Grade Points | Credits | Grade | SUB.Result
            ext = all_tds[0].get_text(strip=True) if len(all_tds) > 0 else ''
            int_ = all_tds[1].get_text(strip=True) if len(all_tds) > 1 else ''
            tot  = all_tds[2].get_text(strip=True) if len(all_tds) > 2 else ''
            data['subjects'].append({'code': th_text, 'ext': ext, 'int': int_, 'tot': tot})

    return data

def build_header(subject_codes):
    """Build CSV header row from list of subject codes."""
    cols = ['PIN', 'NAME', 'BRANCH']
    for code in subject_codes:
        cols += [f"{code}_EXT", f"{code}_INT", f"{code}_TOT"]
    cols += ['GRAND_TOTAL', 'GPA', 'STATUS', 'MONTH_YEAR']
    return cols

def build_row(data, subject_codes):
    """Build CSV data row aligned with header columns."""
    # Index subjects by code for easy lookup
    sub_map = {s['code']: s for s in data['subjects']}

    row = [data['pin'], data['name'], data['branch']]
    for code in subject_codes:
        s = sub_map.get(code, {})
        row += [s.get('ext', ''), s.get('int', ''), s.get('tot', '')]
    row += [data['grand_total'], data['gpa'], data['status'], data['month_year']]
    return row

# ── Main print banner ─────────────────────────────────────────────────────────
print("=" * 55)
if PIN_LIST:
    print(f"  Fetching custom PINs: {PIN_LIST}  |  Semester: {SEMESTER_VALUE}")
else:
    print(f"  Fetching results for {clg_code}-{branch_code}  |  Semester: {SEMESTER_VALUE}")
    print(f"  Total PINs: {original_count} | Already fetched: {skipped_count} | Remaining: {len(target_pins)}")
print("=" * 55)

session      = requests.Session()
subject_codes = []   # discovered from first successful fetch

for tv in target_pins:
    try:
        payload = {
            'mode'   : 'getData',
            'grade1' : '',
            'grade'  : '',
            'aadhar1': tv,
            'grade2' : SEMESTER_VALUE,
        }
        resp = session.post(URL, data=payload, headers=HEADERS, timeout=15)
        resp.raise_for_status()

        result = parse_result(resp.text)
        if not result or not result['pin']:
            raise ValueError("printDiv not found or empty PIN")

        # ── Discover subject codes on first valid result ───────────────────
        if not subject_codes:
            subject_codes = [s['code'] for s in result['subjects']]

        # ── Write CSV header once ─────────────────────────────────────────
        if not header_written and subject_codes:
            with open(filename, "w", newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(build_header(subject_codes))
            header_written = True

        # ── Append data row ───────────────────────────────────────────────
        with open(filename, "a", newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(build_row(result, subject_codes))

        subs_display = " | ".join(
            f"{s['code']}: {s['ext']}/{s['int']}/{s['tot']}"
            for s in result['subjects']
        )
        print(f"[{tv}] => DONE | Total: {result['grand_total']} | GPA: {result['gpa']} | {result['status']}")
        print(f"         Subjects -> {subs_display}")
        time.sleep(0.5)

    except Exception as e:
        droppers_list.append(tv)
        print(f"[{tv}] => ERROR: {e}")
        continue

print("\n" + "=" * 55)
print(f"  Finished! Results saved to: {filename}")
print(f"  Fetched   : {len(target_pins) - len(droppers_list)} students")
print(f"  Not found : {len(droppers_list)} students")
print("=" * 55)

if droppers_list:
    print("\nRoll numbers not found:")
    for d in droppers_list:
        print(f"  {d}")
