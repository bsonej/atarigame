-- Levels made in the hosted editor by anyone. The levels shipped with the game (assets/levels, served from web/data) are not here:
-- the worker lists them itself, always locked.
CREATE TABLE levels (
  name       TEXT PRIMARY KEY,                       -- the file name: lowercase letters, digits, underscores
  text       TEXT NOT NULL,                          -- the level file, as the editor writes it
  title      TEXT NOT NULL DEFAULT '',
  number     REAL NOT NULL,                          -- where the level comes in the game (the '#! number:' line)
  cart       INTEGER NOT NULL DEFAULT 0,             -- the '#! cart:' line
  size       INTEGER NOT NULL,                       -- bytes the level takes (what fits a disk or a cartridge)
  locked     INTEGER NOT NULL DEFAULT 0,             -- set from the admin page: nobody can save over a locked level
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- two levels may not share a number (the built-in levels are checked in the worker)
CREATE UNIQUE INDEX levels_number ON levels (number);

-- wrong admin passphrases, to slow down guessing: after a few in a row an address waits
CREATE TABLE auth_fail (
  ip    TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  since INTEGER NOT NULL
);
