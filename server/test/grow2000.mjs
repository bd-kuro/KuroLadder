// The live database (schema 9, 1500 bots, an act under way) is upgraded to 2000 bots: nothing already there changes,
// the 500 newcomers are unranked at the starting MMR with playing habits, and they start playing.
import { makeDB } from "./d1shim.mjs";
const oldW = (await import(process.argv[2])).default, newW = (await import("../src/index.js")).default;
const env = { DB: makeDB(), ADMIN_KEY: "test", ALLOW_SQL: "1", MIN_GAME_S: "0" };
const sql = (q, ...p) => env.DB.raw.prepare(q).all(...p).map((r) => ({ ...r }));
async function call(w, path, body, now) {
  const real = Date.now; Date.now = () => now * 1000;
  try {
    const headers = { "content-type": "application/json", "x-admin-key": "test" };
    const res = await w.fetch(new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) }), env, { waitUntil() {} });
    const d = await res.json(); if (res.status !== 200) throw new Error(path + " " + JSON.stringify(d)); return d;
  } finally { Date.now = real; }
}
async function adv(w, until) { for (;;) { const r = await call(w, "/admin/tick", { now: until, steps: 1440 }, until); if (r.steps === 0 || r.behind === 0) return; } }
const t0 = 1796000000;
await call(oldW, "/world", undefined, t0);
await adv(oldW, t0 + 3 * 86400);
const before = sql("SELECT COUNT(*) n, SUM(wins+losses) g, SUM(mmr) m FROM bots WHERE state=0")[0];
const sample = sql("SELECT id, mmr, wins, losses, skill, activity FROM bots WHERE id IN (5, 700, 1400)");
console.log("before", before, sql("SELECT value FROM meta WHERE key='schema'")[0]);
const t1 = t0 + 3 * 86400 + 60;
await adv(newW, t1);                     // the once-a-minute step is what upgrades the database
const after = sql("SELECT COUNT(*) n, SUM(wins+losses) g FROM bots WHERE state=0")[0];
const fresh = sql("SELECT COUNT(*) n, MIN(mmr) lo, MAX(mmr) hi, SUM(wins+losses) g, MIN(activity) amin, MAX(activity) amax, COUNT(DISTINCT tz) tz, SUM(joined='') nj FROM bots WHERE id>=2041 AND state=0")[0];
console.log("after", after, "fresh", fresh, sql("SELECT value FROM meta WHERE key IN ('schema','start_mmr')"), "reserve", sql("SELECT COUNT(*) n FROM bots WHERE state=2")[0].n);
const same = JSON.stringify(sample) === JSON.stringify(sql("SELECT id, mmr, wins, losses, skill, activity FROM bots WHERE id IN (5, 700, 1400)"));
if (after.n !== 2000 || fresh.n !== 500 || fresh.g > 20 || fresh.nj !== 0 || after.g < before.g || after.g > before.g + 200) throw new Error("upgrade changed the wrong things");
await call(newW, "/world", undefined, t1 + 5);                       // a second read must not upgrade again
if (sql("SELECT COUNT(*) n FROM bots")[0].n !== 2040 + 620) throw new Error("rows");
const c0 = Date.now();
await adv(newW, t1 + 2 * 86400);
const f2 = sql("SELECT COUNT(*) n, SUM(wins+losses) g, SUM(s_wins+s_losses>=5) ranked, MIN(mmr) lo, MAX(mmr) hi FROM bots WHERE id>=2041 AND state=0")[0];
const all2 = sql("SELECT COUNT(*) n, SUM(s_wins+s_losses>=5) ranked FROM bots WHERE state=0")[0];
console.log("2 days later: fresh", f2, "all", all2, "ms per simulated day", Math.round((Date.now() - c0) / 2));
const lines = (await call(newW, "/world", undefined, t1 + 2 * 86400 + 5)).lines;
console.log("lines", lines);
const wd = await call(newW, "/world", undefined, t1 + 2 * 86400 + 5); console.log("online", wd.online, "in game", wd.in_game, "games/day", wd.games_day);
if (!(f2.g > 1000)) throw new Error("the newcomers are not playing");
console.log("ok");
