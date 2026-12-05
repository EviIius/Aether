-- Phone notifications (Web Push). Additive only; older builds ignore these tables.
CREATE TABLE push_devices (
  id TEXT PRIMARY KEY,
  endpoint TEXT NOT NULL UNIQUE,  -- the push service's address for this device
  p256dh TEXT NOT NULL,           -- the device's public key: payloads are encrypted to it
  auth TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  last_sent_at TEXT,
  last_error TEXT
);
-- One signing key (VAPID) for this server. Devices subscribe to its public half.
CREATE TABLE push_key (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  private_pem TEXT NOT NULL,
  public_key TEXT NOT NULL,
  created_at TEXT NOT NULL
);
