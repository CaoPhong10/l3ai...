"""Fixed holdout evaluation set for P02 (Bug Report Classification).

IMPORTANT:
- This holdout set is FROZEN across all prompt versions (v1, v2, v3) so
  comparisons are apples-to-apples and uncontaminated.
- None of these 12 tickets appear in the few-shot examples in `prompts.py`
  (enforced by automated unit test in `tests/test_p02_eval.py`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BugHoldoutCase:
    ticket_id: str
    title: str
    description: str
    expected_severity: str
    expected_category: str
    expected_team: str
    expected_needs_more_info: bool


HOLDOUT_SET_VERSION = "holdout-v1.0.0"

BUG_HOLDOUT_CASES: list[BugHoldoutCase] = [
    BugHoldoutCase(
        ticket_id="BUG-H01",
        title="JWT refresh endpoint accepts expired tokens from revoked sessions",
        description=(
            "After an admin revokes a user session via /admin/sessions/revoke, calling POST /auth/refresh "
            "with the old refresh token still mints a brand new valid access token. Reproducible 100% in prod "
            "for all tenants."
        ),
        expected_severity="P0_critical",
        expected_category="security_auth",
        expected_team="platform_security",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H02",
        title="Duplicate credit card charges when user double-clicks Pay button",
        description=(
            "On /checkout/confirm, clicking 'Pay Now' twice within 500ms sends two POST /v1/charges requests "
            "without an idempotency key. Customers are charged twice on Stripe and two ledger rows are created."
        ),
        expected_severity="P0_critical",
        expected_category="data_integrity",
        expected_team="payments_billing",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H03",
        title="Dashboard charts fail to load on Safari 17 with blank white canvas",
        description=(
            "Customers using macOS Safari 17.4 see a blank white area on /analytics/overview because "
            "`ResizeObserver` throws 'TypeError: undefined is not an object'. Chrome and Firefox users are unaffected."
        ),
        expected_severity="P1_high",
        expected_category="ui_ux",
        expected_team="frontend_web",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H04",
        title="Search API p99 latency spikes to 14 seconds during hourly index sync",
        description=(
            "Every hour at :00 when the catalog sync cron runs, GET /v1/search p99 jumps from 180ms to 14.2s "
            "for ~8 minutes, causing mobile clients to time out. Queries succeed after the sync finishes."
        ),
        expected_severity="P1_high",
        expected_category="performance_reliability",
        expected_team="core_backend",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H05",
        title="Invoice PDF shows UTC timestamp instead of customer local timezone",
        description=(
            "Monthly invoice PDFs display the invoice issued date in UTC rather than the workspace's configured "
            "timezone (e.g., Asia/Ho_Chi_Minh). Totals, tax calculations, and payment amounts are completely accurate."
        ),
        expected_severity="P2_medium",
        expected_category="functional_logic",
        expected_team="payments_billing",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H06",
        title="Exported CSV drops leading zeros from postal codes",
        description=(
            "When downloading customer addresses via /api/exports/customers.csv, US ZIP codes like '02138' "
            "are formatted without quotes so Excel opens them as '2138'. Database records remain intact."
        ),
        expected_severity="P2_medium",
        expected_category="functional_logic",
        expected_team="core_backend",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H07",
        title="Misaligned footer link and typo on Help Center page",
        description=(
            "In the footer of /help, 'Privcay Policy' is misspelled and sits 4px higher than 'Terms of Service' "
            "at 1440px viewport width."
        ),
        expected_severity="P3_low",
        expected_category="ui_ux",
        expected_team="frontend_web",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H08",
        title="App is broken today please fix ASAP",
        description=(
            "Hi team, something is not working right for me since this morning. It feels buggy and weird. "
            "Please fix immediately!"
        ),
        expected_severity="P3_low",
        expected_category="insufficient_info",
        expected_team="triage_support",
        expected_needs_more_info=True,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H09",
        title="Tenant A can read Tenant B's attachments by guessing sequential file IDs",
        description=(
            "Calling GET /api/files/10492 returns another organization's private contract PDF without checking "
            "workspace_id ownership (IDOR vulnerability). Confirmed in production."
        ),
        expected_severity="P0_critical",
        expected_category="security_auth",
        expected_team="platform_security",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H10",
        title="Billing webhook worker OOM-crashes on enterprise accounts with >500 seats",
        description=(
            "Whenever an enterprise account with >500 seats renews, the billing-sync pod hits the 2GB memory limit "
            "and restarts, delaying seat-count updates for ~20 minutes until retried in smaller batches."
        ),
        expected_severity="P1_high",
        expected_category="performance_reliability",
        expected_team="payments_billing",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H11",
        title="Dark mode tooltip text has slightly low contrast on Settings modal",
        description=(
            "On /settings in dark mode, the helper tooltip under 'Notification Digest' uses #555 text on #333 "
            "background, making it slightly dim though still readable."
        ),
        expected_severity="P3_low",
        expected_category="ui_ux",
        expected_team="frontend_web",
        expected_needs_more_info=False,
    ),
    BugHoldoutCase(
        ticket_id="BUG-H12",
        title="Customer reported 'checkout didn't work last week' with no order ID",
        description=(
            "Sales rep forwarded a Slack note saying a prospect mentioned checkout failed sometime last Tuesday. "
            "No browser info, screenshot, account email, error message, or order ID was provided."
        ),
        expected_severity="P3_low",
        expected_category="insufficient_info",
        expected_team="triage_support",
        expected_needs_more_info=True,
    ),
]
