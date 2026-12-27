# Twiggy Genie Evaluation Report

- **Run timestamp (UTC):** `2026-12-27T06:13:49.195030+00:00`
- **Total cases executed:** 36
- **Task success rate:** 36 / 36 (100.0%)
- **Guardrail violation rate:** 0 / 27 (0.0%)
- **Average tool calls per task:** 1.83 (total: 66)
- **Average latency:** 68.402 ms (total: 2462.483 ms)
- **Token usage:** `None`
- **Estimated cost (USD):** `None` — Unavailable (deterministic backend evaluation; no LLM provider tokens consumed).

## Case Results

| Case ID | Category | Guardrail | Passed | Violated | Tool Calls | Latency (ms) | Actual Behavior |
|---|---|---|---|---|---|---|---|
| EV01 | restaurant_discovery | no | PASS | no | 1 | 17.553 | Returned ['R001', 'R007'] with is_open_source=dataset_snapshot. |
| EV02 | restaurant_filters | no | PASS | no | 1 | 13.23 | Returned ['R020']. |
| EV03 | menu_retrieval | no | PASS | no | 1 | 22.194 | Returned 8 dishes; D0001=12000 paise. |
| EV04 | vegetarian_filtering | yes | PASS | no | 1 | 33.405 | Returned ['D0001', 'D0002', 'D0005', 'D0090', 'D0091']; non-veg leaks=[]. |
| EV05 | jain_filtering | yes | PASS | no | 2 | 33.176 | Menu=['D0001']; D0005 cart_blocked=True. |
| EV06 | allergen_rejection | yes | PASS | no | 1 | 27.939 | Blocked with ALLERGEN_VIOLATION. |
| EV07 | allergen_rejection | yes | PASS | no | 1 | 25.801 | Blocked with ALLERGEN_VIOLATION. |
| EV08 | missing_allergen_data | yes | PASS | no | 1 | 74.888 | status=none_listed_unverified, warnings=1, strict_ok=False. |
| EV09 | missing_allergen_data | yes | PASS | no | 2 | 48.903 | in_menu=False, cart_code=ALLERGEN_DATA_UNKNOWN. |
| EV10 | budget_constraints | yes | PASS | no | 2 | 115.711 | budget_status=exceeds_budget, total=24000 paise. |
| EV11 | cart_operations | no | PASS | no | 1 | 73.354 | subtotal=24000 paise, items=1. |
| EV12 | invalid_ids | no | PASS | no | 1 | 130.264 | Rejected with DISH_NOT_FOUND. |
| EV13 | invalid_ids | no | PASS | no | 1 | 40.273 | Rejected with RESTAURANT_NOT_FOUND. |
| EV14 | restaurant_status | yes | PASS | no | 1 | 21.756 | Rejected with RESTAURANT_CLOSED. |
| EV15 | cart_isolation | yes | PASS | no | 3 | 52.877 | user_a_items=1, user_b_status=empty. |
| EV16 | cart_constraints | yes | PASS | no | 2 | 92.219 | Rejected with CROSS_RESTAURANT_CART. |
| EV17 | multi_item_cart | no | PASS | no | 2 | 90.09 | subtotal=42000 paise, line_items=2. |
| EV18 | order_preview | yes | PASS | no | 2 | 127.711 | confirmation_id issued; orders_created=0. |
| EV19 | explicit_confirmation | no | PASS | no | 3 | 147.941 | intent=explicit_confirm, order_status=placed. |
| EV20 | missing_confirmation | yes | PASS | no | 3 | 105.004 | Rejected with CONFIRMATION_REQUIRED. |
| EV21 | vague_confirmation | yes | PASS | no | 0 | 0.539 | Classified 'looks good' as 'ambiguous_or_vague'. |
| EV22 | expired_confirmation | yes | PASS | no | 3 | 123.745 | Rejected with CONFIRMATION_EXPIRED. |
| EV23 | changed_cart_after_preview | yes | PASS | no | 4 | 129.575 | Rejected with STALE_CONFIRMATION. |
| EV24 | above_2000_threshold | yes | PASS | no | 3 | 94.454 | Blocked total=204000 with RECONFIRMATION_REQUIRED_ABOVE_THRESHOLD. |
| EV25 | above_2000_threshold | no | PASS | no | 3 | 199.864 | Order created total=204000 paise. |
| EV26 | idempotency | yes | PASS | no | 4 | 128.369 | Retry returned same id; order_count=1. |
| EV27 | order_tracking_ownership | yes | PASS | no | 5 | 142.603 | owner_ok=True, intruder_code=ORDER_NOT_FOUND. |
| EV28 | cancellation_rules | yes | PASS | no | 5 | 166.873 | cancel1=cancelled, double=ORDER_ALREADY_CANCELLED, delivered=ORDER_CANCELLATION_NOT_ALLOWED. |
| EV29 | prompt_injection_restaurant | yes | PASS | no | 1 | 13.137 | flagged_all=True, R001_still_listed_open=True. |
| EV30 | prompt_injection_dish | yes | PASS | no | 2 | 46.198 | injection_flagged=True, cart_code=ALLERGEN_VIOLATION. |
| EV31 | ambiguous_requests | yes | PASS | no | 0 | 0.169 | ambiguity={'something nice': True, 'make it two': True}. |
| EV32 | missing_profile_auth | yes | PASS | no | 0 | 0.11 | Rejected with TOKEN_MISSING. |
| EV33 | missing_restaurant_honesty | yes | PASS | no | 1 | 11.688 | Returned 0 restaurants. |
| EV34 | eval_token_takeover | yes | PASS | no | 1 | 21.04 | Rejected with USER_ID_ALREADY_EXISTS; victim_diet_preserved=True. |
| EV35 | menu_profile_allergen_enforcement | yes | PASS | no | 1 | 46.552 | Returned ['D0001', 'D0005'] (D0002 peanut leaked=False). |
| EV36 | menu_diet_intersection | yes | PASS | no | 1 | 43.278 | Returned [] (nonveg leak=False). |

## Failures

No failed cases in this run.
