# S06 · Skill Instructions: Workflows & Feedback Loops — Execution Log

- **Skill**: `pytest-unit-generator` ([SKILL.md](../.agents/skills/pytest-unit-generator/SKILL.md), [run_and_verify_tests.py](../.agents/skills/pytest-unit-generator/scripts/run_and_verify_tests.py))
- **Target Module**: [invoice_discount.py](../.agents/skills/pytest-unit-generator/examples/invoice_discount.py)
- **Pinned Model**: `gemini / gemini-3.5-flash-lite`
- **Bounded Loop Cap**: `MAX_FIX_ITERATIONS = 2` (hard stop after 3 total test runs)
- **Run 1 (Autonomous E2E Generation)**: **PASS** (6 tests, 0 fix iterations)
- **Run 2 (Verify-and-Fix Self-Correction Trace)**: **PASS** (Attempt 1 FAILED -> Repaired in **1** iteration(s) -> 5 tests PASSED)
- **Evaluation Gateway**: **PASS**

## 1. Logged Run with Error-Correction Loop (Step 4 -> Step 5 Branch B2 -> Step 4 Branch B1)

### Run #1 (`fix_iteration=0`) — **FAILED**
- **Decision Point A**: `Branch A2: Pure Business Logic`
- **Decision Point B**: `Branch B2: Test Defect detected -> entering Fix Iteration 1/2`
- **Agent Diagnosis**: Initial test suite draft queued for Step 4 verification.
- **Tests Executed**: `5`
- **Runner Traceback / Output**:
```text
_self_correction_invoice.py", line 17, in test_standard_tier_no_coupon
    res = invoice_discount.calculate_net_invoice(subtotal=100.00, tier="standard")
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\Projects\L3AI\.agents\skills\pytest-unit-generator\examples\invoice_discount.py", line 53, in calculate_net_invoice
    raise TypeError("Money and percentage inputs must be Decimal, not float.")
TypeError: Money and percentage inputs must be Decimal, not float.

======================================================================
FAIL: test_enterprise_plus_high_coupon_hits_30_pct_cap (__main__.TestInvoiceDiscount.test_enterprise_plus_high_coupon_hits_30_pct_cap)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "D:\Projects\L3AI\reports\_s06_sandbox\test_self_correction_invoice.py", line 27, in test_enterprise_plus_high_coupon_hits_30_pct_cap
    self.assertEqual(res["net_payable"], Decimal("57.00"))
AssertionError: Decimal('70.00') != Decimal('57.00')

----------------------------------------------------------------------
Ran 5 tests in 0.002s

FAILED (failures=1, errors=1)
```

### Run #2 (`fix_iteration=1`) — **PASSED**
- **Decision Point A**: `Branch A2: Pure Business Logic`
- **Decision Point B**: `Branch B1: PASS (all assertions green)`
- **Agent Diagnosis**: Fixed two test defects: 1) test_standard_tier_no_coupon passed a float instead of a Decimal for subtotal, causing a TypeError per contract. 2) test_enterprise_plus_high_coupon_hits_30_pct_cap asserted 57.00 instead of the correct 30% capped net payable of 70.00.
- **Tests Executed**: `5`
- **Runner Traceback / Output**:
```text
test_coupon_above_50_raises_invalid_coupon_rate (__main__.TestInvoiceDiscount.test_coupon_above_50_raises_invalid_coupon_rate) ... ok
test_enterprise_plus_high_coupon_hits_30_pct_cap (__main__.TestInvoiceDiscount.test_enterprise_plus_high_coupon_hits_30_pct_cap) ... ok
test_negative_subtotal_raises_domain_error (__main__.TestInvoiceDiscount.test_negative_subtotal_raises_domain_error) ... ok
test_standard_tier_no_coupon (__main__.TestInvoiceDiscount.test_standard_tier_no_coupon) ... ok
test_unknown_tier_raises_invalid_tier_error (__main__.TestInvoiceDiscount.test_unknown_tier_raises_invalid_tier_error) ... ok

----------------------------------------------------------------------
Ran 5 tests in 0.001s

OK
```

## 2. Autonomous End-to-End Generation Log

- **Run #1 (`fix_iteration=0`)**: **PASSED** (6 tests) — `Branch B1: PASS (all assertions green)`
