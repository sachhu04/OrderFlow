CREATE TABLE categories (name text PRIMARY KEY);
CREATE TABLE products (id text PRIMARY KEY, sku text NOT NULL UNIQUE, name text NOT NULL,
 description text NOT NULL, category text NOT NULL REFERENCES categories, price integer NOT NULL CHECK(price>0),
 image text NOT NULL, active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX products_by_category ON products(category,name);
CREATE TABLE inventory (product_id text PRIMARY KEY REFERENCES products, available integer NOT NULL CHECK(available>=0), reserved integer NOT NULL DEFAULT 0 CHECK(reserved>=0));
CREATE TABLE reservations (order_id text PRIMARY KEY, fingerprint text NOT NULL,
 state text NOT NULL CHECK(state IN ('HELD','SOLD','RELEASED','EXPIRED')), expires_at timestamptz NOT NULL);
CREATE INDEX reservations_expiry ON reservations(expires_at) WHERE state='HELD';
CREATE TABLE reservation_items (order_id text REFERENCES reservations, product_id text REFERENCES products,
 quantity integer NOT NULL CHECK(quantity>0), PRIMARY KEY(order_id,product_id));
CREATE TABLE inventory_movements (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, product_id text NOT NULL REFERENCES products,
 order_id text, actor text NOT NULL, kind text NOT NULL, available_delta integer NOT NULL, reserved_delta integer NOT NULL,
 reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE catalogue_version (singleton boolean PRIMARY KEY CHECK(singleton), version bigint NOT NULL);
INSERT INTO catalogue_version VALUES(true,1);
