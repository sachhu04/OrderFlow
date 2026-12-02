# Monitoring integration contract

An external investigator can use the following read interfaces without an application login or business database credentials on the trusted development host. Run `make observe` for the main project or `make observe-lab` for fault drills. All observation sources contain real request or worker activity. Scenario activation and expected causes live separately in the [operator runbook](runbooks/failures.md).

| Interface | Main / lab port | Retrieval |
| --- | --- | --- |
| Prometheus | 9090 / 19090 | GET /api/v1/query, /api/v1/query_range, /api/v1/targets and /api/v1/alerts |
| Loki | 3100 / 13100 | GET /loki/api/v1/query_range with LogQL and a time interval |
| Jaeger | 16686 / 26686 | GET /api/services, /api/traces?service=orders, /api/traces/{trace_id} |
| Grafana | 3001 / 13001 | Dashboard UID orderflow, provisioned sources prom, loki and jaeger |
| Gateway | 8080 / 18080 | GET /health returns service, status, version and commit |
| Per-service checks | Private network, port 8000 | GET /health checks process liveness. GET /ready reads the migration table and pings Redis. |

## Start from a symptom

1. Query `sum by (job, status) (rate(orderflow_http_requests_total{status=~"5.."}[2m]))` to locate a failing API. Use `histogram_quantile(0.95, sum by (le,job) (rate(orderflow_http_seconds_bucket[5m])))` for observed HTTP tail latency. A quiet system may have empty rates.
2. Compare `orderflow_pool_checked_out`, `orderflow_queue_depth{job="worker"}`, `increase(orderflow_task_failures_total[5m])` and `increase(orderflow_inventory_failures_total[5m])`. Queue depth samples the Redis ready list and excludes tasks already reserved by workers. Pool gauges are instantaneous and may miss brief peaks.
3. Search Loki with `{job="orderflow", service="orders"} | json | severity="ERROR"`. For a specific purchase, use `{job="orderflow"} | json | order_id="<order UUID>"`. For an HTTP error a customer reports, search `request_id`. Read the timestamp, service, error class, correlation ID and trace ID.
4. Retrieve the trace by ID. An order's trace starts at submission, crosses the quote call and resumes in a worker span for each durable step. HTTPX injects trace headers in outbound participant calls. The outbox stores the W3C carrier across restarts. Periodic maintenance and delayed payment callbacks can have independent traces. Join those using the order identifier and timestamps.
5. Compare `sum by (outcome) (increase(orderflow_payment_outcomes_total[5m]))` with the terminal duration histogram `orderflow_order_seconds_bucket`. Distinguish accepted HTTP submissions from confirmed orders. Current balances and revenue are administrative business views.
6. Poll Prometheus's alerts API for `OrderFlowServiceDown` and `OrderFlowServerErrors`. This installation provides a pull-based alert feed. Persist the alert labels and active timestamp when integrating a webhook forwarder. No external destination is preconfigured.

For example, the following standard endpoints can be queried from any language.

```sh
curl -G http://localhost:9090/api/v1/query --data-urlencode 'query=up'
curl -G http://localhost:3100/loki/api/v1/query_range --data-urlencode 'query={job="orderflow",service="worker"} | json'
curl http://localhost:16686/api/services
curl http://localhost:8080/health
```

## Sources and versions

`shared/telemetry.py` defines metric names and log fields. Prometheus labels have bounded route templates, state, outcome, operation and status dimensions. Request and order IDs stay in logs and spans. Alloy tails rotated application JSON logs on a read-only shared volume and forwards them to Loki. The collector batches OTLP/HTTP spans for Jaeger. Grafana's data sources and dashboard are under `infrastructure/grafana`.

Set `DEPLOYMENT_VERSION` and `GIT_SHA` before running the stack to attach a build identifier. Health responses include the configured commit, and log records and trace resources carry the deployment version. No project commit was supplied for this build, so the default commit reference is `local`. Supply the real commit during a versioned deployment.

The dependency map is in [the architecture diagram](../README.md). Orders calls inventory synchronously for quotes. The worker calls inventory and payments for durable steps. Payments calls orders to deliver callback hints. Prometheus scrapes three APIs and the worker. These endpoints are loopback-only and development telemetry can contain operational identifiers. Use authenticated read-only access, encrypted transport and defined retention for a remote integration. Jaeger all-in-one uses ephemeral trace storage here.
