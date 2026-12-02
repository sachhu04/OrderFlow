CREATE TABLE users (
 id text PRIMARY KEY, email text NOT NULL UNIQUE, password_hash text NOT NULL,
 role text NOT NULL CHECK (role IN ('customer','admin')), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE orders (
 id text PRIMARY KEY, user_id text NOT NULL REFERENCES users, state text NOT NULL,
 total bigint NOT NULL CHECK(total>=0), scenario text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX orders_customer_recent ON orders(user_id,created_at DESC);
CREATE INDEX orders_state_recent ON orders(state,created_at DESC);
CREATE TABLE order_items (
 order_id text REFERENCES orders, product_id text, name text NOT NULL,
 price integer NOT NULL CHECK(price>=0), quantity integer NOT NULL CHECK(quantity>0),
 PRIMARY KEY(order_id,product_id)
);
CREATE TABLE order_history (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, order_id text NOT NULL REFERENCES orders,
 state text NOT NULL, reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX history_by_order ON order_history(order_id,id);
CREATE TABLE saga_instances (
 order_id text PRIMARY KEY REFERENCES orders, cancel_requested boolean NOT NULL DEFAULT false,
 attempts integer NOT NULL DEFAULT 0, last_error text, parked boolean NOT NULL DEFAULT false
);
CREATE TABLE idempotency_records (
 user_id text REFERENCES users, key text, fingerprint text NOT NULL, order_id text NOT NULL REFERENCES orders,
 PRIMARY KEY(user_id,key)
);
CREATE TABLE outbox_events (
 id text PRIMARY KEY, order_id text NOT NULL REFERENCES orders, carrier jsonb NOT NULL,
 due_at timestamptz NOT NULL DEFAULT now(), deliveries integer NOT NULL DEFAULT 0, done boolean NOT NULL DEFAULT false
);
CREATE INDEX outbox_due ON outbox_events(due_at) WHERE NOT done;
CREATE TABLE processed_events (id text PRIMARY KEY, order_id text NOT NULL REFERENCES orders, processed_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE audit_logs (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, actor text NOT NULL,
 action text NOT NULL, resource text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
