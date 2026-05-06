import os
from pathlib import Path
from collections import defaultdict
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

from budget.db import get_all_transactions, bulk_update_categories

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

TRANSACTIONS_SHEET = "Transactions"
SUMMARY_SHEET = "Monthly Summary"

TX_HEADERS = ["Date", "Description", "Amount", "Category", "Running Balance", "ID"]
COL_DATE = 0
COL_DESC = 1
COL_AMOUNT = 2
COL_CATEGORY = 3
COL_BALANCE = 4
COL_ID = 5


def _get_service(credentials_file: str, token_file: str):
    creds = None
    token_path = Path(token_file)
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(token_file, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(credentials_file, SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json())

    return build("sheets", "v4", credentials=creds)


def _ensure_sheets(service, spreadsheet_id: str):
    """Create Transactions and Monthly Summary tabs if they don't exist."""
    meta = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    existing = {s["properties"]["title"] for s in meta["sheets"]}
    requests = []
    for title in [TRANSACTIONS_SHEET, SUMMARY_SHEET]:
        if title not in existing:
            requests.append({"addSheet": {"properties": {"title": title}}})
    if requests:
        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()


def _sheet_id_for(service, spreadsheet_id: str, title: str) -> int:
    meta = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    for s in meta["sheets"]:
        if s["properties"]["title"] == title:
            return s["properties"]["sheetId"]
    raise ValueError(f"Sheet '{title}' not found")


def pull_category_edits(service, spreadsheet_id: str) -> list[tuple[str, str]]:
    range_name = f"'{TRANSACTIONS_SHEET}'!A:F"
    result = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=range_name)
        .execute()
    )
    rows = result.get("values", [])
    if len(rows) < 2:
        return []

    sheet_categories: dict[str, str] = {}
    for row in rows[1:]:
        if len(row) > COL_ID:
            tx_id = row[COL_ID].strip()
            category = row[COL_CATEGORY].strip() if len(row) > COL_CATEGORY else ""
            if tx_id:
                sheet_categories[tx_id] = category

    db_transactions = {tx["id"]: tx for tx in get_all_transactions()}
    updates = []
    for tx_id, sheet_cat in sheet_categories.items():
        db_tx = db_transactions.get(tx_id)
        if db_tx and sheet_cat and sheet_cat != db_tx["category"]:
            updates.append((tx_id, sheet_cat))

    return updates


def push_to_sheets(
    spreadsheet_id: str,
    credentials_file: str = "credentials/credentials.json",
    token_file: str = "credentials/token.json",
):
    """Full sync: pull category edits from Sheets, then push all data."""
    service = _get_service(credentials_file, token_file)
    _ensure_sheets(service, spreadsheet_id)

    edits = pull_category_edits(service, spreadsheet_id)
    if edits:
        bulk_update_categories(edits)
        print(f"  Pulled {len(edits)} category edit(s) from Sheets.")

    transactions = get_all_transactions()
    tx_rows = [TX_HEADERS] + [
        [
            tx["date"],
            tx["description"],
            tx["amount"],
            tx["category"] or "",
            tx["running_balance"] if tx["running_balance"] is not None else "",
            tx["id"],
        ]
        for tx in transactions
    ]
    _write_sheet(service, spreadsheet_id, TRANSACTIONS_SHEET, tx_rows)

    summary_rows = _build_summary(transactions)
    _write_sheet(service, spreadsheet_id, SUMMARY_SHEET, summary_rows)

    _format_sheets(service, spreadsheet_id)

    print(f"  Synced {len(transactions)} transactions to Google Sheets.")


def _write_sheet(service, spreadsheet_id: str, sheet_title: str, rows: list[list]):
    range_name = f"'{sheet_title}'!A1"
    service.spreadsheets().values().clear(
        spreadsheetId=spreadsheet_id,
        range=f"'{sheet_title}'",
    ).execute()
    service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=range_name,
        valueInputOption="USER_ENTERED",
        body={"values": rows},
    ).execute()


def _build_summary(transactions: list[dict]) -> list[list]:
    """Build a month x category pivot table."""
    monthly_data: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    categories: set[str] = set()

    for tx in transactions:
        month = tx["date"][:7]
        cat = tx["category"] or "Uncategorized"
        monthly_data[month][cat] += tx["amount"]
        categories.add(cat)

    sorted_months = sorted(monthly_data.keys())
    sorted_cats = sorted(categories)

    header = ["Month"] + sorted_cats + ["Net"]
    rows = [header]
    for month in sorted_months:
        row = [month]
        net = 0.0
        for cat in sorted_cats:
            val = monthly_data[month].get(cat, 0.0)
            row.append(round(val, 2))
            net += val
        row.append(round(net, 2))
        rows.append(row)

    return rows


def _format_sheets(service, spreadsheet_id: str):
    """Bold headers and freeze top row on both sheets."""
    requests = []
    for title in [TRANSACTIONS_SHEET, SUMMARY_SHEET]:
        try:
            sheet_id = _sheet_id_for(service, spreadsheet_id, title)
        except ValueError:
            continue
        requests += [
            {
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                    "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                    "fields": "userEnteredFormat.textFormat.bold",
                }
            },
            {
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": sheet_id,
                        "gridProperties": {"frozenRowCount": 1},
                    },
                    "fields": "gridProperties.frozenRowCount",
                }
            },
        ]
    if requests:
        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()
