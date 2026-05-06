from budget.db import get_category_rules


def categorize(description: str, rules: dict[str, str] | None = None) -> str:
    """Return a category for a transaction description using keyword rules."""
    if rules is None:
        rules = get_category_rules()

    desc_upper = description.upper()
    for keyword, category in rules.items():
        if keyword.upper() in desc_upper:
            return category

    return "Uncategorized"


def categorize_transactions(transactions: list[dict]) -> list[dict]:
    """Add a 'category' key to each transaction dict in-place."""
    rules = get_category_rules()
    for tx in transactions:
        if not tx.get("category"):
            tx["category"] = categorize(tx["description"], rules)
    return transactions
