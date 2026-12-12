// A stand-in for Cloudflare D1 on Node's built-in SQLite, so the service can be tested on any PC
// without installing anything: node --no-warnings server/test/<test>.mjs
import { DatabaseSync } from "node:sqlite";

const WRITE = /^\s*(insert|update|delete|create|alter|drop|replace)\b/i;

export function makeDB(path = ":memory:") {
  const db = new DatabaseSync(path);
  const exec1 = (sql, params) => {
    const st = db.prepare(sql);
    if (WRITE.test(sql) && !/\breturning\b/i.test(sql)) {
      const r = st.run(...params);
      return { results: [], success: true, meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid), rows_read: 0, rows_written: Number(r.changes) } };
    }
    const rows = st.all(...params).map((r) => ({ ...r }));
    return { results: rows, success: true, meta: { changes: 0, rows_read: rows.length, rows_written: 0 } };
  };
  const stmt = (sql, params = []) => ({
    sql, params,
    bind: (...p) => stmt(sql, p.map((v) => (v === undefined ? null : typeof v === "boolean" ? (v ? 1 : 0) : v))),
    all: async () => exec1(sql, params),
    run: async () => exec1(sql, params),
    first: async () => exec1(sql, params).results[0] ?? null,
  });
  return {
    raw: db,
    prepare: (sql) => stmt(sql),
    batch: async (stmts) => {
      db.exec("BEGIN");
      try {
        const out = stmts.map((s) => exec1(s.sql, s.params));
        db.exec("COMMIT");
        return out;
      } catch (e) {
        db.exec("ROLLBACK");
        throw e;
      }
    },
  };
}
