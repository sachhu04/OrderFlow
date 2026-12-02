# API contracts

Open `/api/v1/docs` at the gateway. The `service=inventory` and `service=payments` query options show participant contracts. Service-local `/docs`, `/openapi.json`, `/health`, `/ready` and `/metrics` are available on each API container. Internal routes require the service token and can be called only on the private network. Swagger's browser UI loads its standard JS/CSS distribution from a CDN. The schema endpoints return JSON locally.

| Caller | Method and path | Contract |
| --- | --- | --- |
| Public | POST /api/v1/auth/register or /login under the same prefix | Email and a 10–128-character password, returns token and user |
| Public | GET /api/v1/catalog/categories | Active catalogue categories |
| Public | GET /api/v1/catalog/products | q, category, limit and offset, returns items and total |
| Public | GET /api/v1/catalog/products/{id} | Current price, available balance and description |
| Customer | POST /api/v1/orders | Bearer token and Idempotency-Key, returns a durable receipt |
| Customer | GET /api/v1/orders | Paginated own history |
| Owner or admin | GET /api/v1/orders/{id} | Header, price snapshots and ordered transition history |
| Owner | POST /api/v1/orders/{id}/cancel | Requests release before payment begins |
| Admin | GET /api/v1/admin/stats, /health, /orders | Stored order aggregates, dependency readiness and order-state filtering |
| Admin | POST /api/v1/admin/products | Create zero-stock product |
| Admin | PUT /api/v1/admin/products/{id} | Replace catalogue fields, including activation |
| Admin | POST /api/v1/admin/products/{id}/adjust | Signed stock delta with required reason |
| Admin | GET /api/v1/admin/payments, /reservations, /movements, /events, /audit | Paginated operational records |
| Admin | POST /api/v1/admin/orders/{id}/retry | Re-enqueue a parked Saga and audit the actor |
| Internal | POST /internal/v1/quote | Validate current products and quote a basket |
| Internal | PUT /internal/v1/reservations/{order_id} | Atomic, idempotent hold |
| Internal | POST reservation suffix /confirm or /release | Idempotent sale or release |
| Internal | PUT or GET /internal/v1/payments/{order_id} | Submit a charge or query authoritative status |
| Internal | PUT /internal/v1/refunds/{order_id} | Verify original amount/scenario and issue refund |
| Internal | POST /internal/v1/payment-callback | Consume the unique callback ID for an order |

List endpoints generally accept `limit` from 1 to 100 and a non-negative `offset`. Currency values are USD cents. Product creation requires sku, name, category, description and price. An optional image must be a local product asset path. Changing stock uses `{"delta":5,"reason":"Receiving shipment"}`.

## Submit an order from a shell

With a bearer token from registration or login stored in `TOKEN`, submit a basket.

```sh
curl -i http://localhost:8080/api/v1/orders \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: first-journal-order' \
  -d '{"items":[{"product_id":"notebook","quantity":1}]}'
```

The 202 response shape is `{"id":"<order UUID>","state":"PENDING"}`. Reusing the key with the same canonical request returns the same receipt even if the order has since confirmed. Fetch the ID to get the live state. Different payloads using that user's key return 409. Duplicate product lines, non-integer quantities and out-of-range values return 422. Stock shortages found after acceptance appear in the persisted timeline.

Errors use `{"error":{"message":"...","request_id":"..."}}` for application validation, service errors and access checks. The gateway can return its own transport-level error page. Callers may supply bounded `X-Request-ID` and `X-Correlation-ID` values and receive both headers back. Keep one checkout key for every retry of the same submission. An ambiguous client response is a reason to retrieve the receipt again with that key.
