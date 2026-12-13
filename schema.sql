CREATE TABLE IF NOT EXISTS restaurants (
 id TEXT PRIMARY KEY, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dining_tables (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 label TEXT NOT NULL, token TEXT NOT NULL UNIQUE, UNIQUE(restaurant_id,label)
);
CREATE TABLE IF NOT EXISTS menu (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 name TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL,
 price_paise INTEGER NOT NULL CHECK(price_paise >= 0),
 stock INTEGER NOT NULL CHECK(stock >= 0), active INTEGER NOT NULL CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS orders (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 table_id TEXT NOT NULL REFERENCES dining_tables(id), tracking_token TEXT NOT NULL UNIQUE,
 visit_id TEXT NOT NULL, party_size INTEGER NOT NULL CHECK(party_size BETWEEN 1 AND 30),
 created_at TEXT NOT NULL, paid_at TEXT, business_date TEXT,
 payment_status TEXT NOT NULL CHECK(payment_status IN ('PENDING','FAILED','PAID')),
 payment_ref TEXT UNIQUE, status TEXT NOT NULL CHECK(status IN ('AWAITING_PAYMENT','NEW','PREPARING','READY','SERVED')),
 total_paise INTEGER NOT NULL CHECK(total_paise >= 0)
);
CREATE TABLE IF NOT EXISTS order_items (
 order_id TEXT NOT NULL REFERENCES orders(id), item_id TEXT NOT NULL REFERENCES menu(id),
 name TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty > 0),
 unit_paise INTEGER NOT NULL CHECK(unit_paise >= 0), PRIMARY KEY(order_id,item_id)
);
CREATE TABLE IF NOT EXISTS order_events (
 id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
 status TEXT NOT NULL, occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_restaurant_day ON orders(restaurant_id,business_date,payment_status);

-- Additive migration: preserves existing menus, tables, and orders.
CREATE TABLE IF NOT EXISTS menu_photos (
 item_id TEXT PRIMARY KEY REFERENCES menu(id), image_b64 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS restaurant_branding (
 restaurant_id TEXT PRIMARY KEY REFERENCES restaurants(id),
 tagline TEXT NOT NULL, logo_b64 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS closed_checkouts (
 order_id TEXT PRIMARY KEY REFERENCES orders(id)
);

-- Additive service features. Existing order and table primary keys remain unchanged.
CREATE TABLE IF NOT EXISTS takeaway_points (
 restaurant_id TEXT PRIMARY KEY REFERENCES restaurants(id),
 table_id TEXT NOT NULL UNIQUE REFERENCES dining_tables(id)
);
CREATE TABLE IF NOT EXISTS takeaway_order_tokens (
 order_id TEXT PRIMARY KEY REFERENCES orders(id),
 collection_token TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS order_item_instructions (
 order_id TEXT NOT NULL, item_id TEXT NOT NULL,
 portion INTEGER NOT NULL CHECK(portion > 0),
 instruction TEXT NOT NULL CHECK(length(instruction) BETWEEN 1 AND 160),
 PRIMARY KEY(order_id,item_id,portion),
 FOREIGN KEY(order_id,item_id) REFERENCES order_items(order_id,item_id)
);
CREATE TABLE IF NOT EXISTS service_requests (
 id TEXT PRIMARY KEY, table_id TEXT NOT NULL REFERENCES dining_tables(id),
 reason TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('PENDING','ACKNOWLEDGED','RESOLVED')),
 created_at TEXT NOT NULL, acknowledged_at TEXT, resolved_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS service_one_open_per_table
 ON service_requests(table_id) WHERE status IN ('PENDING','ACKNOWLEDGED');
CREATE INDEX IF NOT EXISTS service_by_table ON service_requests(table_id,created_at);
