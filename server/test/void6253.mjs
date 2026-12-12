// The one-off that calls off game 6253: build the same situation on the live (schema 8) code, then
// let the new code upgrade the database and check every number.   node --no-warnings test/void6253.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql } from "./harness.mjs";
const { default: oldWorker } = await import("/tmp/srv8/index.js");
const env = makeEnv();
const T0 = 1797013800;
const old = async (path, body, token, now) => {
  const headers = { "content-type": "application/json", "x-admin-key": "test" };
  if (token) headers.authorization = "Bearer " + token;
  const realNow = Date.now; Date.now = () => now * 1000;
  try {
    const res = await oldWorker.fetch(new Request("http://test" + path, { method: "POST", headers, body: JSON.stringify(body) }), env, { waitUntil() {} });
    return await res.json();
  } finally { Date.now = realNow; }
};
await old("/admin/tick", { now: T0, steps: 1440 }, null, T0);
const reg = await old("/register", { name: "KuRo", race: "terran" }, null, T0 + 60);
const tok = reg.token; assert.equal(reg.me.id, 1);
const other = await old("/register", { name: "Other", race: "zerg" }, null, T0 + 61);
let tt = T0 + 120;
const play = async (outcome, map, dur) => {
  const q = await old("/queue", { mode: "ranked" }, tok, tt); assert.ok(q.bot, JSON.stringify(q)); tt += dur + 10;
  const r = await old("/result", { outcome, duration: dur, map, my_race: "terran" }, tok, tt); assert.ok(r.counted, JSON.stringify(r)); tt += 30;
  return r;
};
await play("win", "A", 700); await play("loss", "B", 400); await play("win", "C", 700); await play("win", "D", 900);
const p4 = sql(env, "SELECT * FROM players WHERE id=1")[0];
const prog4 = JSON.parse(p4.rec).prog, rec4 = JSON.parse(p4.rec);
// live, his Terran entry came from the per-race upgrade with its peak already set to this rating
sql(env, "UPDATE player_races SET peak=mmr WHERE player_id=1");
const four = sql(env, "SELECT * FROM player_races WHERE player_id=1")[0];
assert.equal(four.placements_left, 1); assert.equal(four.ranked, 0); assert.equal(four.peak, four.mmr);
const fifth = await play("loss", "ThunderbirdAIE", 312);
const gid = sql(env, "SELECT max(id) id FROM games WHERE a=-1")[0].id;
const game = sql(env, "SELECT * FROM games WHERE id=?", gid)[0];
const botBefore = sql(env, "SELECT * FROM bots WHERE id=?", game.b)[0];
const five = sql(env, "SELECT * FROM player_races WHERE player_id=1")[0];
assert.equal(five.ranked, 1); assert.equal(five.losses, 2); assert.ok(five.mmr < four.mmr - 100, "the fifth game cost MMR");
// make it look exactly like the live row
sql(env, "UPDATE games SET id=6253 WHERE id=?", gid);
const otherBefore = sql(env, "SELECT * FROM players WHERE id=2")[0];
const botsSum = sql(env, "SELECT round(sum(mmr), 3) s, sum(wins) w FROM bots WHERE id<>?", game.b)[0];

// the new code takes over: the first request upgrades the database
// (live, that is the next minute's tick)
const up = await call(env, "/admin/tick", { now: tt + 60, steps: 1 }, { now: tt + 60 });
assert.equal(up.status, 200, JSON.stringify(up.data));
assert.equal(sql(env, "SELECT value FROM meta WHERE key='schema'")[0].value, "9");
const e = sql(env, "SELECT * FROM player_races WHERE player_id=1")[0];
const p = sql(env, "SELECT * FROM players WHERE id=1")[0];
const rec = JSON.parse(p.rec), prog = rec.prog;
assert.equal(e.mmr, four.mmr, "rating is exactly what it was after four games");
assert.deepEqual([e.wins, e.losses, e.s_wins, e.s_losses], [3, 1, 3, 1]);
assert.deepEqual([e.placements_left, e.ranked], [0, 1], "placed after four games");
assert.equal(e.streak, 2); assert.equal(e.season_peak, four.mmr); assert.equal(e.peak, Math.max(four.peak, four.mmr));
assert.deepEqual([p.mmr, p.wins, p.losses, p.ranked, p.placements_left], [four.mmr, 3, 1, 1, 0], "the player row mirrors it");
assert.deepEqual(rec.vs, rec4.vs, "record against each race is back to four games");
assert.deepEqual(rec.maps, rec4.maps, "record by map is back to four games");
assert.equal(prog.xp, prog4.xp); assert.equal(prog.g, prog4.g); assert.deepEqual(prog.rx, prog4.rx);
assert.ok(prog.ach.placed, "counts as placed");
const lines = [1323, 2080, 2600, 2960, 3400, 4680], names = ["bronze", "silver", "gold", "platinum", "diamond", "masters"];
const want = names[lines.filter((l, i) => i > 0 && four.mmr >= l).length];
assert.equal(prog.acts["2026-12"].league, want); assert.equal(prog.acts["2026-12"].mmr, Math.round(four.mmr));
for (let i = 2; i <= names.indexOf(want); i++) assert.ok(prog.ach["league_" + names[i]], "league_" + names[i]);
const g2 = sql(env, "SELECT * FROM games WHERE id=6253")[0];
assert.deepEqual([g2.note, g2.delta, g2.winner, g2.a_after, g2.b_after], ["called off", 0, 0, g2.a_mmr, g2.b_mmr]);
const bot = sql(env, "SELECT * FROM bots WHERE id=?", game.b)[0];
assert.ok(Math.abs(bot.mmr - (botBefore.mmr - (game.b_after - game.b_mmr))) < 1e-6, "the bot gives its points back");
assert.deepEqual([bot.wins, bot.s_wins], [botBefore.wins - 1, botBefore.s_wins - 1]);
// nobody else is touched
assert.deepEqual(sql(env, "SELECT * FROM players WHERE id=2")[0], otherBefore);
assert.deepEqual(sql(env, "SELECT round(sum(mmr), 3) s, sum(wins) w FROM bots WHERE id<>?", game.b)[0], botsSum);
// what the app sees
const me = (await call(env, "/ping", {}, { token: tok, now: tt + 120 })).data;
const prof = (await call(env, "/profile?id=-1", undefined, { now: tt + 130 })).data;
assert.equal(prof.who.races.terran.ranked, true); assert.equal(prof.who.races.terran.mmr, four.mmr);
assert.equal(prof.games[0].note, "called off");
const lad = (await call(env, "/ladder", undefined, { now: tt + 140 })).data;
assert.equal(lad.rows.filter((r) => r[0] === -1).length, 1, "on the ladder as a ranked player");
// running the one-off again changes nothing
sql(env, "UPDATE meta SET value='8' WHERE key='schema'");
await call(env, "/admin/tick", { now: tt + 300, steps: 1 }, { now: tt + 300 });
assert.equal(sql(env, "SELECT value FROM meta WHERE key='schema'")[0].value, "9");
assert.deepEqual(sql(env, "SELECT * FROM player_races WHERE player_id=1")[0], e, "idempotent");
assert.equal(sql(env, "SELECT mmr FROM bots WHERE id=?", game.b)[0].mmr, bot.mmr);
// and he can queue a normal ranked game afterwards, at normal (not placement) stakes
const q = (await call(env, "/queue", { mode: "ranked" }, { token: tok, now: tt + 400 })).data; assert.ok(q.bot, JSON.stringify(q));
const r = (await call(env, "/result", { outcome: "win", duration: 600, map: "E", my_race: "terran" }, { token: tok, now: tt + 1010 })).data;
assert.ok(r.counted && r.placement === false && r.delta < 250, JSON.stringify(r));
console.log("void6253: all checks passed", { after_four: four.mmr, after_loss: five.mmr, restored: e.mmr, league: want, next_win: Math.round(r.delta) });
