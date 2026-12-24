"""Read bank statements: CSV, Excel (.xlsx and .xls) and PDF.

Every bank lays its file out differently, so nothing here is bank-specific. We look for the row
that reads like a header, work out what each column is, then read down.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import money

MAX_ROWS = 20_000


class CantRead(Exception):
    """Shown to the person as is, so keep the message kind and useful."""


@dataclass
class Row:
    day: date
    description: str
    amount: int
    balance: int | None = None
    marked: bool = False            # the file itself said money in or money out (CR, DR, a Debit column)


@dataclass
class Statement:
    rows: list = field(default_factory=list)
    skipped: int = 0
    closing: int | None = None
    unsure_signs: bool = False      # couldn't tell money in from money out


_HEADERS = {
    "date": r"^(txn|tran|trans|transaction|posting|posted|post|value|book(ing)?|completed|started)?\.?\s*date( & time| time)?$|^date|^dt$",
    "description": r"narration|description|particular|details|remark|payee|merchant|memo|counter ?party|transaction info|^name$|reference text",
    "debit": r"withdraw|debit|money out|paid out|spent|^dr\b|outflow",
    "credit": r"deposit|credit|money in|paid in|received|^cr\b|inflow",
    "amount": r"^(transaction |txn |tran )?amount|^amt|^value$|amount ?\(",
    "type": r"^(dr ?/ ?cr|cr ?/ ?dr|type|transaction type|txn type|debit/credit|credit/debit|drcr)$",
    "balance": r"balance|^bal\b",
}


def _what(cell):
    text = re.sub(r"\s+", " ", str(cell or "")).strip().lower()
    if not text or len(text) > 45:
        return None
    if re.match(_HEADERS["type"], text):
        return "type"
    for name in ("date", "balance", "debit", "credit", "amount", "description"):
        if re.search(_HEADERS[name], text):
            return name
    return None


def _find_header(table):
    best, best_score = None, 0
    for i, row in enumerate(table[:60]):
        cols = {}
        for j, cell in enumerate(row):
            what = _what(cell)
            if what and what not in cols:
                cols[what] = j
        money_cols = {"debit", "credit", "amount"} & cols.keys()
        if "date" in cols and money_cols:
            score = len(cols) + ("description" in cols)
            if score > best_score:
                best, best_score = (i, cols), score
    return best


_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%d-%b-%Y", "%d/%b/%Y", "%d %B %Y", "%d-%b-%y", "%d %b %y", "%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%d.%m.%Y", "%d.%m.%y", "%Y%m%d"]


def _parse_date(value, day_first):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"[T ]\d{1,2}:\d{2}.*$", "", text)
    m = re.match(r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{4}|\d{2})$", text)
    if m:
        a, b, y = (int(x) for x in m.groups())
        y += 2000 if y < 100 else 0
        d, mo = (a, b) if day_first else (b, a)
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    for f in _FORMATS:
        try:
            return datetime.strptime(text, f).date()
        except ValueError:
            pass
    return None


def _day_first(values, default):
    """31/12 can only be day-first; 12/31 can only be month-first."""
    for v in values:
        m = re.match(r"^\s*(\d{1,2})[/\-](\d{1,2})[/\-]\d{2,4}", str(v or ""))
        if m:
            if int(m.group(1)) > 12:
                return True
            if int(m.group(2)) > 12:
                return False
    return default


def _amount(cell, currency):
    if isinstance(cell, bool):
        return None
    if isinstance(cell, (int, float)):
        return money.to_minor(repr(cell), currency) if abs(cell) < 10 ** 13 else None      # also refuses nan and inf
    return money.parse(cell, currency)


def read_table(table, currency, day_first=True, today=None):
    """A list of rows (lists of cells) -> Statement."""
    found = _find_header(table)
    if not found:
        raise CantRead("I couldn't find a table with dates and amounts in this file. Try downloading it as CSV or Excel from your bank.")
    start, cols = found
    body = table[start + 1: start + 1 + MAX_ROWS]

    def cell(row, name):
        j = cols.get(name)
        return row[j] if j is not None and j < len(row) else None

    day_first = _day_first((cell(r, "date") for r in body), day_first)
    out = Statement()
    signed_by_file = "debit" in cols or "credit" in cols
    guesses = []
    for row in body:
        if not any(str(c or "").strip() for c in row):
            continue
        d = _parse_date(cell(row, "date"), day_first)
        text = re.sub(r"\s+", " ", str(cell(row, "description") or "")).strip()
        if d is None:
            # long descriptions spill onto the next line
            if text and out.rows and not str(cell(row, "date") or "").strip() and not re.search(r"(?i)total|closing|opening|page \d", text):
                out.rows[-1].description = (out.rows[-1].description + " " + text)[:250]
            elif str(cell(row, "date") or "").strip():
                out.skipped += 1
            continue
        balance = _amount(cell(row, "balance"), currency)
        value, certain, marked = None, True, False
        if signed_by_file:
            debit, credit = _amount(cell(row, "debit"), currency), _amount(cell(row, "credit"), currency)
            if debit:
                value = -abs(debit)
            elif credit:
                value = abs(credit)
            marked = value is not None
        if value is None and "amount" in cols:
            raw = cell(row, "amount")
            value = _amount(raw, currency)
            if value is not None:
                kind = str(cell(row, "type") or "").strip().lower()
                if re.match(r"^(dr|d|debit|withdrawal|w|out)", kind):
                    value, marked = -abs(value), True
                elif re.match(r"^(cr|c|credit|deposit|in)", kind):
                    value, marked = abs(value), True
                elif re.search(r"(?i)\+|(?<![a-z])(cr|dr|credit|debit)(?![a-z])", str(raw)):
                    marked = True
                elif value > 0:
                    certain = False
        if not value or (today and d > today):
            if value is None and re.search(r"(?i)opening|brought forward|b/f", text):
                continue
            out.skipped += 1
            continue
        out.rows.append(Row(d, text[:250] or "No description", value, balance, marked))
        guesses.append(certain)
    if not out.rows:
        raise CantRead("I found the table but no payments I could read in it. Is this the right file?")

    newest_first = out.rows[0].day > out.rows[-1].day
    if not all(guesses) and not any(r.amount < 0 for r in out.rows):
        if any(r.marked for r in out.rows):
            for r in out.rows:                       # card statements mark only the payments (CR); the rest is spending
                r.amount = r.amount if r.marked else -r.amount
        else:
            _signs_from_balance(out, newest_first)
    if out.rows[0].day == out.rows[-1].day:
        newest_first = _reads_upwards(out.rows)
    if newest_first:
        out.rows.reverse()
    out.closing = next((r.balance for r in reversed(out.rows) if r.balance is not None), None)
    return out


def _reads_upwards(rows):
    """All on one day: which order makes the running balance add up?"""
    pairs = [(a, b) for a, b in zip(rows, rows[1:]) if a.balance is not None and b.balance is not None]
    return sum(b.balance + a.amount == a.balance for a, b in pairs) > sum(a.balance + b.amount == b.balance for a, b in pairs)


def _signs_from_balance(statement, newest_first):
    """Only unsigned amounts: a falling balance means the money went out."""
    rows = list(reversed(statement.rows)) if newest_first else statement.rows
    solved = 0
    for prev, row in zip(rows, rows[1:]):
        if prev.balance is None or row.balance is None:
            continue
        if prev.balance - row.balance == row.amount:
            row.amount, solved = -row.amount, solved + 1
        elif row.balance - prev.balance == row.amount:
            solved += 1
    if solved < (len(rows) - 1) * 0.8 or len(rows) < 2:
        statement.unsure_signs = True


# ---------------------------------------------------------------- file types
def _from_csv(data):
    for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    best = []
    for sep in (",", "\t", ";", "|"):
        try:
            rows = list(csv.reader(io.StringIO(text), delimiter=sep))
        except csv.Error:
            continue
        if _find_header(rows):
            return rows
        if sum(len(r) for r in rows) > sum(len(r) for r in best):
            best = rows
    return best


def _from_xlsx(data):
    import openpyxl
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise CantRead("This Excel file won't open. If it has a password, remove it first or download the statement as CSV.") from e
    best = []
    for sheet in book.worksheets:
        rows = [list(r) for _, r in zip(range(MAX_ROWS), sheet.iter_rows(values_only=True))]
        if _find_header(rows):
            return rows
        best = best or rows
    return best


def _from_xls(data):
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=data)
    except Exception:
        return _from_csv(data)       # many banks name plain text files ".xls"
    best = []
    for sheet in book.sheets():
        rows = []
        for i in range(min(sheet.nrows, MAX_ROWS)):
            cells = []
            for c in sheet.row(i):
                if c.ctype == xlrd.XL_CELL_DATE:
                    try:
                        cells.append(xlrd.xldate_as_datetime(c.value, book.datemode))
                    except Exception:
                        cells.append(c.value)
                else:
                    cells.append(c.value)
            rows.append(cells)
        if _find_header(rows):
            return rows
        best = best or rows
    return best


def _from_pdf(data, password):
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    try:
        pdf = pdfplumber.open(io.BytesIO(data), password=password or "")
    except Exception as e:
        if isinstance(e, PDFPasswordIncorrect) or any(isinstance(a, PDFPasswordIncorrect) for a in getattr(e, "args", ())):
            raise CantRead("This PDF needs its password. Banks often use your date of birth or customer ID; the email it came in usually says.") from e
        raise CantRead("This PDF won't open. Try downloading the statement again, or as CSV or Excel.") from e
    rows, header = [], None
    with pdf:
        for page in pdf.pages[:80]:
            tables = page.extract_tables() or page.extract_tables({"vertical_strategy": "text", "horizontal_strategy": "text"})
            for t in tables:
                t = [[re.sub(r"\s+", " ", c or "").strip() for c in r] for r in t]
                h = _find_header(t)
                if h:
                    if header is None:
                        header = t[h[0]]
                        rows += t[h[0]:]
                    else:
                        rows += t[h[0] + 1:]
                elif header and t and len(t[0]) == len(header):
                    rows += t
    if not rows:
        raise CantRead("I couldn't read a table in this PDF; some are really just pictures. The CSV or Excel version from your bank will work better.")
    return rows


def read_file(filename, data, currency, day_first=True, password="", today=None):
    today = today or date.today() + timedelta(days=1)
    name = filename.lower()
    if data[:4] == b"%PDF":
        table = _from_pdf(data, password)
    elif data[:4] == b"PK\x03\x04":
        table = _from_xlsx(data)
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        table = _from_xls(data)
    elif name.endswith((".csv", ".txt", ".tsv", ".xls")):
        table = _from_csv(data)
    else:
        raise CantRead("Kosha can read CSV, Excel and PDF statements. This looks like something else.")
    return read_table(table, currency, day_first, today)
