CREATE TABLE payments (order_id text PRIMARY KEY, amount bigint NOT NULL CHECK(amount>0), scenario text NOT NULL,
 fingerprint text NOT NULL, status text NOT NULL CHECK(status IN ('PENDING','SUCCEEDED','DECLINED','REFUNDED')),
 settle_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE payment_attempts (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, order_id text NOT NULL REFERENCES payments,
 outcome text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE refunds (order_id text PRIMARY KEY REFERENCES payments, fingerprint text NOT NULL, status text NOT NULL CHECK(status IN ('FAILED','SUCCEEDED')),
 attempts integer NOT NULL DEFAULT 1, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE callbacks (id text PRIMARY KEY, order_id text NOT NULL REFERENCES payments, deliveries integer NOT NULL DEFAULT 0, target integer NOT NULL,
 next_at timestamptz NOT NULL DEFAULT now());
