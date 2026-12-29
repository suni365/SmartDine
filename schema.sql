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


-- V2 dining sessions: separate parties may occupy one physical table.
CREATE TABLE IF NOT EXISTS table_seat_capacity (
 table_id TEXT PRIMARY KEY REFERENCES dining_tables(id),
 capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 30)
);
CREATE TABLE IF NOT EXISTS dining_groups (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 table_id TEXT NOT NULL REFERENCES dining_tables(id),
 join_code TEXT NOT NULL UNIQUE, party_size INTEGER NOT NULL CHECK(party_size BETWEEN 1 AND 30),
 status TEXT NOT NULL CHECK(status IN ('OPEN','BILL_REQUESTED','PAID','CLOSED')),
 created_at TEXT NOT NULL, payment_method TEXT CHECK(payment_method IN ('CASH','ONLINE_TEST')),
 payment_ref TEXT UNIQUE, paid_at TEXT
);
CREATE INDEX IF NOT EXISTS dining_groups_table ON dining_groups(table_id,status);
CREATE TABLE IF NOT EXISTS dining_group_orders (
 order_id TEXT PRIMARY KEY REFERENCES orders(id),
 group_id TEXT NOT NULL REFERENCES dining_groups(id)
);
CREATE INDEX IF NOT EXISTS dining_group_orders_group ON dining_group_orders(group_id);
CREATE TABLE IF NOT EXISTS order_allergies (
 order_id TEXT PRIMARY KEY REFERENCES orders(id),
 allergies TEXT NOT NULL, comment TEXT NOT NULL, acknowledged_at TEXT
);

-- Additive audit table: retains cancelled dine-in orders and their family association.
CREATE TABLE IF NOT EXISTS cancelled_group_orders (
 order_id TEXT PRIMARY KEY REFERENCES orders(id),
 group_id TEXT NOT NULL REFERENCES dining_groups(id),
 cancelled_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cancelled_group_orders_group ON cancelled_group_orders(group_id);

-- Short family invitations are table-scoped aliases, never order credentials.
CREATE TABLE IF NOT EXISTS family_invites (
 group_id TEXT PRIMARY KEY REFERENCES dining_groups(id),
 table_id TEXT NOT NULL REFERENCES dining_tables(id),
 code TEXT NOT NULL CHECK(length(code)=4),
 UNIQUE(table_id,code)
);
CREATE TABLE IF NOT EXISTS family_join_limits (
 table_id TEXT PRIMARY KEY REFERENCES dining_tables(id),
 window_start BIGINT NOT NULL,
 failures INTEGER NOT NULL CHECK(failures>=0)
);

-- Stable, non-reused ticket numbers within a dining group.
CREATE TABLE IF NOT EXISTS dining_order_numbers (
 order_id TEXT PRIMARY KEY REFERENCES orders(id),
 group_id TEXT NOT NULL REFERENCES dining_groups(id),
 order_number INTEGER NOT NULL CHECK(order_number>0),
 UNIQUE(group_id,order_number)
);

-- Version the unpaid bill request so a stale cash-confirmation screen cannot
-- collect a different bill after the group has reopened and ordered again.
CREATE TABLE IF NOT EXISTS dining_bill_requests (
 group_id TEXT PRIMARY KEY REFERENCES dining_groups(id),
 request_id TEXT NOT NULL UNIQUE
);

-- SmartDine V3: additive restaurant-scoped staff, catalogue and payment records.
CREATE TABLE IF NOT EXISTS staff_roles (
 restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 name TEXT NOT NULL, permissions TEXT NOT NULL,
 PRIMARY KEY(restaurant_id,name)
);
CREATE TABLE IF NOT EXISTS staff_users (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 username TEXT NOT NULL, display_name TEXT NOT NULL, role_name TEXT NOT NULL,
 password_hash TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1)),
 UNIQUE(restaurant_id,username),
 FOREIGN KEY(restaurant_id,role_name) REFERENCES staff_roles(restaurant_id,name)
);
CREATE TABLE IF NOT EXISTS staff_sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES staff_users(id),
 expires_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS staff_login_limits (
 restaurant_id TEXT NOT NULL REFERENCES restaurants(id), username TEXT NOT NULL,
 window_start BIGINT NOT NULL, failures INTEGER NOT NULL,
 PRIMARY KEY(restaurant_id,username)
);
CREATE TABLE IF NOT EXISTS audit_log (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 actor_id TEXT, actor_name TEXT NOT NULL, role_name TEXT NOT NULL,
 action TEXT NOT NULL, entity_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
 old_value TEXT NOT NULL, new_value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_restaurant_time ON audit_log(restaurant_id,occurred_at);
CREATE TABLE IF NOT EXISTS menu_categories (
 restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 name TEXT NOT NULL, sort_order INTEGER NOT NULL DEFAULT 0,
 active INTEGER NOT NULL CHECK(active IN (0,1)),
 PRIMARY KEY(restaurant_id,name)
);
CREATE TABLE IF NOT EXISTS menu_item_metadata (
 item_id TEXT PRIMARY KEY REFERENCES menu(id),
 diet TEXT NOT NULL CHECK(diet IN ('UNSPECIFIED','VEG','NON_VEG','VEGAN')),
 featured INTEGER NOT NULL CHECK(featured IN (0,1))
);
CREATE TABLE IF NOT EXISTS payment_entries (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 bill_type TEXT NOT NULL CHECK(bill_type IN ('GROUP','ORDER')),
 bill_id TEXT NOT NULL, line_no INTEGER NOT NULL,
 method TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise >= 0),
 source TEXT NOT NULL CHECK(source IN ('SIMULATION','STAFF_DEMO')),
 collected_at TEXT NOT NULL, business_date TEXT NOT NULL,
 UNIQUE(bill_type,bill_id,line_no)
);
CREATE INDEX IF NOT EXISTS payment_restaurant_day ON payment_entries(restaurant_id,business_date);
CREATE TABLE IF NOT EXISTS menu_item_pairs (
 item_id TEXT NOT NULL REFERENCES menu(id),
 recommended_id TEXT NOT NULL REFERENCES menu(id),
 PRIMARY KEY(item_id,recommended_id),
 CHECK(item_id<>recommended_id)
);

-- V3.1: deployment-controlled subscription entitlements and bounded AI usage.
CREATE TABLE IF NOT EXISTS restaurant_ai_plans (
 restaurant_id TEXT PRIMARY KEY REFERENCES restaurants(id),
 plan TEXT NOT NULL CHECK(plan IN ('PRO','AI_PRO')),
 daily_limit INTEGER NOT NULL CHECK(daily_limit BETWEEN 1 AND 500),
 monthly_limit INTEGER NOT NULL CHECK(monthly_limit BETWEEN 1 AND 10000)
);
CREATE TABLE IF NOT EXISTS ai_usage (
 id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
 actor_id TEXT NOT NULL REFERENCES staff_users(id),
 business_date TEXT NOT NULL, created_at TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('RESERVED','COMPLETED','FAILED')),
 input_tokens INTEGER NOT NULL DEFAULT 0 CHECK(input_tokens>=0),
 output_tokens INTEGER NOT NULL DEFAULT 0 CHECK(output_tokens>=0),
 calls INTEGER NOT NULL DEFAULT 0 CHECK(calls BETWEEN 0 AND 2)
);
CREATE INDEX IF NOT EXISTS ai_restaurant_day ON ai_usage(restaurant_id,business_date);


-- V3.2: additive indexes for live order, billing and paginated audit reads.
CREATE INDEX IF NOT EXISTS menu_restaurant_active ON menu(restaurant_id,active);
CREATE INDEX IF NOT EXISTS orders_restaurant_status_created ON orders(restaurant_id,status,created_at);
CREATE INDEX IF NOT EXISTS orders_restaurant_visit_day ON orders(restaurant_id,visit_id,business_date);
CREATE INDEX IF NOT EXISTS audit_restaurant_time_id ON audit_log(restaurant_id,occurred_at,id);
