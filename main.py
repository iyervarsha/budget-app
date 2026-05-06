import os
from dotenv import load_dotenv
from budget.db import init_db
from budget.watcher import start_watcher

load_dotenv()


def main():
    init_db()

    spreadsheet_id = os.getenv("SPREADSHEET_ID", "")
    inbox_dir = os.getenv("INBOX_DIR", "data/inbox")
    credentials_file = os.getenv("CREDENTIALS_FILE", "credentials/credentials.json")
    token_file = os.getenv("TOKEN_FILE", "credentials/token.json")

    if not spreadsheet_id:
        print("[!] Warning: SPREADSHEET_ID not set in .env — Google Sheets sync disabled.")

    start_watcher(inbox_dir, spreadsheet_id, credentials_file, token_file)


if __name__ == "__main__":
    main()
