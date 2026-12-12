// Act and tournament titles (1.7.1): node --no-warnings server/test/titles.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql, advance } from "./harness.mjs";

const T0 = Date.UTC(2027, 0, 1, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
await call(env, "/ladder", undefined, { now: T0 });
let t = T0 + 60;
const r = await call(env, "/register", { name: "Titler", race: "zerg" }, { now: t });
const tok = r.data.token;
async function game(outcome) {
  await call(env, "/queue", { mode: "ranked", race: "zerg" }, { token: tok, now: t });
  t += 600;
  const x = await call(env, "/result", { outcome, duration: 590, map: "Test", my_race: "zerg" }, { token: tok, now: t });
  assert.equal(x.status, 200, JSON.stringify(x.data));
  t += 30;
  return x.data;
}
// no act title before placements are done
let me = (await game("win")).me;
assert.equal(Object.keys(me.rec.prog.acts || {}).length, 0);
let bad = await call(env, "/me", { title: "act:2027-01" }, { token: tok, now: t });
assert.equal(bad.status, 400);
for (let i = 0; i < 4; i++) me = (await game("win")).me;
const badge = me.rec.prog.acts["2027-01"];
assert.ok(badge && badge.no === 0 && badge.league && (badge.league === "grandmaster" ? badge.tier === 0 : badge.tier >= 1), JSON.stringify(badge));
let ok = await call(env, "/me", { title: "act:2027-01" }, { token: tok, now: t });
assert.equal(ok.status, 200, JSON.stringify(ok.data));
assert.equal(ok.data.me.rec.prog.title, "act:2027-01");
// an act you did not play gives no title
assert.equal((await call(env, "/me", { title: "act:2026-12" }, { token: tok, now: t })).status, 400);
// a badge saved before 1.7.1 has no act number: it gets one from the month
const row = (await sql(env, "SELECT rec FROM players WHERE name='Titler'"))[0];
const rec = JSON.parse(row.rec); rec.prog.acts["2026-12"] = { league: "gold", mmr: 2700, race: "zerg" };
await sql(env, "UPDATE players SET rec=? WHERE name='Titler'", JSON.stringify(rec));
ok = await call(env, "/me", { title: "act:2026-12" }, { token: tok, now: t });
assert.equal(ok.status, 400, "month before act 0 has no act number");
// a tournament win gives that act's champion title
assert.equal((await call(env, "/me", { title: "champ:2027-01:cup" }, { token: tok, now: t })).status, 400);
t += 600;
const tr = await call(env, "/trophy", { kind: "cup", place: "Champion", event: "Kuro Cup" }, { token: tok, now: t });
assert.equal(tr.status, 200, JSON.stringify(tr.data));
assert.deepEqual(tr.data.me.rec.prog.champ["2027-01"], { no: 0, won: { cup: 1 } });
ok = await call(env, "/me", { title: "champ:2027-01:cup" }, { token: tok, now: t });
assert.equal(ok.status, 200, JSON.stringify(ok.data));
assert.equal((await call(env, "/me", { title: "champ:2027-01:major" }, { token: tok, now: t })).status, 400);
// achievement titles still work
assert.equal((await call(env, "/me", { title: "first_win" }, { token: tok, now: t })).status, 200);
assert.equal((await call(env, "/me", { title: "wins_250" }, { token: tok, now: t })).status, 400);
// the pro circuit (1.8): tiers, pro titles and circuit trophies, no Grandmaster needed
assert.equal((await call(env, "/me", { title: "pro:2027-01" }, { token: tok, now: t })).status, 400);
ok = await call(env, "/me", { pro_tier: "t2" }, { token: tok, now: t });
assert.equal(ok.status, 200, JSON.stringify(ok.data));
assert.deepEqual(ok.data.me.rec.prog.pro["2027-01"], { no: 0, tier: "t2" });
assert.equal((await call(env, "/me", { title: "pro:2027-01" }, { token: tok, now: t })).status, 400, "Challengers is no pro title");
ok = await call(env, "/me", { pro_tier: "t1" }, { token: tok, now: t });
assert.equal(ok.data.me.rec.prog.pro["2027-01"].tier, "t1");
assert.ok(ok.data.me.rec.prog.ach.turn_pro, "turned pro");
ok = await call(env, "/me", { pro_tier: "t2" }, { token: tok, now: t });
assert.equal(ok.data.me.rec.prog.pro["2027-01"].tier, "t1", "a pro stays a pro for the act");
assert.equal((await call(env, "/me", { title: "pro:2027-01" }, { token: tok, now: t })).status, 200);
assert.equal((await call(env, "/me", { pro_tier: "boss" }, { token: tok, now: t })).status, 200);
for (const kind of ["challengers", "pro_league", "kwc"]) {
  t += 600;
  const x = await call(env, "/trophy", { kind, place: "Champion", event: kind }, { token: tok, now: t });
  assert.equal(x.status, 200, kind + " " + JSON.stringify(x.data));
  assert.equal(x.data.me.rec.prog.champ["2027-01"].won[kind], 1);
  assert.ok(x.data.me.rec.prog.ach[kind + "_champ"], kind + "_champ");
}
assert.equal((await call(env, "/me", { title: "champ:2027-01:kwc" }, { token: tok, now: t })).status, 200);
assert.equal((await call(env, "/me", { title: "turn_pro" }, { token: tok, now: t })).status, 200);
assert.equal((await call(env, "/trophy", { kind: "nope", place: "Champion" }, { token: tok, now: t + 900 })).status, 400);
// circuit trophies earn no points in the old shared Pro Cup table
assert.equal((await sql(env, "SELECT COUNT(*) AS n FROM pro_points"))[0].n, 0);
console.log("titles: all checks passed");
