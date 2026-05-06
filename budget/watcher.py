import time
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from budget.parser import parse_boa_csv
from budget.categorizer import categorize_transactions
from budget.db import insert_transactions
from budget.sheets import push_to_sheets


class CSVHandler(FileSystemEventHandler):
    def __init__(self, spreadsheet_id: str, credentials_file: str, token_file: str):
        self.spreadsheet_id = spreadsheet_id
        self.credentials_file = credentials_file
        self.token_file = token_file
        self._processing: set[str] = set()

    def on_created(self, event):
        if event.is_directory:
            return
        path = Path(event.src_path)
        if path.suffix.lower() == ".csv":
            self._process(path)

    def on_moved(self, event):
        # Handles file managers that write to a temp file then rename
        if event.is_directory:
            return
        path = Path(event.dest_path)
        if path.suffix.lower() == ".csv":
            self._process(path)

    def _process(self, path: Path):
        key = str(path.resolve())
        if key in self._processing:
            return
        self._processing.add(key)
        try:
            time.sleep(1)
            print(f"\n[+] New file detected: {path.name}")
            _process_csv(path, self.spreadsheet_id, self.credentials_file, self.token_file)
        finally:
            self._processing.discard(key)


def _process_csv(path: Path, spreadsheet_id: str, credentials_file: str, token_file: str):
    print(f"    Parsing {path.name}...")
    try:
        transactions = parse_boa_csv(path)
    except Exception as e:
        print(f"    [ERROR] Failed to parse {path.name}: {e}")
        return

    if not transactions:
        print("    No transactions found.")
        return

    categorize_transactions(transactions)
    inserted = insert_transactions(transactions)
    print(f"    Inserted {inserted} new transaction(s) (skipped {len(transactions) - inserted} duplicate(s)).")

    if spreadsheet_id:
        print("    Syncing to Google Sheets...")
        try:
            push_to_sheets(spreadsheet_id, credentials_file, token_file)
        except Exception as e:
            print(f"    [ERROR] Sheets sync failed: {e}")
    else:
        print("    (No SPREADSHEET_ID set — skipping Sheets sync.)")

    print("    Done.")


def start_watcher(inbox_dir: str, spreadsheet_id: str, credentials_file: str, token_file: str):
    inbox = Path(inbox_dir)
    inbox.mkdir(parents=True, exist_ok=True)

    existing = list(inbox.glob("*.csv"))
    if existing:
        print(f"[*] Found {len(existing)} existing CSV(s) in inbox — processing...")
        for csv_file in sorted(existing):
            _process_csv(csv_file, spreadsheet_id, credentials_file, token_file)

    handler = CSVHandler(spreadsheet_id, credentials_file, token_file)
    observer = Observer()
    observer.schedule(handler, str(inbox), recursive=False)
    observer.start()
    print(f"\n[*] Watching {inbox.resolve()} for new CSV files. Press Ctrl+C to stop.\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
