from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional

import pdfplumber


@dataclass
class Transaction:
    date: str
    narration: str
    reference: Optional[str]
    value_date: Optional[str]
    withdrawal: Optional[float]
    deposit: Optional[float]
    balance: Optional[float]
    raw: str


DATE_RE = re.compile(r"(?P<date>\d{2}/\d{2}/\d{2})")
LINE_START_DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{2}\b")
AMOUNT_RE = re.compile(r"([\d,]+\.\d{2})")

HEADER_PREFIXES = (
    "PageNo.",
    "AccountBranch",
    "Address",
    "City",
    "State",
    "Phoneno.",
    "Currency",
    "Email",
    "CustID",
    "AccountNo",
    "A/COpenDate",
    "JOINTHOLDERS",
    "RTGS/NEFTIFSC",
    "BranchCode",
    "Nomination",
    "From :",
    "Statementof account",
    "Date Narration",
)

HEADER_KEYWORDS = (
    "Closingbalanceincludes",
    "Contentsofthisstatement",
    "RegisteredOfficeAddress",
    "Statementof account",
    "HDFCBank",
    "HDFCBANK",
    "thisstatement",
    "AccountBranch",
    "AccountNo",
    "CustID",
    "Phoneno.",
    "ODLimit",
    "BranchCode",
    "Nomination",
    "A/COpenDate",
    "RTGS/NEFTIFSC",
    "GROUNDFLOOR",
)


def _to_float(value: str | None) -> Optional[float]:
    if not value:
        return None
    return float(value.replace(",", ""))


def _is_header_line(line: str) -> bool:
    if line.startswith(HEADER_PREFIXES):
        return True
    if any(keyword in line for keyword in HEADER_KEYWORDS):
        return True
    if line.startswith("HDFCBANK"):
        return True
    return False


def _looks_like_narration(line: str) -> bool:
    narration_tokens = (
        "UPI",
        "NEFT",
        "IMPS",
        "ATM",
        "POS",
        "CARD",
        "PAYTM",
        "GPAY",
        "BHARATPE",
        "PHONEPE",
        "REVERSAL",
        "@",
    )
    return any(token in line for token in narration_tokens)


def parse_transaction_line(line: str, extra_narration: str = "") -> Optional[Transaction]:
    """
    Parse a single statement transaction line.

    Expected layout (per sample statement):
    DD/MM/YY  Narration  RefNo  ValueDt  Withdrawal  Deposit  ClosingBalance

    Returns None if the line doesn't look like a transaction row.
    """
    if not LINE_START_DATE_RE.search(line):
        return None

    amounts = AMOUNT_RE.findall(line)
    if len(amounts) < 2:
        return None

    # Match start date, narration, reference, value date, then amounts
    match = re.match(
        r"^(?P<date>\d{2}/\d{2}/\d{2})\s+(?P<narration>.*?)\s+(?P<ref>\d{6,})\s+(?P<value_date>\d{2}/\d{2}/\d{2})\s+(?P<amounts>.+)$",
        line,
    )
    if not match:
        return None

    date = match.group("date")
    narration = match.group("narration").strip()
    reference = match.group("ref")
    value_date = match.group("value_date")

    # Handle 2 or 3 amount columns
    withdrawal = deposit = balance = None
    if len(amounts) >= 3:
        withdrawal, deposit, balance = amounts[-3], amounts[-2], amounts[-1]
    else:
        withdrawal, balance = amounts[-2], amounts[-1]

    if extra_narration:
        narration = f"{narration} {extra_narration}".strip()

    return Transaction(
        date=date,
        narration=narration,
        reference=reference,
        value_date=value_date,
        withdrawal=_to_float(withdrawal),
        deposit=_to_float(deposit),
        balance=_to_float(balance),
        raw=line,
    )


def extract_lines_from_pdf(pdf_path: str, password: Optional[str] = None) -> List[str]:
    lines: List[str] = []
    with pdfplumber.open(pdf_path, password=password) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            for line in text.splitlines():
                stripped = line.strip()
                if stripped:
                    lines.append(stripped)
    return lines


def parse_statement_lines(lines: Iterable[str]) -> List[Transaction]:
    transactions: List[Transaction] = []
    current_line: Optional[str] = None
    narration_parts: List[str] = []
    previous_balance: Optional[float] = None

    def flush_current() -> None:
        nonlocal current_line, narration_parts, previous_balance
        if current_line:
            tx = parse_transaction_line(current_line, " ".join(narration_parts))
            if tx and tx.balance is not None:
                if tx.deposit is None and tx.withdrawal is not None and previous_balance is not None:
                    delta = tx.balance - previous_balance
                    amount = tx.withdrawal
                    if abs(delta - amount) < 0.01:
                        tx.deposit = amount
                        tx.withdrawal = None
                transactions.append(tx)
                previous_balance = tx.balance
        current_line = None
        narration_parts = []

    for line in lines:
        if LINE_START_DATE_RE.search(line):
            flush_current()
            current_line = line
        elif current_line and not _is_header_line(line) and _looks_like_narration(line):
            narration_parts.append(line)

    flush_current()
    return transactions


def _parse_amount_dr_cr(value: str | None) -> tuple[float | None, str | None]:
    """
    Parses amounts like "5644.00 (Dr)" or "39.00 (Cr)".
    Returns (amount, type).
    """
    if not value:
        return None, None
    
    value = value.lower().strip()
    is_dr = "(dr)" in value
    is_cr = "(cr)" in value
    
    # Remove Dr/Cr markers and generic cleanup
    clean_val = value.replace("(dr)", "").replace("(cr)", "").replace(",", "").strip()
    try:
        amount = float(clean_val)
        return amount, "DR" if is_dr else "CR" if is_cr else None
    except ValueError:
        return None, None

def parse_statement_tables(pdf_path: str, password: Optional[str] = None) -> List[Transaction]:
    transactions: List[Transaction] = []
    with pdfplumber.open(pdf_path, password=password) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables()
            for table in tables:
                for row in table:
                    # Check if row has enough columns and looks like our target format
                    # Expected: [Index, Date, TransID, Remarks, Amount, Balance]
                    if len(row) < 5:
                        continue
                        
                    # Basic validation: Column 1 should be a date
                    date_str = row[1]
                    if not date_str or not DATE_RE.search(date_str):
                        continue

                    # Extract fields
                    date = row[1]
                    ref = row[2]
                    narration = row[3]
                    amount_str = row[4]
                    balance_str = row[5] if len(row) > 5 else None
                    
                    amount, type_ = _parse_amount_dr_cr(amount_str)
                    balance, _ = _parse_amount_dr_cr(balance_str)
                    
                    withdrawal = amount if type_ == "DR" else None
                    deposit = amount if type_ == "CR" else None
                    
                    # If type didn't match nicely, guess based on context or leave separate?
                    # valid transaction usually has an amount.
                    if amount is not None:
                         transactions.append(Transaction(
                            date=date,
                            narration=narration.replace("\n", " "),
                            reference=ref,
                            value_date=None, # Not explicitly in this table
                            withdrawal=withdrawal,
                            deposit=deposit,
                            balance=balance,
                            raw=str(row)
                        ))
    return transactions

def parse_statement_pdf(pdf_path: str, password: Optional[str] = None) -> List[Transaction]:
    # Try the original line-based parser first
    lines = extract_lines_from_pdf(pdf_path, password=password)
    transactions = parse_statement_lines(lines)
    
    # If line-based produced nothing, try table-based
    if not transactions:
        transactions = parse_statement_tables(pdf_path, password=password)
        
    return transactions
