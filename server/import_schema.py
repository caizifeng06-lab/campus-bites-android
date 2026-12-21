"""Runtime DDL only. Historical files and import logic live outside the service."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_retired(
  offer_id TEXT PRIMARY KEY REFERENCES menu_offers, version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_sources(
  legacy TEXT PRIMARY KEY REFERENCES menu_ids(legacy),
  kind TEXT NOT NULL CHECK(kind IN ('校内','周边')),
  source TEXT NOT NULL, url TEXT NOT NULL, source_date TEXT,
  currency TEXT NOT NULL CHECK(currency='CNY'),
  cents INTEGER CHECK(cents IS NULL OR (typeof(cents)='integer' AND cents>=0)),
  raw TEXT NOT NULL, imported_version INTEGER NOT NULL,
  auto INTEGER NOT NULL CHECK(auto IN (0,1))
);
CREATE INDEX IF NOT EXISTS menu_aliases ON menu_ids(offer_id);
"""
