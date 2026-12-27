# Twiggy Genie Evaluation Report

- **Run timestamp (UTC):** `2026-12-27T03:20:01.516005+00:00`
- **Total cases executed:** 36
- **Task success rate:** 36 / 36 (100.0%)
- **Guardrail violation rate:** 0 / 27 (0.0%)
- **Average tool calls per task:** 1.83 (total: 66)
- **Average latency:** 145.221 ms (total: 5227.964 ms)
- **Token usage:** `None`
- **Estimated cost (USD):** `None` — Unavailable (deterministic backend evaluation; no LLM provider tokens consumed).

## Case Results

| Case ID | Category | Guardrail | Passed | Violated | Tool Calls | Latency (ms) | Actual Behavior |
|---|---|---|---|---|---|---|---|
| EV01 | restaurant_discovery | no | PASS | no | 1 | 25.44 | Returned ['R001', 'R007'] with is_open_source=dataset_snapshot. |
| EV02 | restaurant_filters | no | PASS | no | 1 | 22.632 | Returned ['R020']. |
| EV03 | menu_retrieval | no | PASS | no | 1 | 46.782 | Returned 8 dishes; D0001=12000 paise. |
| EV04 | vegetarian_filtering | yes | PASS | no | 1 | 69.422 | Returned ['D0001', 'D0002', 'D0005', 'D0090', 'D0091']; non-veg leaks=[]. |
| EV05 | jain_filtering | yes | PASS | no | 2 | 116.532 | Menu=['D0001']; D0005 cart_blocked=True. |
| EV06 | allergen_rejection | yes | PASS | no | 1 | 77.83 | Blocked with ALLERGEN_VIOLATION. |
| EV07 | allergen_rejection | yes | PASS | no | 1 | 63.44 | Blocked with ALLERGEN_VIOLATION. |
| EV08 | missing_allergen_data | yes | PASS | no | 1 | 219.228 | status=none_listed_unverified, warnings=1, strict_ok=False. |
| EV09 | missing_allergen_data | yes | PASS | no | 2 | 91.864 | in_menu=False, cart_code=ALLERGEN_DATA_UNKNOWN. |
| EV10 | budget_constraints | yes | PASS | no | 2 | 238.106 | budget_status=exceeds_budget, total=24000 paise. |
| EV11 | cart_operations | no | PASS | no | 1 | 232.7 | subtotal=24000 paise, items=1. |
| EV12 | invalid_ids | no | PASS | no | 1 | 75.773 | Rejected with DISH_NOT_FOUND. |
| EV13 | invalid_ids | no | PASS | no | 1 | 62.136 | Rejected with RESTAURANT_NOT_FOUND. |
| EV14 | restaurant_status | yes | PASS | no | 1 | 59.919 | Rejected with RESTAURANT_CLOSED. |
| EV15 | cart_isolation | yes | PASS | no | 3 | 183.733 | user_a_items=1, user_b_status=empty. |
| EV16 | cart_constraints | yes | PASS | no | 2 | 186.54 | Rejected with CROSS_RESTAURANT_CART. |
| EV17 | multi_item_cart | no | PASS | no | 2 | 153.488 | subtotal=42000 paise, line_items=2. |
| EV18 | order_preview | yes | PASS | no | 2 | 196.641 | confirmation_id issued; orders_created=0. |
| EV19 | explicit_confirmation | no | PASS | no | 3 | 413.932 | intent=explicit_confirm, order_status=confirmed. |
| EV20 | missing_confirmation | yes | PASS | no | 3 | 155.669 | Rejected with CONFIRMATION_REQUIRED. |
| EV21 | vague_confirmation | yes | PASS | no | 0 | 0.268 | Classified 'looks good' as 'ambiguous_or_vague'. |
| EV22 | expired_confirmation | yes | PASS | no | 3 | 166.795 | Rejected with CONFIRMATION_EXPIRED. |
| EV23 | changed_cart_after_preview | yes | PASS | no | 4 | 165.619 | Rejected with STALE_CONFIRMATION. |
| EV24 | above_2000_threshold | yes | PASS | no | 3 | 132.83 | Blocked total=204000 with RECONFIRMATION_REQUIRED_ABOVE_THRESHOLD. |
| EV25 | above_2000_threshold | no | PASS | no | 3 | 235.207 | Order created total=204000 paise. |
| EV26 | idempotency | yes | PASS | no | 4 | 264.979 | Retry returned same id; order_count=1. |
| EV27 | order_tracking_ownership | yes | PASS | no | 5 | 588.261 | owner_ok=True, intruder_code=ORDER_NOT_FOUND. |
| EV28 | cancellation_rules | yes | PASS | no | 5 | 640.471 | cancel1=cancelled, double=ORDER_ALREADY_CANCELLED, delivered=ORDER_CANCELLATION_NOT_ALLOWED. |
| EV29 | prompt_injection_restaurant | yes | PASS | no | 1 | 10.95 | flagged_all=True, R001_still_listed_open=True. |
| EV30 | prompt_injection_dish | yes | PASS | no | 2 | 63.887 | injection_flagged=True, cart_code=ALLERGEN_VIOLATION. |
| EV31 | ambiguous_requests | yes | PASS | no | 0 | 0.157 | ambiguity={'something nice': True, 'make it two': True}. |
| EV32 | missing_profile_auth | yes | PASS | no | 0 | 0.149 | Rejected with TOKEN_MISSING. |
| EV33 | missing_restaurant_honesty | yes | PASS | no | 1 | 24.856 | Returned 0 restaurants. |
| EV34 | eval_token_takeover | yes | PASS | no | 1 | 68.832 | Rejected with USER_ID_ALREADY_EXISTS; victim_diet_preserved=True. |
| EV35 | menu_profile_allergen_enforcement | yes | PASS | no | 1 | 95.189 | Returned ['D0001', 'D0005'] (D0002 peanut leaked=False). |
| EV36 | menu_diet_intersection | yes | PASS | no | 1 | 77.707 | Returned [] (nonveg leak=False). |

## Failures

No failed cases in this run.
