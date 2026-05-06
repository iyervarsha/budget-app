import pandas as pd
from pathlib import Path
from budget.db import make_transaction_id


def parse_boa_csv(filepath: str | Path) -> list[dict]:
    """
    Parse a Bank of America transaction CSV export.

    BoA CSV layout:
      Rows 0-5: summary block (Description, Beginning balance, credits, debits, ending balance, blank)
      Row 6:    header  (Date, Description, Amount, Running Bal.)
      Row 7+:   transactions (first row is often a "Beginning balance" entry — kept as-is)
    """
    path = Path(filepath)
    df = pd.read_csv(path, skiprows=6, header=0)

    df.columns = [c.strip().lower() for c in df.columns]

    col_map = {
        "date": "date",
        "description": "description",
        "amount": "amount",
        "running bal.": "running_balance",
    }
    df = df.rename(columns=col_map)

    df = df[df["date"].notna() & df["date"].astype(str).str.match(r"\d{1,2}/\d{1,2}/\d{4}")]

    transactions = []
    for _, row in df.iterrows():
        date = pd.to_datetime(row["date"]).strftime("%Y-%m-%d")
        description = str(row["description"]).strip()
        try:
            amount = float(str(row["amount"]).replace(",", ""))
        except ValueError:
            continue

        running_balance = None
        if "running_balance" in df.columns:
            try:
                running_balance = float(str(row["running_balance"]).replace(",", ""))
            except (ValueError, TypeError):
                pass

        tx_id = make_transaction_id(date, description, amount)
        transactions.append(
            {
                "id": tx_id,
                "date": date,
                "description": description,
                "amount": amount,
                "running_balance": running_balance,
                "source_file": path.name,
            }
        )

    return transactions
