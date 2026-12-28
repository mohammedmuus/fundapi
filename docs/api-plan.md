# API plan

## Funds
- GET /api/v1/funds/ list funds
- GET /api/v1/funds/{code}/nav/ latest NAV for a fund

## Subscriptions
- POST /api/v1/subscriptions/ create a subscription (needs Idempotency-Key header)
  - The amount must be between the fund's minimum and maximum, else 400.
  - The same key and request gives the first result, also after the fund closed.
  - The same key with a different request gives 409.
- GET /api/v1/subscriptions/ list the signed-in client's subscriptions

## Redemptions
- POST /api/v1/redemptions/ create a redemption (needs Idempotency-Key header)
