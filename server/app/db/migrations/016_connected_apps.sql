-- Connected apps (MCP): reads by Claude and other agents. Additive only; older builds ignore it.
CREATE TABLE mcp_activity (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  client TEXT NOT NULL,  -- self-reported client name, for display only
  tool TEXT NOT NULL,
  tier TEXT NOT NULL DEFAULT 'read' CHECK (tier IN ('read','write','act')),
  summary TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('done','failed','refused')),
  detail TEXT,
  ms REAL
);
CREATE INDEX mcp_activity_created ON mcp_activity(created_at DESC, id DESC);
