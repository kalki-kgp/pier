-- Totals per day, about nobody in particular. kind: visit (page opened), download (/download),
-- new (the first question from a fresh install), check (the daily one: a Pier in use that day),
-- manual (Check for Updates… in the menu).
CREATE TABLE IF NOT EXISTS hits (
  day TEXT NOT NULL,
  kind TEXT NOT NULL,
  version TEXT NOT NULL DEFAULT '',
  os TEXT NOT NULL DEFAULT '',
  chip TEXT NOT NULL DEFAULT '',
  macs INTEGER NOT NULL DEFAULT 0,
  since TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '',
  ref TEXT NOT NULL DEFAULT '',
  src TEXT NOT NULL DEFAULT '',
  bot INTEGER NOT NULL DEFAULT 0,
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, kind, version, os, chip, macs, since, country, ref, src, bot)
);
