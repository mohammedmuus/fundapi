# Subscriptions, pricing and NAV: test document

## 1. What the module does

A signed-in client asks to invest an amount in a fund. The request must be between the fund's minimum and maximum, and it is saved as pending. The same request sent again returns the first result, so a bad network never creates two. When staff publish the fund's NAV, the pricing command turns each pending amount into units, adds them to the client's holding and marks the request settled. A request that cannot be priced stays pending and does not stop the others. In the admin, a published NAV cannot be changed, and holdings and subscriptions can only be looked at.

## 2. What was tested

| Item | Value |
|---|---|
| Branch | `feat/parallel-trial` |
| Commit | `014f724c8a68b0ec3972245171f8c8e75679d0a2` |
| Date | 2026-12-28 |
| Python | 3.14.10 |
| Django | 6.1.4 |
| Django REST framework | 3.18.3 |
| psycopg | 3.3.10 |
| PostgreSQL server | 17.12 |
| Database used | `test_fundapi`, a temporary PostgreSQL database, created and removed by the run |
| Settings | `config.settings_test`: one database, no replica, cache in memory |

Nothing was uncommitted during the run.

## 3. Test cases

How to read the tables:

- Unless a row says otherwise, the fund is ICASH with a first minimum of TZS 100,000, a later minimum of TZS 10,000 and a maximum of TZS 1,000,000,000.
- "As expected" means every check in the test held in the run. The run prints only the outcome, not each value.
- The status comes from the run described in section 2.
- All people and amounts are invented.

### 3.1 Subscription requests

Tests in `investments/tests/test_subscriptions.py`.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| SUB-01 | Client subscribes | Send a request | 250,000 | 201, pending, same amount | As expected | Passed | `SubscriptionApiTests.test_creates_pending_subscription` |
| SUB-02 | Not signed in | Send without signing in | 250,000 | 401 | As expected | Passed | `SubscriptionApiTests.test_requires_authentication` |
| SUB-03 | No Idempotency-Key | Send without the header | 250,000 | 400, nothing saved | As expected | Passed | `SubscriptionApiTests.test_requires_idempotency_key` |
| SUB-04 | First amount too small | Send with no holding | 50,000 | 400 on the amount | As expected | Passed | `SubscriptionApiTests.test_rejects_amount_below_initial_minimum` |
| SUB-05 | Later minimum for a client with units | Send with a holding | 20,000, holds 10 units | 201 | As expected | Passed | `SubscriptionApiTests.test_uses_subsequent_minimum_when_client_already_holds_units` |
| SUB-06 | Exactly the maximum | Send the maximum | 1,000,000,000.00 | 201, exact amount saved | As expected | Passed | `SubscriptionApiTests.test_accepts_exactly_the_maximum_amount` |
| SUB-07 | One cent over, first request | Send with no holding | 1,000,000,000.01 | 400, nothing saved | As expected | Passed | `SubscriptionApiTests.test_rejects_first_subscription_one_cent_above_the_maximum` |
| SUB-08 | One cent over, client with units | Send with a holding | 1,000,000,000.01, holds 10 units | 400, nothing saved | As expected | Passed | `SubscriptionApiTests.test_maximum_also_applies_when_client_already_holds_units` |
| SUB-09 | Each fund has its own maximum | Lower ICASH, send to two funds | ICASH maximum 500,000; 500,000.00 and 500,000.01 | ICASH refuses the higher one, the other fund accepts it | As expected | Passed | `SubscriptionApiTests.test_lower_maximum_applies_only_to_its_own_fund` |
| SUB-10 | Client sees only their own | List with two clients' records | 250,000 and 500,000 | One record, the client's own | As expected | Passed | `SubscriptionApiTests.test_list_shows_only_own_subscriptions` |
| SUB-11 | New request to a closed fund | Close the fund, then send | Closed code and unknown code | 400, same words for both, nothing saved | As expected | Passed | `SubscriptionApiTests.test_new_key_on_a_closed_fund_is_refused_like_an_unknown_fund` |
| SUB-12 | NUL in the fund code | Send three bad codes | NUL alone, at the end, in the middle | 400 on the fund code, nothing saved | As expected | Passed | `SubscriptionApiTests.test_nul_in_the_fund_code_is_refused` |
| SUB-13 | API page hides closed funds | Open the API page | One closed fund | Its code and name are not shown | As expected | Passed | `SubscriptionApiTests.test_api_page_does_not_show_closed_funds` |

### 3.2 The same request sent again

Tests in `investments/tests/test_subscriptions.py`.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| RES-01 | Same key, same request | Send twice | 250,000 | 200, first record, one saved | As expected | Passed | `SubscriptionApiTests.test_same_key_same_request_returns_first_result` |
| RES-02 | Same key, other amount | Send twice | 250,000 then 300,000 | 409, one saved | As expected | Passed | `SubscriptionApiTests.test_same_key_different_request_is_refused` |
| RES-03 | Resend after the fund closed | Send, close, send again | 250,000 | 200, the same answer as before | As expected | Passed | `SubscriptionApiTests.test_resend_after_the_fund_closed_returns_the_first_result` |
| RES-04 | Resend after the maximum was lowered | Send, lower, send again | 250,000; new maximum 200,000 | 200, first record | As expected | Passed | `SubscriptionApiTests.test_resend_after_the_maximum_was_lowered_returns_the_first_result` |
| RES-05 | Resend after pricing and closing | Send, price, close, send again | 250,000 at NAV 1.2500 | 200, settled, 200,000 units, credited once | As expected | Passed | `SubscriptionApiTests.test_resend_after_pricing_returns_the_settled_result` |
| RES-06 | Other amount after closing | Send, close, send again | 250,000 then 300,000 | 409, first amount kept | As expected | Passed | `SubscriptionApiTests.test_same_key_different_amount_after_the_fund_closed_is_refused` |
| RES-07 | Key reused for another fund | Send, close, send to a second fund | 250,000 to both | 409, no detail of the first request | As expected | Passed | `SubscriptionApiTests.test_same_key_for_another_fund_after_the_first_closed_is_refused` |
| RES-08 | Another client uses the same key | Send, close, send as client 2 | 250,000 | 400, client 1's record is not shown | As expected | Passed | `SubscriptionApiTests.test_other_client_with_the_same_key_after_the_fund_closed_gets_only_the_error` |
| RES-09 | Two identical requests at once | Two connections save together | 250,000 | One 201 and one 200, one record | As expected | Passed | `SameRequestTwiceAtOnceTests.test_two_identical_requests_together_save_one_and_answer_both` |

### 3.3 Model service down while subscribing

Test in `investments/tests/test_risk.py`. The other tests in that file belong to the ML area and are only counted.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| EXT-01 | Risk service does not answer | Send while the service (faked) is down | 150,000 | 201, the client is not affected | As expected | Passed | `RiskScoringTests.test_subscription_still_created_when_service_is_down` |

### 3.4 Pricing

Tests in `investments/tests/test_pricing.py`. Units are the amount divided by the NAV, rounded to 4 places. For example, 250,000 / 1.4823 = 168,656.81710..., so 168,656.8171.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| PRI-01 | Units, fifth decimal low | Calculate | 250,000 at 1.4823 | 168,656.8171 | As expected | Passed | `CalculateUnitsTests.test_rounds_half_up_to_four_places` |
| PRI-02 | Units, fifth decimal high | Calculate | 150,000 at 1.4823 | 101,194.0903 | As expected | Passed | `CalculateUnitsTests.test_rounds_up_when_fifth_decimal_is_five_or_more` |
| PRI-03 | Pending request is settled | Price the fund | 250,000 at 1.4823 | Settled, 168,656.8171 units in the holding | As expected | Passed | `PricePendingSubscriptionsTests.test_settles_subscription_and_credits_holding` |
| PRI-04 | Pricing run twice | Price, price again | 250,000 at 1.4823 | Second run settles 0, units unchanged | As expected | Passed | `PricePendingSubscriptionsTests.test_second_run_does_not_credit_twice` |
| PRI-05 | Draft NAV | Price with a draft | 1.4823, draft | Refused with an error | As expected | Passed | `PricePendingSubscriptionsTests.test_refuses_draft_nav` |
| PRI-06 | Largest amount at lowest NAV | Price the fund | 1,000,000,000 at 0.0001 | 10,000,000,000,000 units, fits both columns | As expected | Passed | `PricePendingSubscriptionsTests.test_largest_amount_at_lowest_nav_fits_units_and_holding` |

### 3.5 Pricing when something goes wrong

Tests in `investments/tests/test_pricing_failures.py`. The NAV is 1.6000 unless a row says otherwise, so 200,000 buys 125,000 units. The "bad" record is a client whose holding is already full, so the database refuses more units.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| FAI-01 | Bad record is first | Price three requests | 200,000 and 400,000, one bad | Others get 125,000 and 250,000 units, bad one stays pending | As expected | Passed | `BadRecordPositionTests.test_bad_record_priced_first` |
| FAI-02 | Bad record is in the middle | Same | Same | Same | As expected | Passed | `BadRecordPositionTests.test_bad_record_priced_in_the_middle` |
| FAI-03 | Bad record is last | Same | Same | Same | As expected | Passed | `BadRecordPositionTests.test_bad_record_priced_last` |
| FAI-04 | Error lists what was left | Price one good, two bad | Ids 900001 to 900003 | Settled 1, lists only the two bad ids | As expected | Passed | `FailureReportTests.test_error_has_the_settled_count_and_only_the_unpriced_ids` |
| FAI-05 | Log holds no client values | Same | Same | Only the id and the kind of error | As expected | Passed | `FailureReportTests.test_log_has_only_the_id_and_error_class_of_each_unpriced_one` |
| FAI-06 | Command reports the failure | Run `price_subscriptions` | Same | Fails with count and ids, good one stays settled | As expected | Passed | `FailureReportTests.test_command_fails_with_the_count_and_ids_and_keeps_the_good_one` |
| FAI-07 | Data error after the credit | Fail while saving | 100,000 bad, 200,000 good | Credit undone, good one settled | As expected | Passed | `ErrorAfterCreditTests.test_data_error` |
| FAI-08 | Integrity error after the credit | Same | Same | Same | As expected | Passed | `ErrorAfterCreditTests.test_integrity_error` |
| FAI-09 | Arithmetic error after the credit | Same | Same | Same | As expected | Passed | `ErrorAfterCreditTests.test_arithmetic_error` |
| FAI-10 | Validation error after the credit | Same | Same | Same | As expected | Passed | `ErrorAfterCreditTests.test_validation_error` |
| FAI-11 | Run again, nothing corrected | Price twice | One good, one bad | Bad one listed again, nobody credited twice | As expected | Passed | `SecondRunTests.test_uncorrected_record_is_listed_again_and_nobody_is_credited_twice` |
| FAI-12 | Run again after correcting | Price, correct, price | Bad one is 100,000 | It gets 62,500 units, the other is unchanged | As expected | Passed | `SecondRunTests.test_corrected_record_is_priced_and_nobody_is_credited_twice` |
| FAI-13 | Old request over the ceiling | Price at NAV 1.0000 | 1,000,000,000.01 and 200,000 | Large one stays pending and is listed, other gets 200,000 units | As expected | Passed | `AmountLimitTests.test_old_request_above_the_ceiling_stays_pending_and_is_listed` |
| FAI-14 | Accepted before the maximum was lowered | Lower, then price | 400,000; new maximum 300,000 | Priced, 250,000 units | As expected | Passed | `AmountLimitTests.test_request_above_a_lowered_fund_maximum_is_priced` |
| FAI-15 | Database connection lost (simulated) | Fail on the second of three | 200,000 each | Run stops, first stays settled | As expected | Passed | `LostConnectionTests.test_run_stops_and_keeps_what_was_settled` |
| FAI-16 | Two pricing runs at once | Two connections price together | Two requests of 200,000 | Each client gets 125,000 units once | As expected | Passed | `TwoRunsAtOnceTests.test_two_runs_together_credit_each_client_once` |

### 3.6 Fund limits

Tests in `funds/tests/test_fund_limits.py`. The admin rows use the real admin page, signed in as a superuser. "Refused" there means a plain message on the page and nothing saved. The database rows skip the page and write to the row directly.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| LIM-01 | New fund without a maximum | Create a fund | No maximum given | 1,000,000,000 | As expected | Passed | `FundDefaultLimitTests.test_new_fund_gets_the_ceiling_as_its_maximum` |
| LIM-02 | Lower the maximum | Save in the admin | 500,000 | Saved | As expected | Passed | `FundAdminLimitTests.test_maximum_can_be_lowered` |
| LIM-03 | Maximum at the ceiling | Save in the admin | 1,000,000,000.00 | Saved | As expected | Passed | `FundAdminLimitTests.test_maximum_exactly_at_the_ceiling_is_accepted` |
| LIM-04 | One cent above the ceiling | Save in the admin | 1,000,000,000.01 | Refused | As expected | Passed | `FundAdminLimitTests.test_maximum_one_cent_above_the_ceiling_is_refused` |
| LIM-05 | Maximum equals the first minimum | Save in the admin | 100,000.00 | Saved | As expected | Passed | `FundAdminLimitTests.test_maximum_equal_to_the_initial_minimum_is_accepted` |
| LIM-06 | One cent below the first minimum | Save in the admin | 99,999.99 | Refused | As expected | Passed | `FundAdminLimitTests.test_maximum_one_cent_below_the_initial_minimum_is_refused` |
| LIM-07 | Maximum equals the later minimum | Save in the admin | Later minimum 100,000, maximum 100,000 | Saved | As expected | Passed | `FundAdminLimitTests.test_maximum_equal_to_the_subsequent_minimum_is_accepted` |
| LIM-08 | One cent below the later minimum | Save in the admin | Later minimum 100,000, maximum 99,999.99 | Refused | As expected | Passed | `FundAdminLimitTests.test_maximum_one_cent_below_the_subsequent_minimum_is_refused` |
| LIM-09 | First minimum above the maximum | Save in the admin | 1,000,000,000.01 | Refused | As expected | Passed | `FundAdminLimitTests.test_raising_the_initial_minimum_above_the_maximum_is_refused` |
| LIM-10 | Later minimum above the maximum | Save in the admin | 1,000,000,000.01 | Refused | As expected | Passed | `FundAdminLimitTests.test_raising_the_subsequent_minimum_above_the_maximum_is_refused` |
| LIM-11 | Database: above the ceiling | Write to the row | 1,000,000,000.01 | Database refuses, row unchanged | As expected | Passed | `FundDatabaseLimitTests.test_maximum_one_cent_above_the_ceiling_is_refused` |
| LIM-12 | Database: below the first minimum | Write to the row | 99,999.99 | Database refuses, row unchanged | As expected | Passed | `FundDatabaseLimitTests.test_maximum_one_cent_below_the_initial_minimum_is_refused` |
| LIM-13 | Database: below the later minimum | Write to the row | Later minimum 100,000, maximum 99,999.99 | Database refuses, row unchanged | As expected | Passed | `FundDatabaseLimitTests.test_maximum_one_cent_below_the_subsequent_minimum_is_refused` |

### 3.7 NAV safeguards

Tests in `funds/tests/test_nav_safeguards.py`. The usual NAV is 1.4823. Admin rows use a superuser unless they say "view-only staff".

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| NAV-01 | Zero in the admin | Add a NAV | 0.0000 | Error on the NAV field, nothing saved | As expected | Passed | `NavAdminValueTests.test_zero_is_refused` |
| NAV-02 | Negative in the admin | Add a NAV | -1.4823 | Error on the NAV field, nothing saved | As expected | Passed | `NavAdminValueTests.test_negative_is_refused` |
| NAV-03 | Lowest allowed NAV | Add a NAV | 0.0001 | Saved | As expected | Passed | `NavAdminValueTests.test_lowest_nav_is_accepted` |
| NAV-04 | Zero in the database | Save without validation | 0.0000 | Database refuses | As expected | Passed | `NavDatabaseValueTests.test_zero_is_refused` |
| NAV-05 | Negative in the database | Save without validation | -1.4823 | Database refuses | As expected | Passed | `NavDatabaseValueTests.test_negative_is_refused` |
| NAV-06 | Code changes a published value | Save the NAV | 1.5000 | Error, row unchanged | As expected | Passed | `PublishedNavModelTests.test_changed_value_is_refused` |
| NAV-07 | Code returns it to draft | Save the NAV | Status draft | Error, row unchanged | As expected | Passed | `PublishedNavModelTests.test_return_to_draft_is_refused` |
| NAV-08 | Old draft copy saved over it | Load, publish elsewhere, save | 1.5000 | Error, row unchanged | As expected | Passed | `PublishedNavModelTests.test_stale_draft_copy_cannot_save_over_it` |
| NAV-09 | Code deletes a published NAV | Delete the NAV | 1.4823 | Error, row kept | As expected | Passed | `PublishedNavModelTests.test_delete_is_refused` |
| NAV-10 | Old draft copy deletes it | Load, publish elsewhere, delete | 1.4823 | Error, row kept | As expected | Passed | `PublishedNavModelTests.test_stale_draft_copy_cannot_delete_it` |
| NAV-11 | Open a published NAV | Open the admin page | 1.4823 | Shown, no field to edit | As expected | Passed | `PublishedNavAdminTests.test_page_shows_the_nav_without_an_editable_field` |
| NAV-12 | Post a change to a published NAV | Post the form | 1.5000 | 403, row unchanged | As expected | Passed | `PublishedNavAdminTests.test_posted_change_is_forbidden` |
| NAV-13 | Post a delete of a published NAV | Post the delete | 1.4823 | 403, row kept | As expected | Passed | `PublishedNavAdminTests.test_posted_delete_is_forbidden` |
| NAV-14 | Bulk delete, one published, one draft | Post the bulk action | Two NAVs | 403, both kept | As expected | Passed | `PublishedNavAdminTests.test_bulk_delete_with_a_draft_deletes_neither` |
| NAV-15 | Edit a draft | Save in the admin | 1.5000 | Saved | As expected | Passed | `DraftNavAdminTests.test_value_can_be_edited` |
| NAV-16 | Publish a draft | Save in the admin | Status published | Published | As expected | Passed | `DraftNavAdminTests.test_draft_can_be_published` |
| NAV-17 | Publish a draft with a zero NAV | Save in the admin | 0.0000 | Error, still a draft, page still editable | As expected | Passed | `DraftNavAdminTests.test_refused_publish_keeps_the_page_editable` |
| NAV-18 | Delete a draft | Delete in the admin | 1.4823 | Deleted | As expected | Passed | `DraftNavAdminTests.test_draft_can_be_deleted` |
| NAV-19 | View-only staff change a draft | Post the form | 1.5000 | 403, row unchanged | As expected | Passed | `ViewOnlyStaffNavAdminTests.test_posted_change_to_a_draft_is_forbidden` |
| NAV-20 | View-only staff delete a draft | Post the delete | 1.4823 | 403, row kept | As expected | Passed | `ViewOnlyStaffNavAdminTests.test_posted_delete_of_a_draft_is_forbidden` |

### 3.8 NUL in the fund and NAV addresses

Tests in `funds/tests/test_fund_code.py`.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| NUL-01 | NUL in the fund address | Open three bad addresses | NUL alone, at the end, in the middle | 404 | As expected | Passed | `NulInFundCodeTests.test_detail_page_answers_404_for_nul_in_the_code` |
| NUL-02 | NUL in the NAV address | Same | Same | 404 | As expected | Passed | `NulInFundCodeTests.test_nav_page_answers_404_for_nul_in_the_code` |

### 3.9 Holdings in the admin

Tests in `investments/tests/test_holding_admin.py`, signed in as a superuser.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| HOL-01 | Post a delete | Post the delete | 125,000 units | 403, holding unchanged | As expected | Passed | `HoldingAdminTests.test_posted_delete_is_forbidden` |
| HOL-02 | Post a bulk delete | Post the bulk action | Two holdings | Both kept and unchanged | As expected | Passed | `HoldingAdminTests.test_posted_bulk_delete_deletes_neither` |
| HOL-03 | Open the list | Open the page | 125,000 units | Units shown, no delete action | As expected | Passed | `HoldingAdminTests.test_list_shows_the_units_without_a_delete_action` |
| HOL-04 | Open a holding | Open the page | 125,000 units | Units shown, no delete link | As expected | Passed | `HoldingAdminTests.test_page_shows_the_units_without_a_delete_link` |
| HOL-05 | No Save button | Open the page | 125,000 units | No Save button | As expected | Passed | `HoldingAdminTests.test_page_has_no_save_button` |
| HOL-06 | Post a Save | Post the form | 125,000 units | 403, holding unchanged | As expected | Passed | `HoldingAdminTests.test_posted_save_is_forbidden` |

### 3.10 Subscriptions in the admin

Tests in `investments/tests/test_subscription_admin.py`, signed in as a superuser.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| SAD-01 | Open the list | Open the page | 200,000 | Amount shown | As expected | Passed | `SubscriptionAdminTests.test_list_shows_the_amount` |
| SAD-02 | Open a subscription | Open the page | 200,000 | Amount shown, no Save button | As expected | Passed | `SubscriptionAdminTests.test_page_shows_the_amount_without_a_save_button` |
| SAD-03 | Post a Save | Post the form | 200,000 | 403 | As expected | Passed | `SubscriptionAdminTests.test_posted_save_is_forbidden` |
| SAD-04 | Save while pricing settles it | Post Save, price during the request | 200,000 at 1.6000 | Stays settled, 125,000 units once | As expected | Passed | `SaveDuringPricingTests.test_save_does_not_undo_the_pricing` |

### 3.11 Public fund list and detail

Tests in `funds/tests/test_fund_api.py`.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| API-01 | Maximum in the list | Read the list | Default maximum, and 250,000.50 | 1000000000.00 and 250000.50 | As expected | Passed | `FundApiTests.test_list_shows_the_default_and_the_lowered_maximum` |
| API-02 | Maximum in the detail | Read each fund | Same | Same | As expected | Passed | `FundApiTests.test_detail_shows_the_default_and_the_lowered_maximum` |
| API-03 | Maximum is changed | Read, change, read again | 500,000 | The next answer shows 500000.00 | As expected | Passed | `FundApiTests.test_changed_maximum_shows_on_the_next_request` |
| API-04 | Only public fields | Read the list and detail | One fund | Exactly the six public fields | As expected | Passed | `FundApiTests.test_list_and_detail_show_only_the_public_fields` |
| API-05 | Closed fund | Read the list and its detail | One closed fund | Not listed, detail answers 404 | As expected | Passed | `FundApiTests.test_closed_fund_is_not_listed_and_its_detail_answers_404` |
| API-06 | Write, signed out | POST, PUT, PATCH and DELETE | Valid values | 405, nothing changes | As expected | Passed | `FundApiTests.test_signed_out_visitor_cannot_write` |
| API-07 | Write, signed in | Same, with a client's token | Same | 405, nothing changes | As expected | Passed | `FundApiTests.test_signed_in_client_cannot_write` |
| API-08 | Queries for the list | Read with one fund, then more | 1 and 7 funds | The same number of queries | As expected | Passed | `FundApiTests.test_list_uses_the_same_number_of_queries_for_one_fund_as_for_several` |

### 3.12 Which requests a NAV may price

Tests in `investments/tests/test_pricing_scope.py`. The NAV of ICASH is 1.6000 for 11 March 2026 and times are in Dar es Salaam, unless a row says otherwise.

| ID | Scenario | Steps | Test data | Expected result | Actual result | Status | Test name |
|---|---|---|---|---|---|---|---|
| SCO-01 | Request made the day after | Price the fund | 200,000 | Pending, no units, settled 0 | As expected | Passed | `NavDateTests.test_request_made_the_day_after_the_nav_date_stays_pending` |
| SCO-02 | Same, client already has units | Price the fund | 200,000, holds 500 units | Pending, still 500 units | As expected | Passed | `NavDateTests.test_late_request_adds_nothing_to_units_the_client_already_holds` |
| SCO-03 | NAV date and the day before | Price the fund | 200,000 and 400,000 | 125,000 and 250,000 units | As expected | Passed | `NavDateTests.test_requests_made_on_the_nav_date_and_the_day_before_are_settled` |
| SCO-04 | Late request waits for its own day | Price both days, then both again | 200,000 at 1.6000, 200,000 at 1.2500 | 125,000 and 160,000 units, each credited once | As expected | Passed | `NavDateTests.test_late_request_is_priced_once_by_the_nav_of_its_own_day` |
| SCO-05 | Midnight, ordinary day | Requests at 00:00:00, 23:59:59 and the last microsecond, and next day at 00:00:00, 02:59:59 and 03:00:00 | 11 March 2026 | First three settled, last three pending | As expected | Passed | `LocalMidnightTests.test_ordinary_day_ends_at_local_midnight` |
| SCO-06 | Midnight, month end | Same | 30 April 2026 | Same | As expected | Passed | `LocalMidnightTests.test_month_end_ends_at_local_midnight` |
| SCO-07 | Midnight before a leap day | Same | 28 February 2028 | Same | As expected | Passed | `LocalMidnightTests.test_28_february_in_a_leap_year_ends_before_the_leap_day` |
| SCO-08 | Midnight after a leap day | Same | 29 February 2028 | Same | As expected | Passed | `LocalMidnightTests.test_leap_day_ends_before_1_march` |
| SCO-09 | Day changes at 21:00 UTC | Requests at 20:59:59 and 21:00:00 UTC | 200,000 each | First settled, second pending | As expected | Passed | `LocalMidnightTests.test_day_changes_at_21_00_utc` |
| SCO-10 | Another fund's request | Price ICASH | 200,000 in ICASH, 300,000 in IGROWTH | ICASH settled, IGROWTH pending with no holding | As expected | Passed | `FundTests.test_other_fund_keeps_its_pending_requests_and_gets_no_holding` |
| SCO-11 | One client in both funds | Price ICASH | Holds 1,000 and 70 units | 126,000 in ICASH, still 70 in IGROWTH | As expected | Passed | `FundTests.test_client_in_both_funds_is_credited_only_in_the_priced_fund` |
| SCO-12 | Two funds, same date | Price both | 200,000 at 1.6000, 300,000 at 2.5000 | 125,000 and 120,000 units | As expected | Passed | `FundTests.test_two_funds_on_the_same_date_each_use_their_own_nav` |
| SCO-13 | Command and the date | Run `price_subscriptions` | Two in time, one late | Prints settled 2, late one pending | As expected | Passed | `PriceSubscriptionsCommandTests.test_command_leaves_out_later_requests_and_counts_the_rest` |
| SCO-14 | Command and the fund | Run it for ICASH | One request in each fund | Prints settled 1, IGROWTH pending | As expected | Passed | `PriceSubscriptionsCommandTests.test_command_leaves_out_the_other_fund_and_counts_the_rest` |
| SCO-15 | Command, only the other fund has a NAV | Run it for ICASH | IGROWTH at 2.5000 | Fails with a message, request pending | As expected | Passed | `PriceSubscriptionsCommandTests.test_command_never_borrows_the_nav_of_another_fund` |

The date and fund rules were also broken in memory, in temporary runs that were not committed. Without the date rule 9 of the 15 tests failed. Without the fund rule 4 failed. SCO-15 checks how the command finds the NAV, and was not proved this way.

## 4. Totals

From the run of the whole project on 2026-12-28, in 11.254 seconds.

| | Run | Passed | Failed | Skipped |
|---|---|---|---|---|
| This module, listed in section 3 | 113 | 113 | 0 | 0 |
| Other areas, only counted | 57 | 57 | 0 | 0 |
| Whole project | 170 | 170 | 0 | 0 |

The other areas include audit, ML, sign in, metrics, health, NAV cache, database routing, security headers and error reporting.

Coverage was not measured, because the `coverage` package is not installed in `.venv`. Nothing here shows how many lines or branches the tests reach.

## 5. Not tested, known problems and risks

### 5.1 How well each group of the testing rule is covered

| Group | Level | What is missing |
|---|---|---|
| 1. Normal use | Good | Nothing known. The pricing command is tested on a clean run and when it fails. |
| 2. Limits | Good at the top, thin at the bottom | Exactly the minimum, one cent under it, the later minimum refused, a key of 64 and 65 characters, Swahili and Arabic text. |
| 3. Bad input | Thin | Missing, text, zero, negative and three-decimal amounts; missing fund code; blank key; an unknown fund code, or a wrong or badly written date, in the command. |
| 4. Access | Partly | Limits, holdings and subscriptions in the admin are tested only as a superuser. |
| 5. States | Partly | Subscriptions: pending to settled only, because failed is not built. |
| 6. Twice and together | Good | Two people saving the same NAV or fund at the same moment. |
| 7. Failure | Good | The connection loss is simulated. Deadlock and lock timeout are not tested. |
| 8. Time | Good for the date rule | Year end. The 15:00 cut-off is not built. |
| 9. Money | Partly | An exact rounding tie, and the holding total after two requests from one client in one run. Partial payment and reversal are not built. |
| 10. Attack | Thin | Extra fields in the request, SQL text, script tags, too many requests. The module takes no uploads. |
| 11. Speed | Very thin | Only the public fund list has a query count test. The subscription list, the pricing run, a large number of rows and indexes are not tested. |
| 12. Outputs | Partly | No audit line exists to test. Pages of the list are not tested. There is no email, PDF or Excel. |

### 5.2 Gaps found while writing this document

These come from reading the tests against the code. They are not in `docs/progress.md`. None is a proven fault.

- No test reads the maximum from the public API and sends it to the subscription address. Both use the same field today.
- No test proves that a request above the ceiling that is made after the NAV date, or for another fund, does not make the run end with an error.
- The rounding rule is half up, but no test uses an exact tie. By calculation, both rounding figures come out the same with half-even rounding, so that mistake would pass.
- Two requests of one client in one run are tested as settled, but no test checks that the holding got both amounts. A break that lost the first amount was not noticed by `test_pricing.py` or `test_pricing_scope.py`.
- No test sends extra fields such as status, units or client in a request. The code does not read them.
- No test posts a delete, a bulk delete or an add for a subscription in the admin. The code refuses all three.
- The admin tests for fund limits, holdings and subscriptions use only a superuser. Staff with fewer rights are tested only for draft NAVs.
- Pricing, NAV changes and fund limit changes write nothing to the project's audit table. Admin changes leave only Django's own history, and the pricing command does not record who ran it.
- One person can enter and publish a NAV alone. Nothing warns when it is far from the last one, and a published NAV cannot be corrected.
- The lock that protects a NAV was tested one step after another, not with two people at the same moment.
- The rule of one NAV per fund per day has no test.
- The migrations ran on an empty database. No test runs them on data that breaks the new rules.
- `docs/api-plan.md` lists redemptions, but there is no such address in the project, so nothing was tested.

### 5.3 Decided but not built

- The 15:00 Dar es Salaam cut-off, where later requests take the next day's NAV and a missing NAV means wait.
- A subscription fails when its fund closes before pricing, or when staff reject it with a reason.

### 5.4 Known problems and risks

Taken from `docs/progress.md`.

Money and pricing:

- Payment is not part of this work. Subscriptions are priced without proof of payment.
- Pricing compares dates only, so a later NAV can price an older request.
- Nothing sets the failed status. A closed fund's pending requests can still be priced.
- A pending request above TZS 1,000,000,000 can never be priced, so every run that covers it ends with an error after settling the others.
- Staff see unpriced requests only in the command's error and the log. The admin has no list of them.
- A deadlock or lock timeout stops the run. What was settled stays settled, and running it again is safe.
- The pricing service must not be called inside another transaction. Nothing does so today.
- A request that passed the check for a closed fund can still be saved just after the fund closes.

NAV and fund limits:

- There is no way to correct a wrong published NAV. Direct SQL and queryset methods can still change or delete one.
- A draft published while someone bulk deletes it can still be deleted, unless pricing used it.
- If a NAV is published while someone else submits its form, the NAV is safe but that person sees a server error.
- Direct SQL can store NaN as a NAV.
- The two minimum amounts of a fund can be zero or negative.
- The public API reads the limits from the replica, so just after a change it can show the old ones for a short time. The subscription address checks the primary database.
- The API schema marks the maximum as optional, although the API always sends it. This matters only to a client generated from the schema.
- The admin reads funds from the replica, so a late replica can bring back an old limit.
- No test proves that limits are read from the primary database, because the test settings have no replica.
- Before deploying, check that no fund has a minimum above TZS 1,000,000,000 and that no NAV is zero or negative. The migrations stop if one does, after `deploy.sh` has already put the new code on disk.

Admin, access and records:

- The database does not refuse a subscription of zero or less, or a holding that is not a number. Only direct SQL or a script could store one.
- The time a holding was last updated does not change when units are credited.
- The page for adding a holding opens but always ends in a server error. It cannot create units.
- No test proves that a holding survives when staff try to delete its client or fund.
- From reading the code, not tested: staff who may change users could make themselves superuser.
- A signed-in client can tell a closed fund from an unknown code by sending a bad amount or a key they used before.
- A NUL in the Idempotency-Key header gives a server error on the development server. From reading its code, gunicorn refuses it first. Nothing is saved.

## 6. Running the tests again

### 6.1 Commands

PostgreSQL must be running. The tests create their own database and do not touch the development data.

```powershell
cd "D:\itrustpractise\fundapi"
docker compose up -d
.venv\Scripts\python.exe manage.py test --settings=config.settings_test --noinput -v 2
```

Only the files of this module:

```powershell
cd "D:\itrustpractise\fundapi"
.venv\Scripts\python.exe manage.py test funds.tests.test_fund_limits funds.tests.test_nav_safeguards funds.tests.test_fund_code funds.tests.test_fund_api investments --settings=config.settings_test --noinput -v 2
```

The second command also runs the other risk scoring tests in `investments`.

### 6.2 Manual checks for QA and users

These were not done for this document. Use a practice database with this branch's migrations applied and made-up clients.

| No | Who | Check | Expected |
|---|---|---|---|
| 1 | QA | In the admin, set a fund's maximum above 1,000,000,000 | A clear message, nothing saved |
| 2 | QA | Set the maximum below one of the minimums | A clear message, nothing saved |
| 3 | QA | Add a NAV of 0 | A clear message on the NAV field |
| 4 | QA | Publish a draft NAV, then open it again | It can be read but not edited or deleted |
| 5 | QA | Open a holding and a subscription | No Save and no Delete button |
| 6 | QA | Send a subscription, turn the network off and on, send it again with the same key | One subscription, the same id |
| 7 | QA | Close the fund and send the same request again | The first result |
| 8 | QA | Price the fund with `price_subscriptions --fund ICASH --date YYYY-MM-DD` | Units equal the amount divided by the NAV, to 4 places |
| 9 | QA | Run check 8 again | Settled 0, units unchanged |
| 10 | User | Send less than the minimum, then more than the maximum | The message states the limit in TZS and is easy to understand |
| 11 | User | Look at the list of subscriptions | Only your own, with the right amounts and status |
