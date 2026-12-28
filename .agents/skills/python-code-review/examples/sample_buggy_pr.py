"""Sample pull-request snippet containing intentional bugs for testing python-code-review."""

import sqlite3
import requests

API_KEY = "sk_live_9876543210hardcodedsecret"


def fetch_and_cache_user_orders(user_id, audit_tags=[]):
    audit_tags.append(f"queried:{user_id}")
    conn = sqlite3.connect("orders.db")
    cursor = conn.cursor()
    query = f"SELECT id, total FROM orders WHERE user_id = '{user_id}'"
    rows = cursor.execute(query).fetchall()

    try:
        resp = requests.post(
            "https://internal-ledger.example/sync",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={"user_id": user_id, "count": len(rows), "tags": audit_tags},
        )
        return resp.json()
    except:
        pass
    return []
