// Per-race ratings (1.7.0): node --no-warnings server/test/races.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql, advance } from "./harness.mjs";

const T0 = Date.UTC(2027, 0, 1, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
await call(env, "/ladder", undefined, { now: T0 });   // brings the new database up to the current schema
let t = T0 + 60;

async function reg(name, race) {
  const r = await call(env, "/register", { name, race }, { now: t });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  return r.data.token;
}
async function game(token, body, outcome, myRace) {
  const q = await call(env, "/queue", { mode: "ranked", ...body }, { token, now: t });
  assert.equal(q.status, 200, JSON.stringify(q.data));
  t += 600;
  const r = await call(env, "/result", { outcome, duration: 590, map: "Test", my_race: myRace }, { token, now: t });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  t += 30;
  return { q: q.data, r: r.data };
}

// 1. a new player: each race starts unrated, with full placements
const a = await reg("Alpha", "zerg");
let g = await game(a, { race: "zerg" }, "win", "zerg");
assert.equal(g.r.race, "zerg");
assert.ok(g.r.delta >= 300, "first placement win is full size: " + g.r.delta);
assert.equal(g.r.placements_left, 4);
assert.equal(g.r.me.races.zerg.wins, 1);
assert.equal(g.r.me.races.terran.wins, 0);

// 2. queueing as another race uses that race's rating, not zerg's
const zergMmr = g.r.after;
g = await game(a, { race: "protoss" }, "loss", "protoss");
assert.equal(g.q.race, "protoss");
assert.equal(g.r.race, "protoss");
assert.ok(Math.abs(g.r.before - zergMmr) > 200, "protoss starts fresh");
assert.equal(g.r.me.races.zerg.wins, 1);
assert.equal(g.r.me.races.protoss.losses, 1);

// 3. Random is a race of its own even though the game is played as one race
g = await game(a, { race: "random" }, "win", "terran");
assert.equal(g.r.race, "random");
assert.equal(g.r.me.races.random.wins, 1);
assert.equal(g.r.me.races.terran.wins, 0);

// 4. an app older than 1.7.0 sends no race: the game counts for the race it played
g = await game(a, {}, "win", "zerg");
assert.equal(g.r.race, "zerg");
assert.equal(g.r.me.races.zerg.wins, 2);

// 5. finish zerg placements: zerg gets a ladder row, others do not
for (let i = 0; i < 3; i++) g = await game(a, { race: "zerg" }, i % 2 ? "loss" : "win", "zerg");
assert.equal(g.r.ranked, true);
assert.equal(g.r.me.races.zerg.ranked, true);
assert.equal(g.r.me.ranked, true, "the player counts as ranked once any race is");
let lad = (await call(env, "/ladder", undefined, { now: t + 120 })).data;
let rows = lad.rows.filter((r) => r[0] < 0);
assert.equal(rows.length, 1);
assert.equal(rows[0][4], "zerg");

// 6. place a second race: two ladder rows for one player, roster lists both races
for (let i = 0; i < 4; i++) g = await game(a, { race: "protoss" }, "win", "protoss");
assert.equal(g.r.me.races.protoss.ranked, true);
t += 300;
lad = (await call(env, "/ladder", undefined, { now: t })).data;
rows = lad.rows.filter((r) => r[0] < 0);
assert.deepEqual(rows.map((r) => r[4]).sort(), ["protoss", "zerg"]);
const ros = (await call(env, "/roster", undefined, { now: t })).data;
assert.equal(ros.races.filter((r) => r[0] < 0).length, 3, "zerg, protoss and random rows");
const prof = (await call(env, "/profile?id=" + rows[0][0], undefined, { now: t })).data;
assert.ok(prof.who.races.zerg && prof.who.races.protoss);
const me = sql(env, "SELECT wins, losses FROM players WHERE name='Alpha'")[0];
const sum = sql(env, "SELECT sum(pr.wins) w, sum(pr.losses) l FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE p.name='Alpha'")[0];
assert.deepEqual([me.wins, me.losses], [sum.w, sum.l], "career totals are the sum of the races");

// 7. friend games count for the race each side queued as
const b = await reg("Bravo", "terran");
const codeA = g.r.me.code;
assert.equal((await call(env, "/friend", { code: codeA }, { token: b, now: t })).status, 200);
const key = "ab".repeat(16);
let f = await call(env, "/friend_game", { key, outcome: "loss", duration: 600, map: "Test", my_race: "zerg", opp_race: "terran", race: "zerg" }, { token: a, now: t });
assert.equal(f.data.status, "waiting");
f = await call(env, "/friend_game", { key, outcome: "win", duration: 600, map: "Test", my_race: "terran", opp_race: "zerg", race: "random" }, { token: b, now: t + 5 });
assert.equal(f.data.status, "rated", JSON.stringify(f.data));
assert.equal(f.data.race, "random");
const bRaces = sql(env, "SELECT pr.race, pr.wins FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE p.name='Bravo'");
assert.deepEqual(bRaces.map((r) => [r.race, r.wins]), [["random", 1]]);
const aZ = sql(env, "SELECT pr.losses FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE p.name='Alpha' AND pr.race='zerg'")[0];
assert.equal(aZ.losses, 2);

// 8. a new act pulls every race back toward the start and asks for placements again
await advance(env, Date.UTC(2027, 1, 3, 5) / 1000);
const after = sql(env, "SELECT pr.race, pr.ranked, pr.placements_left FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE p.name='Alpha'");
assert.ok(after.every((r) => r.ranked === 0 && r.placements_left === 5), JSON.stringify(after));

// 9. upgrading a database from before per-race ratings: the old rating becomes the profile race's
const { default: oldWorker } = await import("/tmp/oldsrv/index.js");
const env2 = makeEnv();
const oldCall = async (path, body, token, now) => {
  const headers = { "content-type": "application/json", "x-admin-key": "test" };
  if (token) headers.authorization = "Bearer " + token;
  const realNow = Date.now; Date.now = () => now * 1000;
  try {
    const res = await oldWorker.fetch(new Request("http://test" + path, { method: "POST", headers, body: JSON.stringify(body) }), env2, { waitUntil() {} });
    return await res.json();
  } finally { Date.now = realNow; }
};
await oldCall("/admin/tick", { now: T0, steps: 1440 }, null, T0);
const tok = (await oldCall("/register", { name: "Oldie", race: "protoss" }, null, T0 + 60)).token;
let tt = T0 + 120;
for (let i = 0; i < 5; i++) {
  await oldCall("/queue", { mode: "ranked" }, tok, tt); tt += 600;
  await oldCall("/result", { outcome: "win", duration: 590, map: "Test", my_race: "protoss" }, tok, tt); tt += 30;
}
const oldRow = sql(env2, "SELECT mmr, ranked, wins FROM players WHERE name='Oldie'")[0];
assert.equal(oldRow.ranked, 1);
const up = await call(env2, "/ping", {}, { token: tok, now: tt + 60 });
assert.equal(up.status, 200, JSON.stringify(up.data));
const mig = sql(env2, "SELECT race, mmr, ranked, wins FROM player_races");
assert.deepEqual(mig.map((r) => [r.race, r.mmr, r.ranked, r.wins]), [["protoss", oldRow.mmr, 1, 5]]);
const lad2 = (await call(env2, "/ladder", undefined, { now: tt + 200 })).data;
assert.equal(lad2.rows.filter((r) => r[0] < 0).length, 1);

console.log("races: all checks passed");
