// How fast does a fresh ladder (everyone on the same MMR, as after a hard reset) spread out far
// enough to fill fixed league lines? Prints the share of ranked bots in each league every few days.
import { makeEnv, advance, sql } from "./harness.mjs";

const LINES = (process.env.LINES || "1323,2080,2600,2960,3400,4680,5437").split(",").map(Number);
const DAYS = Number(process.env.DAYS || 28);
const env = makeEnv();
const T0 = Date.UTC(2027, 0, 1, 5) / 1000;          // first act of an episode: a hard reset
await advance(env, T0 + 60);
// the same as a full reset: everyone on the average skill, records wiped
const start = sql(env, "SELECT round(avg(skill)) s FROM bots WHERE state=0")[0].s;
env.DB.raw.exec(`UPDATE bots SET mmr=${start}, peak=0, season_peak=0, wins=0, losses=0, s_wins=0, s_losses=0, streak=0, rec='{}'`);
env.DB.raw.exec(`INSERT OR REPLACE INTO meta (key,value) VALUES ('start_mmr','${start}')`);
console.log("start MMR", start, "lines", LINES.join(" "));
const names = ["Bronze", "Silver", "Gold", "Plat", "Diamond", "Masters", "M1+"];
for (let d = 1; d <= DAYS; d++) {
  await advance(env, T0 + d * 86400);
  if (d % 2 && d !== DAYS) continue;
  const rows = sql(env, `SELECT mmr FROM bots WHERE state=0 AND s_wins+s_losses>=5 ORDER BY mmr DESC`).map((r) => r.mmr);
  const n = rows.length, cnt = new Array(7).fill(0);
  for (const m of rows) { let i = 0; while (i < 6 && m >= LINES[i + 1]) i++; cnt[i]++; }
  const top50 = rows[Math.min(49, n - 1)];
  console.log(`day ${String(d).padStart(2)}: ranked ${n}, top ${Math.round(rows[0])}, 50th ${Math.round(top50)}, bottom ${Math.round(rows[n - 1])} | ` +
    names.map((x, i) => `${x} ${(100 * cnt[i] / n).toFixed(0)}%`).join(" "));
}
