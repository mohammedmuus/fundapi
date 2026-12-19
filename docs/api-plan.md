# API plan

## Funds
- GET /api/v1/funds/ list funds
- GET /api/v1/funds/{code}/nav/ latest NAV for a fund

## Subscriptions
- POST /api/v1/subscriptions/ create a subscription (needs Idempotency-Key header)
- GET /api/v1/subscriptions/ list the signed-in client's subscriptions

## Redemptions
- POST /api/v1/redemptions/ create a redemption (needs Idempotency-Key header)
