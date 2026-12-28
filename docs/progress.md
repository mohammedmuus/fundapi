# Progress

## Current work: two parts at the same time

On the branch `feat/parallel-trial`. Each part is built in its own side copy and touches only the files it owns.

| Part | Agent | Files it owns | What proves it is done | State |
|---|---|---|---|---|
| A. The public fund API shows the maximum subscription amount | backend | `funds/serializers.py`, `funds/tests/test_fund_api.py` (new) | The list and the detail show `max_subscription_amount`, and all checks pass. | Done, `b0b6e61` |
| B. Tests for a request made after the NAV date and for pricing one fund beside another | tester | `investments/tests/test_pricing_scope.py` (new) | The tests pass. They fail when the date rule or the fund rule is broken inside a temporary test run, with a patch kept in the scratch folder and never committed. The pricing code is not edited. A real bug is reported, not fixed. | Done, `014f724`. No bug found. |

Both parts are joined. The security review had no high or medium findings. Not decided yet: two small tests that `tester` suggested, listed first and fourth in section 5.2 of `docs/testing/subscriptions.md`.

## Finished work: subscription findings

Fix five findings in subscriptions and pricing, on the branch `fix/subscription-findings`. This is a practice project with fake data.

## Parts

For each part `tester` writes the failing test, `backend` fixes it and `security` reviews it.

| Part | Agent | What proves it is done | State |
|---|---|---|---|
| 1. Maximum amount for each fund | backend | Over the maximum answers 400. The ceiling and the minimums are enforced in the admin and the database. The largest amount at NAV 0.0001 is priced and fits. | Done, `11553f3` |
| 2. NAV safeguards | backend | Zero and negative NAV are refused by validation and the database. A published NAV cannot be edited or deleted. | Done, `8bebfa6` |
| 3. One bad record does not stop the others | backend | The others are priced, the bad one stays pending and is listed, and a second run credits nobody twice. | Done, `0aee973` |
| 4. Holdings cannot be deleted in the admin | backend | Single and bulk delete are refused, even for a superuser. | Done, `a98ac19` |
| 4b. Holdings and subscriptions are view only in the admin (added by Muus after the review of part 4) | backend | A posted Save answers 403 and changes nothing. Both pages still open. | Done, `f3ea0af` |
| 5. Resend after closing, and NUL in the fund code | backend | A resend returns the first result after the fund closes or its maximum is lowered. NUL answers 400 on subscriptions and 404 on the fund and NAV addresses. | Done, `3080b6f` |

## Rules Muus decided

- The largest subscription is TZS 1,000,000,000. It is set for each fund. Staff can lower it but never raise it above that, and the database enforces this.
- A fund's maximum can never be lower than its minimum amounts. The admin and the database refuse it.
- A pending subscription above the new maximum, saved before this change, stays pending, is listed for staff and does not stop the others.
- A resent request returns the first result, even after the fund closed or its maximum was lowered.
- Holdings and subscriptions are view only in the admin, because Save there could undo a pricing run at the same moment.

## Rules decided but not built yet

- The cut-off is 15:00 Dar es Salaam. Later requests take the next day's NAV. A missing NAV means wait.
- A subscription fails when its fund closes before pricing, or when staff reject it with a reason.

## Known gaps

- Payment is not part of this work. Subscriptions are priced without proof of payment.
- Pricing compares calendar dates only, so the 15:00 cut-off is not applied, and a later NAV can price an older request.
- Nothing sets the failed status. A closed fund's pending requests can still be priced.
- There is no way to correct a wrong published NAV. Direct SQL and the queryset methods `update()`, `bulk_update()` and `delete()` can still change or delete one.
- A draft NAV that is published at the moment someone bulk deletes it can still be deleted, unless pricing used it.
- When a NAV is published while someone else submits its form, the NAV is safe but that person sees a server error page.
- Direct SQL can store NaN as a NAV, because PostgreSQL counts it as above zero. The admin and the models refuse it.
- The two minimum amounts of a fund can be zero or negative.
- The public API reads the limits from the replica, so just after a change it can show the old ones for a short time. The subscription address checks the primary database.
- The API schema marks the maximum as optional, although the API always sends it. This matters only to a client generated from the schema.
- The admin reads funds from the replica. If the replica is behind, saving a fund can write back an old limit.
- No test proves that the fund limits are read from the primary database, because the test settings have no replica.
- Before deploying, check that no fund has a minimum above TZS 1,000,000,000 and that no stored NAV is zero or negative. The migrations stop if one does, and `deploy.sh` has already put the new code on disk by then.
- A pending request above TZS 1,000,000,000 can never be priced, so every pricing run that covers it settles the others and then ends with an error. This lasts until rejecting with a reason is built.
- Staff see the unpriced subscriptions only in the error of the pricing command and in the log. The admin has no list of them.
- A deadlock or a lock timeout stops the pricing run, like a lost connection. What was settled stays settled and running it again is safe.
- The pricing service must not be called inside another transaction. If it is, a run with an unpriced record undoes everything while its error still says some were settled. Nothing calls it that way today.
- The database does not refuse a subscription amount of zero or less, or a holding that is not a number. The API and the admin do not allow them, so only direct SQL or a script could store one.
- The time a holding was last updated does not change when units are credited, so the admin shows an old time.
- The page for adding a holding in the admin opens but always ends in a server error. It cannot create units.
- No test proves that a holding survives when staff try to delete its client or its fund. The models refuse it today.
- Users are managed on the default Django admin page. From reading the code, not tested: staff who may change users could make themselves superuser, while the house rule allows only superusers there.
- A signed-in client can tell a closed fund from an unknown code, by sending a bad amount or a key they used before. Nothing else about the fund is shown.
- A NUL in the Idempotency-Key header gives a server error on the development server. From reading its code, gunicorn refuses such a header before it reaches the app. Nothing is saved.
- A request that has passed the check for a closed fund can still be saved just after staff close that fund.
- `docs/testing/subscriptions.md` lists what no test covers yet. The most important ones: the maximum shown by the API against the one enforced, the holding total after two requests from one client in one run, an exact rounding tie, and an audit line for pricing and NAV changes, which is not built.
