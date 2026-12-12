// KuroLadder shared ladder service (Cloudflare Worker + D1).
//
// One world for everyone: 1000 bots play each other in real time (a simulated game lasts as long
// as a real one), players register and report their own games against bots, and everybody sees the
// same standings. The simulation is the same model as the app's own (app/kuroladder/sim.py).
//
// Built to fit the free plan: heavy work (daily changes, standings) is done inside SQLite, and the
// once-a-minute tick only touches the handful of bots that are actually in a game or a queue.

import SEED from "./seed.js";
import SEED2 from "./seed2.js";
import SEED3 from "./seed3.js";

const VERSION = 1;
const STEP = 60, SLOT = 900, SLOTS_PER_DAY = 96, MAX_CATCHUP = 45 * 86400;
const TARGET_BOTS = 2000, HUMAN_MAX = 7000;      // ladder size; the best a person gets (skill, not MMR: MMR has no cap)
const K_BASE = 44, SCALE = 600, PLACEMENTS = 5, KEEP_GAMES = 160000;
const MAPS = SEED.maps;
const LEAGUE_GUESS = { bronze: 1500, silver: 2000, gold: 2550, platinum: 3050, diamond: 3700, masters: 4700, unsure: 2600 };
const RACES = ["terran", "zerg", "protoss"];
const HOUR_CURVE = (() => {
  const h = [0.45, 0.30, 0.20, 0.14, 0.12, 0.14, 0.22, 0.38, 0.55, 0.70, 0.82, 0.95,
    1.05, 1.10, 1.12, 1.18, 1.30, 1.50, 1.75, 1.98, 2.10, 2.00, 1.55, 0.95];
  const avg = h.reduce((a, b) => a + b, 0) / 24;
  return h.map((x) => x / avg);
})();
const STYLE_EDGE = {
  "cheese|macro": 90, "cheese|standard": 25, "cheese|turtle": -45, "cheese|harass": 20, "cheese|allin": -10,
  "allin|macro": 70, "allin|turtle": -60, "allin|standard": 15, "macro|turtle": 50, "macro|standard": 20,
  "macro|harass": -20, "timing|macro": 30, "timing|turtle": -20, "harass|turtle": 40, "harass|standard": 10,
  "standard|turtle": 15,
};
// One ladder for everyone; each player says which server they'd normally play on. Bots play on the
// server their hours fit: the Americas, Europe, or Korea and the rest of Asia and Oceania.
const REGIONS = ["NA", "EU", "KR", "CN"];
const BOT_REGION = "CASE WHEN tz <= -3 THEN 'NA' WHEN tz <= 4 THEN 'EU' WHEN tz <= 8 THEN 'CN' ELSE 'KR' END";
const cleanRegion = (r) => (REGIONS.includes(String(r || "").toUpperCase()) ? String(r).toUpperCase() : null);

const SIM_FIELDS = "id,name,race,style,gg,tilt,skill,mmr,peak,season_peak,wins,losses,s_wins,s_losses,streak,form," +
  "off_t,off_z,off_p,fav_map,bad_map,pot,learn,perf,last_opp,rec,last_played";
const PUBLIC_BOT = "id,name,clan,country,race,style,manner,gg,mmr,peak,season_peak,wins,losses,s_wins,s_losses,streak," +
  "last_played,joined,bg,arc,rec,state," + BOT_REGION + " AS region";
const PUBLIC_PLAYER = "id,name,race,country,mmr,peak,season_peak,wins,losses,s_wins,s_losses,streak,best_streak," +
  "placements_left,ranked,created,last_seen,status,rec,region,avatar";      // never the webhook

// ------------------------------------------------------------------ small helpers
const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const uniform = (a, b) => a + (b - a) * Math.random();
const choice = (a) => a[Math.floor(Math.random() * a.length)];
const gauss = (mu, sd) => mu + sd * Math.sqrt(-2 * Math.log(1 - Math.random())) * Math.cos(2 * Math.PI * Math.random());
const expected = (a, b) => 1 / (1 + Math.pow(10, -(a - b) / SCALE));
const r1 = (v) => Math.round(v * 10) / 10;
// Acts and episodes (as in Valorant). An act is one calendar month; three acts make an episode. A new
// act is a soft reset: everyone's MMR is pulled a quarter of the way back to the starting line and
// the five placement games are worth a third as much. A new episode is a hard reset: everyone is back
// on the starting MMR with full-size placements. What a bot has learned is never reset.
const ACTS_PER_EPISODE = 3, SOFT_PULL = 0.25, SOFT_PLACEMENT = 1 / 3;
const hardAct = (seasonNo) => (Number(seasonNo) || 0) % ACTS_PER_EPISODE === 0;
const provisionalK = (games, seasonNo) => K_BASE * (1 + (hardAct(seasonNo) ? 3.5 : 1.0) * Math.exp(-games / 12));
const playerK = provisionalK;      // a human's games move them exactly as far as a bot's do
const isRanked = (b) => b.s_wins + b.s_losses >= PLACEMENTS;

// ---- how a human's MMR moves (the app has the same rules in core.py: human_delta)
// Placement games are worth 300 to 500 each: 400 against an equal opponent, more for an upset, never
// less than 300. After that every game
// moves you at least 50 when the opponent is within two ranks (Gold 1 to Gold 3 is two ranks) and at
// least 25 when they are further away (except a win over someone far below you), and a streak of three or more in either direction makes each
// game count for more: +15% a game, up to +60%.
const PLACEMENT_MIN = 300, PLACEMENT_MAX = 500, MIN_NEAR = 50, MIN_FAR = 25, START_MMR = 2600;
// ---- leagues are fixed MMR lines (1.7.1): Korea's league lines (Blizzard's 1v1 MMR ranges, 2022
// season 3). Cross a line and the league changes straight away. The ladder is fresh for everyone, so
// the first to climb get there first. Grandmaster is not a line: it is the top 50 of the ladder,
// and only players at or above the Masters line count, so it can hold fewer than 50 early on.
// Same rule in the app: core.lines_from.
const DEFAULT_LINES = [1323, 2080, 2600, 2960, 3400, 4680, 5437];   // Bronze floor, Silver, Gold, Platinum, Diamond, Masters, Masters 1 top
const GM_SIZE = 50, LINES_MIN_PLAYERS = 20;
function linesFrom(mmrsDesc) {
  const n = mmrsDesc.length;
  // Grandmaster: the top 50, and only players who have reached the Masters line (so early in an act it can hold fewer than 50)
  let gmN = 0;
  while (gmN < GM_SIZE && gmN < n && mmrsDesc[gmN] >= DEFAULT_LINES[5]) gmN++;
  return { lines: DEFAULT_LINES.slice(), gm_n: gmN, gm_cut: gmN ? Math.round(mmrsDesc[gmN - 1] * 10) / 10 : null, n };
}
let LINES = DEFAULT_LINES.slice(), GM_N = 0, GM_CUT = null, LINES_N = 0;
let SR_OFFSET = 0;              // average of (MMR - skill rating) over ranked bots: turns a skill rating into "about what MMR"
function useLines(raw) {
  const d = typeof raw === "string" ? safeParse(raw) : raw;
  if (!d || !Array.isArray(d.lines) || d.lines.length !== 7) return;
  LINES = d.lines; GM_N = d.gm_n || 0; GM_CUT = d.gm_cut == null ? null : d.gm_cut; LINES_N = d.n || 0; SR_OFFSET = Number(d.offset) || 0;
}
async function refreshLines(env, t) {
  const [bots, humans] = await batch(env, [
    run(env, `SELECT id, mmr, skill, wins, losses, tilt FROM bots WHERE state=0 AND s_wins+s_losses>=${PLACEMENTS}`),
    run(env, "SELECT pr.mmr FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE pr.ranked=1 AND p.banned=0"),
  ]);
  const d = linesFrom([...bots.results, ...humans.results].map((r) => r.mmr).sort((a, b) => b - a));
  const nb = bots.results.length;
  d.offset = nb >= LINES_MIN_PLAYERS ? Math.round(bots.results.reduce((sum, b) => sum + b.mmr - strength(b), 0) / nb) : 0;
  d.at = t;
  useLines(d);
  await go(setMeta(env, "lines", JSON.stringify(d)));
}
function tierIndex(mmr) {
  for (let i = 0; i < 6; i++) {
    const lo = LINES[i], hi = LINES[i + 1];
    if (mmr < hi) return i * 3 + clamp(Math.floor((mmr - lo) / ((hi - lo) / 3)), 0, 2);
  }
  // above Masters 1 the steps carry on at the same width, so "two ranks apart" still means something up there
  return 18 + Math.floor((mmr - LINES[6]) / ((LINES[6] - LINES[5]) / 3));
}
const streakMult = (n) => (n >= 3 ? Math.min(1.6, 1 + 0.15 * (n - 2)) : 1);
// Bots use the same placements and the same step size, but not the minimums or the streak bonus:
// across 1,500 bots those push the strong up and the weak down a little every game, and the whole
// ladder stretches until MMR stops meaning skill (tested: +2,400 at the top in four weeks).
function humanDelta(p, oppMmr, won, seasonNo, bot = false) {
  const placement = p.placements_left !== undefined ? p.placements_left > 0 : p.s_wins + p.s_losses < PLACEMENTS;
  const surprise = Math.abs((won ? 1 : 0) - expected(p.mmr, oppMmr));      // 0 = as expected, 1 = a huge upset
  if (placement) {
    // a soft act's placements are smaller, but only for a rating that has been ranked before: a new
    // account, or a race you have never placed with, gets full-size placements whenever it starts
    const mag = (PLACEMENT_MIN + (PLACEMENT_MAX - PLACEMENT_MIN) * surprise) * (hardAct(seasonNo) || !(p.peak > 0) ? 1 : SOFT_PLACEMENT);
    return won ? mag : -mag;
  }
  const raw = playerK(p.s_wins + p.s_losses, seasonNo) * surprise;
  if (bot) return won ? raw : -raw;
  // The minimum: 50 within two ranks, 25 further apart. One exception: beating someone more than two
  // ranks BELOW you is worth only what the odds say, or whoever is on top could farm weaker players
  // and climb without end.
  const gap = tierIndex(p.mmr) - tierIndex(oppMmr);
  const floor = Math.abs(gap) <= 2 ? MIN_NEAR : won && gap > 2 ? 0 : MIN_FAR;
  let mag = Math.max(raw, floor);
  if (!placement) {
    const run = won ? (p.streak > 0 ? p.streak + 1 : 1) : (p.streak < 0 ? -p.streak + 1 : 1);
    mag *= streakMult(run);
  }
  return won ? mag : -mag;
}
// The first day of a season everyone wants their rank back: people play far more than usual.
// The first hours are the busiest of all (everyone piles in at once).
const DAY_ONE_BOOST = 3, OPENING_HOURS = 3, OPENING_BOOST = 6;
const PLACEMENT_RUSH = 6;
const BUSY = 1.6;               // everyone sits down to play this much more often than their habits say (a fuller ladder at any hour)
// ---- a bot's hidden skill rating: how well it plays right now. MMR is only the visible number and
// never feeds back into this. Same rules in the app: core.strength.
//
// 1. Nobody arrives on a new ladder at full strength: it is a new game for everyone. A bot that is
//    better than the common starting level begins there and unlocks the rest by playing, slowly:
//    about a third after 120 games, two thirds after 330, nine tenths after 700. Someone who plays a
//    lot is near their level within an act; most take an act or two; a casual takes much longer, so a
//    weaker bot that simply plays more can out-rank a stronger one for a while. A few prodigies
//    (about one in fifty) get there four times faster. Resets never take any of it away.
// 2. Learning is not a straight line. Every bot has its own rhythm: every 50 to 160 games it starts
//    reworking something and plays worse for a while (40 to 280 MMR at the bottom of the dip) before
//    coming out ahead of where it was. Some bots dip nearly every cycle, some rarely.
// 3. Now and then a bot simply has a bad week (the more it tilts, the more often), and once in a
//    while a hot one.
// All three are worked out from the bot's id, its games played and the clock, so nothing is stored.
const UNLOCK_GAMES = 300;
const BOT_MMR_MAX = 7400;       // no bot ranks above the very best real players (Serral, Clem, Maru: about 7,000 to 7,400)
let ENTRY_START = START_MMR;      // where a race's rating starts: the same start players register on
let UNLOCK_BASE = 2764;         // the common starting MMR; refreshed from meta.start_mmr whenever it is read
let CLOCK = 0;                  // the ladder's time, set by whoever is about to ask how a bot plays
const WEEK = 604800;
function mix(a, b) {            // a repeatable number in [0, 1) for a pair of integers
  let x = (Math.imul(a | 0, 0x9E3779B1) ^ Math.imul(b | 0, 0x85EBCA6B)) >>> 0;
  x ^= x >>> 16; x = Math.imul(x, 0x7FEB352D) >>> 0;
  x ^= x >>> 15; x = Math.imul(x, 0x846CA68B) >>> 0;
  x ^= x >>> 16;
  return (x >>> 0) / 4294967296;
}
const prodigy = (id) => mix(id, 7) < 0.02;
function learningDip(id, games) {
  const len = Math.floor(50 + 110 * mix(id, 1));                   // this bot's cycle, in games
  const cycle = Math.floor(games / len), pos = (games % len) / len;
  const share = 0.2 + 0.25 * mix(id, 2);                           // how much of a cycle is spent reworking
  if (pos >= share || mix(id, 200 + cycle) < 0.15 + 0.4 * mix(id, 5)) return 0;   // some cycles go clean
  const depth = (60 + 140 * mix(id, 3)) * (0.6 + 0.8 * mix(id, 100 + cycle));
  return depth * Math.sin(Math.PI * pos / share);
}
function weekSwing(id, tilt, t) {
  const w = t / WEEK + mix(id, 4);                                 // everyone's week turns over at a different hour
  const wi = Math.floor(w), pos = w - wi;
  const roll = mix(id, 1000 + wi), ramp = Math.min(1, pos * 7, (1 - pos) * 7);   // a day to slide in, a day to come out
  if (roll < 0.05 + 0.06 * (tilt || 0)) return -(120 + 240 * mix(id, 2000 + wi)) * ramp;
  if (roll > 0.96) return (60 + 120 * mix(id, 3000 + wi)) * ramp;
  return 0;
}
function strength(b) {
  let s = b.skill;
  if (s > UNLOCK_BASE) s = UNLOCK_BASE + (s - UNLOCK_BASE) * (1 - Math.exp(-(b.wins + b.losses) / (prodigy(b.id) ? UNLOCK_GAMES / 4 : UNLOCK_GAMES)));
  return Math.max(600, s - learningDip(b.id, b.wins + b.losses) + weekSwing(b.id, b.tilt, CLOCK));
}
// How strong a bot is for YOUR game: what it will actually play at while it is new, its MMR once settled.
const est = (b) => { const w = Math.min(1, (b.s_wins + b.s_losses) / 20); return w * b.mmr + (1 - w) * (strength(b) + SR_OFFSET); };
const seasonKey = (ts) => new Date(ts * 1000).toISOString().slice(0, 7);
function seasonEnd(ts) {
  const d = new Date(ts * 1000);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1) / 1000;
}
function styleEdge(a, b, skill) {
  let e = STYLE_EDGE[a + "|" + b];
  if (e === undefined) e = -(STYLE_EDGE[b + "|" + a] || 0);
  return e * clamp(1.25 - skill / 6000, 0.3, 1.0);
}
const json = (data, status = 200) => new Response(typeof data === "string" ? data : JSON.stringify(data),
  { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });
const fail = (status, message) => json({ error: message }, status);

const run = (env, sql, ...p) => env.DB.prepare(sql).bind(...p);
// Rows the database read and wrote, as Cloudflare bills them. Saved once a minute with the ladder's state.
const USAGE = { r: 0, w: 0 };
const count = (meta) => { if (meta) { USAGE.r += meta.rows_read || 0; USAGE.w += meta.rows_written || 0; } };
const all = async (env, sql, ...p) => { const res = await run(env, sql, ...p).all(); count(res.meta); return res.results; };
const first = async (env, sql, ...p) => (await all(env, sql, ...p))[0] ?? null;
const batch = async (env, stmts) => { const res = await env.DB.batch(stmts); for (const r of res) count(r.meta); return res; };
const go = async (stmt) => { const res = await stmt.run(); count(res.meta); return res; };

// ------------------------------------------------------------------ database
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)",
  `CREATE TABLE IF NOT EXISTS bots (
    id INTEGER PRIMARY KEY, name TEXT, clan TEXT, country TEXT, race TEXT, style TEXT, manner TEXT,
    talk REAL, panic REAL, tilt REAL, gg TEXT, skill REAL, mmr REAL, peak REAL DEFAULT 0, season_peak REAL DEFAULT 0,
    wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, s_wins INTEGER DEFAULT 0, s_losses INTEGER DEFAULT 0,
    streak INTEGER DEFAULT 0, activity REAL, tz INTEGER, night REAL, trend REAL, form REAL DEFAULT 0,
    off_t REAL, off_z REAL, off_p REAL, fav_map TEXT, bad_map TEXT, last_played REAL DEFAULT 0, joined TEXT DEFAULT '',
    state INTEGER DEFAULT 0, bg TEXT, pot REAL, learn REAL, perf REAL DEFAULT 0, last_opp INTEGER DEFAULT 0,
    arc TEXT DEFAULT '', rec TEXT DEFAULT '{}')`,
  `CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, token TEXT, name TEXT, name_l TEXT UNIQUE, race TEXT,
    country TEXT DEFAULT '', mmr REAL, peak REAL DEFAULT 0, season_peak REAL DEFAULT 0, wins INTEGER DEFAULT 0,
    losses INTEGER DEFAULT 0, s_wins INTEGER DEFAULT 0, s_losses INTEGER DEFAULT 0, streak INTEGER DEFAULT 0,
    best_streak INTEGER DEFAULT 0, placements_left INTEGER DEFAULT 5, ranked INTEGER DEFAULT 0, created REAL,
    last_seen REAL DEFAULT 0, status TEXT DEFAULT '{}', last_opps TEXT DEFAULT '[]', rec TEXT DEFAULT '{}',
    banned INTEGER DEFAULT 0, region TEXT DEFAULT 'NA', webhook TEXT DEFAULT '', avatar INTEGER DEFAULT 0)`,
  // a player's profile picture: whatever they uploaded, kept as it was sent (base64). players.avatar is its version, 0 = none
  "CREATE TABLE IF NOT EXISTS avatars (player_id INTEGER PRIMARY KEY, mime TEXT, data TEXT, updated REAL)",
  // a / b: bot id, or minus the player id for a human
  `CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, a INTEGER, b INTEGER, winner INTEGER, map TEXT, dur INTEGER,
    a_mmr REAL, b_mmr REAL, delta REAL, note TEXT, a_race TEXT, b_race TEXT, a_after REAL, b_after REAL,
    a_name TEXT, b_name TEXT, stats TEXT)`,
  "CREATE INDEX IF NOT EXISTS games_a ON games(a, ts)",
  "CREATE INDEX IF NOT EXISTS games_b ON games(b, ts)",
  // a bot that a human is playing right now (kept out of the simulated queue)
  "CREATE TABLE IF NOT EXISTS holds (bot_id INTEGER PRIMARY KEY, player_id INTEGER UNIQUE, created REAL, until REAL, info TEXT)",
  "CREATE TABLE IF NOT EXISTS friends (player_id INTEGER, friend_id INTEGER, added REAL, PRIMARY KEY (player_id, friend_id))",
  // a game between two friends, reported by both of their apps from the replay each one has
  "CREATE TABLE IF NOT EXISTS friend_games (key TEXT PRIMARY KEY, p1 INTEGER, o1 TEXT, info TEXT, created REAL, done INTEGER DEFAULT 0, p2 INTEGER)",
  "CREATE TABLE IF NOT EXISTS pro_events (id INTEGER PRIMARY KEY AUTOINCREMENT, season TEXT, week TEXT UNIQUE, name TEXT, ts REAL, state TEXT)",
  "CREATE TABLE IF NOT EXISTS pro_points (player_id INTEGER, season TEXT, points INTEGER DEFAULT 0, events INTEGER DEFAULT 0, titles INTEGER DEFAULT 0, PRIMARY KEY (player_id, season))",
  // one rating per race a player has played: Terran, Zerg, Protoss and Random each have their own MMR,
  // placements and record. The rating columns on players mirror the best of them (see syncMirror).
  `CREATE TABLE IF NOT EXISTS player_races (
    player_id INTEGER, race TEXT, mmr REAL, peak REAL DEFAULT 0, season_peak REAL DEFAULT 0, wins INTEGER DEFAULT 0,
    losses INTEGER DEFAULT 0, s_wins INTEGER DEFAULT 0, s_losses INTEGER DEFAULT 0, streak INTEGER DEFAULT 0,
    best_streak INTEGER DEFAULT 0, placements_left INTEGER DEFAULT 5, ranked INTEGER DEFAULT 0, last_played REAL DEFAULT 0,
    PRIMARY KEY (player_id, race))`,
];
const SCHEMA_VERSION = 10;
const SEED3_FIRST = JSON.parse(SEED3.chunks[0])[0][0];      // the first id of the December 12 batch

async function init(env, now) {
  const cols = SEED.cols;
  const pick = cols.map((_, i) => `json_extract(value,'$[${i}]')`).join(",");
  const stmts = SCHEMA.map((s) => env.DB.prepare(s));
  for (const chunk of SEED.chunks) {
    stmts.push(run(env, `INSERT OR IGNORE INTO bots (${cols.join(",")}) SELECT ${pick} FROM json_each(?1)`, chunk));
  }
  const t = Math.floor(now / STEP) * STEP;
  const kv = { sim_time: t, state: "{}", season_key: seasonKey(now), season_no: 0, created: t, season_start: t, version: VERSION, schema: 2 };
  for (const [k, v] of Object.entries(kv)) {
    stmts.push(run(env, "INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", k, String(v)));
  }
  stmts.push(run(env, "UPDATE bots SET joined=?1 WHERE state=0 AND joined=''", seasonKey(now)));
  await batch(env, stmts);
}

// How much somebody plays, in games a day. Pro hopefuls sit for six hours and more, serious players
// get a good session in most days, regulars play a few, casuals show up now and then. Stronger
// players are more often the serious kind. Decided once per bot (it is a fixed function of the id),
// after which it is theirs to change: see newDay.
function habits(id, pot, bg) {
  const roll = (id * 7919 + 104729) % 1000, h = ((id * 31337 + 17) % 1000) / 1000;
  const cut = pot >= 4400 ? [400, 850, 970] : pot >= 3300 ? [180, 560, 880] : pot >= 2300 ? [70, 370, 800] : [30, 230, 680];
  let tier = roll < cut[0] ? 3 : roll < cut[1] ? 2 : roll < cut[2] ? 1 : 0;
  if (bg === "casual" || bg === "theory" || bg === "campaign") tier = 0;
  if (bg === "grinder" || bg === "smurf") tier = Math.max(tier, 2);
  const activity = tier === 3 ? 25 + 15 * h : tier === 2 ? 8 + 7 * h : tier === 1 ? 4 + 4 * h : 0.3 + 2.7 * h;
  // most of this ladder lives in the Americas, so it has a real evening rush and real dead hours
  const z = (id * 2713 + 59) % 100;
  const tz = z < 18 ? -8 : z < 26 ? -7 : z < 42 ? -6 : z < 72 ? -5 : z < 80 ? -3 : z < 84 ? 0 : z < 89 ? 1 : z < 92 ? 2 : z < 95 ? 8 : z < 98 ? 9 : 10;
  return [id, Math.round(activity * 100) / 100, tz];
}

// Bring a database made by an older version of this service up to date. Safe to run twice.
// Everybody back to the start line: records wiped, placements again, every bot on the same MMR (the
// average of how they actually play) to earn its rank from there. How good each bot is does not change.
function fullReset(env, t) {
  return [
    run(env, "INSERT INTO meta (key, value) SELECT 'start_mmr', round(avg(skill)) FROM bots WHERE state=0 ON CONFLICT(key) DO UPDATE SET value=excluded.value"),
    run(env, `UPDATE players SET mmr=(SELECT CAST(value AS REAL) FROM meta WHERE key='start_mmr'), peak=0, season_peak=0, wins=0, losses=0, s_wins=0, s_losses=0, streak=0,
        best_streak=0, placements_left=${PLACEMENTS}, ranked=0, last_opps='[]', rec='{}', status='{}'`),
    run(env, `UPDATE bots SET mmr=(SELECT CAST(value AS REAL) FROM meta WHERE key='start_mmr'), peak=0, season_peak=0, wins=0, losses=0,
        s_wins=0, s_losses=0, streak=0, perf=0, last_played=0, last_opp=0, rec='{}'`),
    run(env, "DELETE FROM games"),
    run(env, "DELETE FROM player_races"),
    run(env, "DELETE FROM holds"),
    run(env, "DELETE FROM pro_events"),
    run(env, "DELETE FROM pro_points"),
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster','world') OR key LIKE 'season_2%'"),
    setMeta(env, "state", "{}"),
    setMeta(env, "sim_time", t),
    setMeta(env, "season_no", 0),
    setMeta(env, "season_key", seasonKey(t)),
    setMeta(env, "season_start", t),
    setMeta(env, "created", t),
    setMeta(env, "reset_at", t),
  ];
}

// One-off (11 Dec 2026): game 2062, KuRo's placement loss to Niostax, is called off. The app fought
// another window for focus for the first 26 seconds of it. Each line only acts while the game is
// still marked as counted, so running it twice changes nothing.
const VOID_2062 = "EXISTS (SELECT 1 FROM games WHERE id=2062 AND a=-1 AND b=1725 AND note='')";
function voidGame2062(env) {
  return [
    run(env, `UPDATE players SET mmr=mmr+402.2, losses=losses-1, s_losses=s_losses-1,
        streak=CASE WHEN streak=-1 THEN 2 ELSE streak END,
        rec=json_remove(json_set(rec, '$.vs.Z[1]', json_extract(rec, '$.vs.Z[1]') - 1), '$.maps.ThunderbirdAIE')
        WHERE id=1 AND losses>0 AND ${VOID_2062}`),
    run(env, `UPDATE players SET placements_left=max(0, ${PLACEMENTS}-(s_wins+s_losses)), ranked=(s_wins+s_losses>=${PLACEMENTS}),
        peak=max(peak, mmr), season_peak=max(season_peak, mmr) WHERE id=1 AND ${VOID_2062}`),
    run(env, `UPDATE bots SET mmr=mmr-179, wins=max(0, wins-1), s_wins=max(0, s_wins-1) WHERE id=1725 AND ${VOID_2062}`),
    run(env, "UPDATE games SET note='called off', delta=0, winner=0, a_after=a_mmr, b_after=b_mmr WHERE id=2062 AND a=-1 AND b=1725 AND note=''"),
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"),
  ];
}

// One-off (11 Dec 2026): game 6253, KuRo's fifth placement game (a loss to HungryLynx), is called off
// at his request, and his placements end there: his Terran rating goes back to what it was after four
// games and counts as placed. The game started minimized and stayed off screen for the first eight
// seconds (fixed in app 1.8.1). It only acts while the game is still marked as counted, so running it
// twice changes nothing.
async function voidGame6253(env) {
  const g = await first(env, "SELECT * FROM games WHERE id=6253 AND a=-1 AND note='' AND winner=b");
  if (!g) return;
  const p = await first(env, "SELECT * FROM players WHERE id=1");
  const race = g.a_race || "terran";
  const e = p && await first(env, "SELECT * FROM player_races WHERE player_id=1 AND race=?", race);
  if (!p || !e || e.losses < 1) return;
  // the exact rating before the game: it was the peak if nothing has beaten it since, else undo the rounded change
  const before = Math.abs(e.peak - g.a_mmr) < 0.06 ? e.peak : e.mmr - g.delta;
  Object.assign(e, { mmr: before, losses: e.losses - 1, s_losses: Math.max(0, e.s_losses - 1), streak: e.streak === -1 ? 2 : e.streak,
    placements_left: 0, ranked: 1, peak: Math.max(e.peak, before), season_peak: before });
  const rec = (p.rec = safeParse(p.rec));
  const drop = (o, k) => { if (o && o[k]) { o[k][1] = Math.max(0, o[k][1] - 1); if (!o[k][0] && !o[k][1]) delete o[k]; } };
  drop(rec.vs, String(g.b_race || "z")[0].toUpperCase());
  drop(rec.maps, g.map);
  // what the game earned goes too (100 for playing, 4 a minute, 40 for a placement game); he is placed, in his real league
  const pr = progOf(p);
  const xp = 100 + Math.min(60, Math.floor(Math.max(0, g.dur || 0) / 60) * 4) + 40;
  pr.xp = Math.max(0, pr.xp - xp); pr.rx[race] = Math.max(0, (pr.rx[race] || 0) - xp); pr.g = Math.max(0, pr.g - 1);
  const league = leagueKey(before), at = LEAGUE_KEYS.indexOf(league), t = Math.floor(g.ts);
  pr.ach.placed ||= t;
  for (let i = 2; i <= at; i++) pr.ach["league_" + LEAGUE_KEYS[i]] ||= t;
  const key = ((await first(env, "SELECT value FROM meta WHERE key='season_key'")) || {}).value;
  if (key && pr.acts[key]) Object.assign(pr.acts[key], { league, tier: tierOf(before, league), mmr: Math.round(before), race });
  p.races = { [race]: e };
  for (const r of await all(env, "SELECT * FROM player_races WHERE player_id=1 AND race<>?", race)) p.races[r.race] = r;
  syncMirror(p);
  await batch(env, [
    saveEntry(env, 1, e),
    run(env, `UPDATE players SET mmr=?, peak=?, season_peak=?, wins=?, losses=?, s_wins=?, s_losses=?, streak=?, best_streak=?,
        placements_left=?, ranked=?, rec=? WHERE id=1`,
      p.mmr, p.peak, p.season_peak, p.wins, p.losses, p.s_wins, p.s_losses, p.streak, p.best_streak, p.placements_left, p.ranked, JSON.stringify(rec)),
    run(env, "UPDATE bots SET mmr=mmr-?1, wins=max(0, wins-1), s_wins=max(0, s_wins-1) WHERE id=?2", g.b_after - g.b_mmr, g.b),
    run(env, "UPDATE games SET note='called off', delta=0, winner=0, a_after=a_mmr, b_after=b_mmr WHERE id=6253 AND note=''"),
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"),
  ]);
}

async function upgrade(env, from, now) {
  const stmts = SCHEMA.map((x) => env.DB.prepare(x));
  if (from >= 1 && from < 4) {
    const cols = await all(env, "SELECT name FROM pragma_table_info('players')");
    if (!cols.some((c) => c.name === "region")) stmts.push(run(env, "ALTER TABLE players ADD COLUMN region TEXT DEFAULT 'NA'"));
    stmts.push(run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"));
  }
  if (from < 3) {
    // 500 more players (1500 in all) and a bigger bench of newcomers
    const cols = SEED2.cols;
    const pick = cols.map((_, i) => `json_extract(value,'$[${i}]')`).join(",");
    for (const chunk of SEED2.chunks) {
      stmts.push(run(env, `INSERT OR IGNORE INTO bots (${cols.join(",")}) SELECT ${pick} FROM json_each(?1)`, chunk));
    }
    stmts.push(run(env, "UPDATE bots SET joined=(SELECT value FROM meta WHERE key='season_key') WHERE state=0 AND joined=''"));
  }
  if (from >= 1 && from < 5) {
    const cols = await all(env, "SELECT name FROM pragma_table_info('players')");
    if (!cols.some((c) => c.name === "webhook")) stmts.push(run(env, "ALTER TABLE players ADD COLUMN webhook TEXT DEFAULT ''"));
  }
  if (from >= 1 && from < 7) {
    const cols = await all(env, "SELECT name FROM pragma_table_info('players')");
    if (!cols.some((c) => c.name === "avatar")) stmts.push(run(env, "ALTER TABLE players ADD COLUMN avatar INTEGER DEFAULT 0"));
  }
  if (from < 10) {
    // 500 more players (2000 in all). They join like any new account: unranked, at the common starting MMR.
    const cols = SEED3.cols;
    const pick = cols.map((_, i) => `json_extract(value,'$[${i}]')`).join(",");
    for (const chunk of SEED3.chunks) {
      stmts.push(run(env, `INSERT OR IGNORE INTO bots (${cols.join(",")}) SELECT ${pick} FROM json_each(?1)`, chunk));
    }
    stmts.push(run(env, `UPDATE bots SET mmr=coalesce((SELECT CAST(value AS REAL) FROM meta WHERE key='start_mmr'), mmr) WHERE id>=?1 AND wins+losses=0`, SEED3_FIRST));
    stmts.push(run(env, "UPDATE bots SET joined=(SELECT value FROM meta WHERE key='season_key') WHERE state=0 AND joined=''"));
    stmts.push(run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"));
  }
  await batch(env, stmts);
  if (from >= 3 && from < 10) {
    // the same playing habits everyone else got in the earlier upgrade (from < 3 below does it for a new database)
    const rows = await all(env, "SELECT id, pot, bg FROM bots WHERE id>=?1", SEED3_FIRST);
    await go(run(env, `UPDATE bots SET activity=json_extract(j.value,'$[1]'), tz=json_extract(j.value,'$[2]')
        FROM json_each(?1) AS j WHERE bots.id=json_extract(j.value,'$[0]')`, JSON.stringify(rows.map((r) => habits(r.id, r.pot, r.bg)))));
  }
  if (from >= 3 && from < 5) await batch(env, fullReset(env, Math.floor(now / STEP) * STEP));
  if (from === 5) await batch(env, voidGame2062(env));
  // per-race ratings (1.7.0): a player's rating so far becomes the rating of the race on their profile
  if (from < 8) await batch(env, [run(env, `INSERT OR IGNORE INTO player_races (player_id, race, mmr, peak, season_peak, wins, losses,
      s_wins, s_losses, streak, best_streak, placements_left, ranked, last_played)
      SELECT id, CASE WHEN race IN ('terran','zerg','protoss','random') THEN race ELSE 'terran' END, mmr, peak, season_peak, wins, losses,
      s_wins, s_losses, streak, best_streak, placements_left, ranked, last_seen FROM players`),
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')")]);
  if (from === 8) await voidGame6253(env);
  if (from < 3) {
    const rows = await all(env, "SELECT id, pot, bg FROM bots");
    // Everyone started at 2600 MMR, but the average player here plays like about 2900, so a bot's
    // MMR read some 300 lower than how it actually plays. Move every bot up by the difference, once,
    // so that "3000 MMR" means "plays like a 3000 player".
    const gap = await first(env, "SELECT avg(skill) - avg(mmr) AS d FROM bots WHERE state=0");
    const d = Math.round(Math.max(0, Math.min(600, Number(gap && gap.d) || 0)));
    await batch(env, [
      run(env, `UPDATE bots SET mmr=mmr+?1, peak=CASE WHEN peak>0 THEN peak+?1 ELSE peak END,
          season_peak=CASE WHEN season_peak>0 THEN season_peak+?1 ELSE season_peak END
          WHERE NOT EXISTS (SELECT 1 FROM meta WHERE key='mmr_shift')`, d),
      run(env, "INSERT OR IGNORE INTO meta (key, value) VALUES ('mmr_shift', ?1)", String(d)),
      run(env, `UPDATE bots SET activity=json_extract(j.value,'$[1]'), tz=json_extract(j.value,'$[2]')
          FROM json_each(?1) AS j WHERE bots.id=json_extract(j.value,'$[0]')`, JSON.stringify(rows.map((r) => habits(r.id, r.pot, r.bg)))),
      run(env, "INSERT OR IGNORE INTO meta (key, value) SELECT 'pot_anchor', avg(pot) FROM bots WHERE state=0"),
      run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"),
      setMeta(env, "schema", SCHEMA_VERSION),
    ]);
  } else {
    await go(setMeta(env, "schema", SCHEMA_VERSION));
  }
}

async function getMeta(env, keys, now) {
  // the league lines and the starting MMR ride along with every read: whoever is about to rate a game needs them
  const want = [...new Set([...keys, ...(keys.includes("sim_time") && !keys.includes("schema") ? ["schema"] : []), "start_mmr", "lines"])];
  const sql = `SELECT key, value FROM meta WHERE key IN (${want.map(() => "?").join(",")})`;
  let rows;
  try {
    rows = await all(env, sql, ...want);
    if (!rows.length && keys.includes("sim_time")) throw new Error("no such table: empty");
  } catch (e) {
    if (!String(e && e.message).includes("no such table")) throw e;
    await init(env, now || Date.now() / 1000);
    rows = await all(env, sql, ...want);
  }
  // only a read that asked for the schema version can tell whether the database needs upgrading (before
  // 1.7.0 every other read took the missing value for "version 1" and ran the whole upgrade again)
  if (want.includes("schema")) {
    const have = Number((rows.find((r) => r.key === "schema") || {}).value) || 1;
    if (have < SCHEMA_VERSION) {
      await upgrade(env, have, now || Date.now() / 1000);
      rows = await all(env, sql, ...want);        // an upgrade can change what was just read (a reset does)
    }
  }
  const out = {};
  for (const r of rows) out[r.key] = r.value;
  if (Number(out.start_mmr) > 0) UNLOCK_BASE = ENTRY_START = Number(out.start_mmr);
  if (now) CLOCK = now;
  if (out.lines) useLines(out.lines);
  return out;
}
const setMeta = (env, k, v) => run(env, "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=?2", k, String(v));

// ------------------------------------------------------------------ the simulation
function hourWeight(tz, night, ts) {
  const d = new Date(ts * 1000);
  const h = (((d.getUTCHours() + tz + Math.floor(night * 4) - 1) % 24) + 24) % 24;
  const wd = new Date((ts + tz * 3600) * 1000).getUTCDay();
  return HOUR_CURVE[h] * (wd === 0 || wd === 6 ? 1.25 : 0.93);
}
function effective(a, b, bRace, map) {
  let s = strength(a) + a.form + ({ terran: a.off_t, zerg: a.off_z, protoss: a.off_p }[bRace] || 0);
  if (map === a.fav_map) s += 25; else if (map === a.bad_map) s -= 25;
  s += styleEdge(a.style, b.style, strength(a));
  if (a.streak < 0) s -= Math.min(-a.streak, 5) * 14 * a.tilt; else if (a.streak > 0) s += Math.min(a.streak, 5) * 4;
  return s;
}
const winProb = (a, b, ra, rb, map) => 1 / (1 + Math.pow(10, -(effective(a, b, rb, map) - effective(b, a, ra, map)) / SCALE));
const raceFor = (b) => (b.race !== "random" ? b.race : choice(RACES));
function duration(a, b) {
  const styles = new Set([a.style, b.style]);
  if ((a.gg === "ragequit" || b.gg === "ragequit") && Math.random() < 0.07) return [Math.floor(uniform(70, 235)), "rage quit"];
  if (styles.has("cheese") && Math.random() < 0.6) return [Math.floor(uniform(190, 430)), "cheese"];
  if (styles.has("allin") && Math.random() < 0.5) return [Math.floor(uniform(330, 620)), "all-in"];
  let base = Math.exp(gauss(Math.log(720), 0.38));
  if (styles.has("turtle") || (styles.size === 1 && styles.has("macro"))) base *= 1.35;
  return [Math.floor(clamp(base, 240, 3000)), ""];
}
// Every game closes some of the gap to a player's ceiling, and nudges the ceiling itself up: whoever
// puts the hours in keeps improving. It gets slower the better they already are, and stops at the
// best a person can be. (Each night the whole ladder is re-centred, so it is playing more than the
// others that moves you up, and playing less that lets you slip.)
function practice(b, won) {
  if (b.pot == null) b.pot = b.skill;
  b.pot = Math.min(HUMAN_MAX, b.pot + 0.6 * Math.max(0, 1 - b.pot / HUMAN_MAX) * (won ? 0.9 : 1.1));
  const gap = b.pot - b.skill;
  if (gap > 0) b.skill += gap * (b.learn || 0.004) * (won ? 0.9 : 1.15);
  // tilt: from the fourth loss in a row, each further loss costs real skill, more for those who tilt
  // easily. It comes back through playing, like everything else.
  if (!won && b.streak <= -SLUMP_FROM) b.skill = Math.max(900, b.skill - SLUMP_LOSS * (b.tilt || 0));
}
const SLUMP_FROM = 4, SLUMP_LOSS = 10;
// Bots take bigger steps than the base: about 50 for an even game, the same as your minimum. With the
// base step, neighbour-only games took months to spread the ladder out (MMR gaps were half the real
// gaps after five weeks); with this one they match within a week or two. Tested with and without
// occasional wide searches: the wide games made no difference, so bots are matched with neighbours only.
const BOT_K = 2.3;
// rust: after three days without a game a bot loses 0.4% of its skill a night, down to 15% off its ceiling
const RUST_AFTER_DAYS = 3, RUST_PER_NIGHT = 0.004, RUST_FLOOR = 0.85;
// A bot's MMR change: results only. The plain step, the same size as yours, with no placements,
// minimums or streak bonus, and no reference at all to how well the bot plays. MMR is a rank among
// whoever is on the ladder right now, not a measure of skill: the best of a weak ladder are still at
// the top of it, and the same MMR takes more skill a few acts later.
function botDelta(b, oppMmr, won, seasonNo) {
  return BOT_K * provisionalK(b.s_wins + b.s_losses, seasonNo) * ((won ? 1 : 0) - expected(b.mmr, oppMmr));
}
function addRecord(x, won, oppRace, map) {
  const rec = typeof x.rec === "string" ? (x.rec = JSON.parse(x.rec || "{}")) : (x.rec ||= {});
  const vs = ((rec.vs ||= {})[String(oppRace)[0].toUpperCase()] ||= [0, 0]);
  vs[won ? 0 : 1] += 1;
  const mp = ((rec.maps ||= {})[map] ||= [0, 0]);
  mp[won ? 0 : 1] += 1;
}
function bump(x, won, ts) {
  x[won ? "wins" : "losses"] += 1;
  x[won ? "s_wins" : "s_losses"] += 1;
  x.streak = won ? (x.streak > 0 ? x.streak + 1 : 1) : (x.streak < 0 ? x.streak - 1 : -1);
  x.last_played = ts;
}

const DIRTY_COLS = ["skill", "mmr", "peak", "season_peak", "wins", "losses", "s_wins", "s_losses", "streak", "last_played",
  "perf", "last_opp", "rec", "pot"];
const GAME_COLS = ["ts", "a", "b", "winner", "map", "dur", "a_mmr", "b_mmr", "delta", "note", "a_race", "b_race",
  "a_after", "b_after", "a_name", "b_name", "stats"];
const gameInsert = (env, rows) => run(env,
  `INSERT INTO games (${GAME_COLS.join(",")}) SELECT ${GAME_COLS.map((_, i) => `json_extract(value,'$[${i}]')`).join(",")} FROM json_each(?1)`,
  JSON.stringify(rows));

async function tick(env, now, maxSteps = 10) {
  const m = await getMeta(env, ["sim_time", "state", "season_key", "season_no", "usage", "season_start"], now);
  let t = Number(m.sim_time);
  let seasonStart = Number(m.season_start) || 0;
  let key = m.season_key;
  let seasonNo = Number(m.season_no) || 0;
  const st = JSON.parse(m.state || "{}");
  let sessions = st.sessions || {}, ready = st.ready || {}, live = st.live || [];
  const hist = st.hist || [];
  if (now - t > MAX_CATCHUP) { t = now - MAX_CATCHUP; sessions = {}; ready = {}; live = []; }
  if (now - t < STEP) return { steps: 0, t };

  const holds = new Set((await all(env, "SELECT bot_id FROM holds WHERE until > ?", now)).map((r) => r.bot_id));
  const cache = new Map(), dirty = new Set();
  let games = [], finished = 0, started = 0, steps = 0;
  const busy = new Set();
  for (const g of live) { busy.add(g.a); busy.add(g.b); }

  const need = async (ids) => {
    const miss = [...new Set(ids)].filter((i) => !cache.has(i));
    if (!miss.length) return;
    const rows = await all(env, `SELECT ${SIM_FIELDS} FROM bots WHERE state=0 AND id IN (SELECT value FROM json_each(?1))`, JSON.stringify(miss));
    for (const r of rows) cache.set(r.id, r);
    for (const i of miss) if (!cache.has(i)) cache.set(i, null);       // retired or unknown
  };
  const flush = async (extra = []) => {
    const stmts = [];
    if (dirty.size) {
      const rows = [...dirty].map((id) => cache.get(id)).filter(Boolean).map((b) =>
        [b.id, ...DIRTY_COLS.map((c) => (c === "rec" ? (typeof b.rec === "string" ? b.rec : JSON.stringify(b.rec)) : b[c]))]);
      stmts.push(run(env, `UPDATE bots SET ${DIRTY_COLS.map((c, i) => `${c}=json_extract(j.value,'$[${i + 1}]')`).join(",")} ` +
        "FROM json_each(?1) AS j WHERE bots.id=json_extract(j.value,'$[0]')", JSON.stringify(rows)));
      dirty.clear();
    }
    if (games.length) { stmts.push(gameInsert(env, games)); games = []; }
    stmts.push(setMeta(env, "sim_time", t));
    stmts.push(setMeta(env, "state", JSON.stringify({ sessions, ready, live, hist, pro_week: st.pro_week || null, lines_at: st.lines_at || 0 })));
    stmts.push(...extra);
    await batch(env, stmts);
  };
  const apply = (w, l, wRace, lRace, ts, map, dur, note) => {
    const wBefore = w.mmr, lBefore = l.mmr;
    const dw = botDelta(w, lBefore, true, seasonNo), dl = botDelta(l, wBefore, false, seasonNo);
    w.mmr = Math.min(BOT_MMR_MAX, w.mmr + dw);
    l.mmr = Math.max(600, l.mmr + dl);
    for (const [x, won, oppRace] of [[w, true, lRace], [l, false, wRace]]) {
      bump(x, won, ts);
      if (isRanked(x)) { x.peak = Math.max(x.peak, x.mmr); x.season_peak = Math.max(x.season_peak, x.mmr); }
      addRecord(x, won, oppRace, map);
      practice(x, won);
      dirty.add(x.id);
    }
    games.push([ts, w.id, l.id, w.id, map, dur, r1(wBefore), r1(lBefore), r1(w.mmr - wBefore), note, wRace, lRace,
      r1(w.mmr), r1(l.mmr), w.name, l.name, null]);
  };

  let day = Math.floor((t + 4 * 3600) / 86400), slot = Math.floor(t / SLOT);
  while (t + STEP <= now && steps < maxSteps) {
    t += STEP; steps += 1; CLOCK = t;
    // 1. games that have ended
    const done = live.filter((g) => g.end <= t).sort((x, y) => x.end - y.end);
    if (done.length) {
      live = live.filter((g) => g.end > t);
      await need(done.flatMap((g) => [g.a, g.b]));
      for (const g of done) {
        busy.delete(g.a); busy.delete(g.b);
        const a = cache.get(g.a), b = cache.get(g.b);
        if (!a || !b) continue;
        const aWon = Math.random() < winProb(a, b, g.ra, g.rb, g.map);
        const [w, l] = aWon ? [a, b] : [b, a];
        apply(w, l, aWon ? g.ra : g.rb, aWon ? g.rb : g.ra, g.end, g.map, g.dur, g.note);
        a.last_opp = b.id; b.last_opp = a.id;
        for (const x of [a, b]) {
          // score screen and back into the queue. On a losing streak some people walk away for a
          // few minutes; the ones who tilt hit the button again straight away (and play worse).
          let wait = uniform(20, 60);
          if (x.streak <= -3) wait = x.tilt > 0.5 ? uniform(5, 20) : uniform(120, 600);
          ready[x.id] = g.end + wait;
        }
        finished += 1;
      }
    }
    // 2. a new 15-minute block: season / day changes, and people sitting down to play
    const s2 = Math.floor(t / SLOT);
    if (s2 !== slot) {
      slot = s2;
      const k2 = seasonKey(t);
      if (k2 !== key) {
        await flush(newSeason(env, k2, seasonNo + 1, [...busy, ...holds], t));
        key = k2; seasonNo += 1; seasonStart = t; cache.clear();
        st.lines_at = 0;
      }
      const d2 = Math.floor((t + 4 * 3600) / 86400);
      if (d2 !== day) {
        day = d2;
        await flush(newDay(env, t));
        cache.clear();
      }
      if (!st.lines_at || t - st.lines_at >= (t - seasonStart < 86400 ? SLOT : 3600) - 1) {
        st.lines_at = t;
        await flush();
        await refreshLines(env, t);
      }
      const wk = proWeek(t);
      if (wk && st.pro_week !== wk) {
        st.pro_week = wk;
        await flush();
        await runProCup(env, t, key, wk);
      }
      const slim = JSON.parse((await first(env, "SELECT json_group_array(json_array(id,activity,tz,night,s_wins+s_losses)) AS j FROM bots WHERE state=0")).j);
      const alive = new Set();
      const rush = t - seasonStart < OPENING_HOURS * 3600 ? OPENING_BOOST : t - seasonStart < 86400 ? DAY_ONE_BOOST : 1;
      for (const [id, activity, tz, night, played] of slim) {
        alive.add(id);
        if (sessions[id] !== undefined) continue;
        const mean = 2.0 + activity * 0.6;
        // someone still in placements wants their league: they play far more until they have it
        if (Math.random() < (BUSY * Math.max(rush, played < PLACEMENTS ? PLACEMENT_RUSH : 1) * activity * hourWeight(tz, night, t)) / SLOTS_PER_DAY / mean) {
          const n = 1 + Math.floor(-Math.log(1 - Math.random()) * mean);
          const start = t + uniform(0, SLOT);
          sessions[id] = start + n * uniform(780, 1080);
          ready[id] = start;
        }
      }
      for (const id of Object.keys(sessions)) if (!alive.has(Number(id))) { delete sessions[id]; delete ready[id]; }
    }
    // 3. matchmaking
    for (const id of Object.keys(sessions)) {
      if (sessions[id] <= t && !busy.has(Number(id))) { delete sessions[id]; delete ready[id]; }
    }
    const ids = Object.keys(ready).map(Number).filter((i) => ready[i] <= t && sessions[i] !== undefined && !busy.has(i) && !holds.has(i));
    if (ids.length >= 2) {
      await need(ids);
      const queue = ids.map((i) => cache.get(i)).filter(Boolean).map((b) => [b.mmr + gauss(0, 40), b]).sort((x, y) => x[0] - y[0]).map((x) => x[1]);
      let i = 0;
      while (i < queue.length - 1) {
        const a = queue[i], b = queue[i + 1];
        const waited = t - Math.min(ready[a.id], ready[b.id]);
        const rematch = a.last_opp === b.id || b.last_opp === a.id;
        if (Math.abs(a.mmr - b.mmr) <= 150 + waited * 1.5 && !(rematch && waited < 600)) {
          const [dur, note] = duration(a, b);
          live.push({ a: a.id, b: b.id, ra: raceFor(a), rb: raceFor(b), map: choice(MAPS), start: t, end: t + 20 + dur, dur, note,
            an: a.name, bn: b.name, am: isRanked(a) ? Math.round(a.mmr) : null, bm: isRanked(b) ? Math.round(b.mmr) : null });
          busy.add(a.id); busy.add(b.id); delete ready[a.id]; delete ready[b.id];
          started += 1; i += 2;
        } else i += 1;
      }
    }
  }
  // games-per-hour history for the "last day" counter
  const hour = Math.floor(t / 3600);
  if (finished) {
    const last = hist[hist.length - 1];
    if (last && last[0] === hour) last[1] += finished; else hist.push([hour, finished]);
  }
  while (hist.length && hist[0][0] <= hour - 24) hist.shift();
  await flush();
  await buildWorld(env, t, key, seasonNo, { sessions, live, hist }, holds);
  // Database rows used today and yesterday (UTC days, as Cloudflare counts them). One small extra
  // write a minute, so the real numbers can be read from /health instead of guessed.
  const today = new Date(now * 1000).toISOString().slice(0, 10);
  const was = safeParse(m.usage);
  const u = was.day === today ? was : { day: today, r: 0, w: 0, games: 0, prev: was.day ? { day: was.day, r: was.r, w: was.w, games: was.games } : null };
  u.r += USAGE.r; u.w += USAGE.w + 1; u.games += finished; USAGE.r = 0; USAGE.w = 0;
  await setMeta(env, "usage", JSON.stringify(u)).run();
  return { steps, t, finished, started, live: live.length, online: Object.keys(sessions).length, behind: Math.max(0, Math.floor((now - t) / STEP)) };
}

// A new day, done entirely inside the database: form swings, ceilings creep, and now and then
// something clicks for someone (or they burn out). u() is a rough bell curve with spread 1.
const U = "((random()/9223372036854775807.0)+(random()/9223372036854775807.0)+(random()/9223372036854775807.0))";
const PCT = "(abs(random()) % 100000)";
function newDay(env, t) {
  return [
    // how far the average ceiling has drifted from where the ladder started (kept within 15 a night)
    run(env, `INSERT INTO meta (key, value) VALUES ('pot_shift', '0') ON CONFLICT(key) DO UPDATE SET value =
        max(-15.0, min(15.0, coalesce((SELECT CAST(value AS REAL) FROM meta WHERE key='pot_anchor'), 0) -
        coalesce((SELECT avg(pot) FROM bots WHERE state=0), 0)))
        WHERE EXISTS (SELECT 1 FROM meta WHERE key='pot_anchor')`),
    run(env, `UPDATE bots SET form=round(0.6*form + 45*${U}, 1),
        skill=CASE WHEN skill > pot THEN skill - (skill - pot)*0.05 ELSE skill END,
        pot=min(${HUMAN_MAX}.0, max(900.0, pot + trend + 1.5*${U} + coalesce((SELECT CAST(value AS REAL) FROM meta WHERE key='pot_shift'), 0)))
        WHERE state=0`),
    run(env, `UPDATE bots SET skill = skill - (skill - 900.0) * ${RUST_PER_NIGHT} WHERE state=0 AND last_played > 0
        AND last_played < ?1 AND skill > 900.0 + ${RUST_FLOOR} * (pot - 900.0)`, t - RUST_AFTER_DAYS * 86400),
    run(env, `UPDATE bots SET trend=CASE abs(random()) % 5 WHEN 3 THEN round(1.0 + (abs(random()) % 4000)/1000.0, 2)
        WHEN 4 THEN round(-4.0 + (abs(random()) % 3000)/1000.0, 2) ELSE 0.0 END WHERE state=0 AND ${PCT} < 1500`),
    // how much people play wanders a little...
    run(env, `UPDATE bots SET activity=round(min(45.0, max(0.2, activity * CASE abs(random()) % 4 WHEN 0 THEN 0.75 WHEN 1 THEN 0.9
        WHEN 2 THEN 1.15 ELSE 1.35 END)), 2) WHERE state=0 AND ${PCT} < 4000`),
    // ...and now and then somebody changes their mind: decides to take it seriously, goes all in, or eases off
    run(env, `UPDATE bots SET activity=round(8.0 + (abs(random()) % 700)/100.0, 2), learn=max(learn, 0.008), arc='rising'
        WHERE state=0 AND activity < 8 AND ${PCT} < 300`),
    run(env, `UPDATE bots SET activity=round(25.0 + (abs(random()) % 1500)/100.0, 2), learn=max(learn, 0.01), arc='rising'
        WHERE state=0 AND activity >= 8 AND activity < 25 AND ${PCT} < 150`),
    run(env, `UPDATE bots SET activity=round(max(0.3, activity*0.35), 2) WHERE state=0 AND activity >= 8 AND ${PCT} < 300`),
    run(env, `UPDATE bots SET pot=min(${HUMAN_MAX}.0, pot + 300 + (abs(random()) % 700)), learn=max(learn, 0.01), arc='rising'
        WHERE state=0 AND ${PCT} < CASE WHEN activity > 6 THEN 375 ELSE 250 END`),
    run(env, `UPDATE bots SET pot=max(900.0, pot - 250 - (abs(random()) % 450)), activity=round(max(0.3, activity*0.6), 2), arc='falling'
        WHERE state=0 AND ${PCT} < 180`),
    run(env, "DELETE FROM games WHERE id < (SELECT MAX(id) FROM games) - ?1", KEEP_GAMES),
    run(env, "DELETE FROM holds WHERE until < ?1", t),
    run(env, "DELETE FROM friend_games WHERE created < ?1", t - 30 * 86400),
  ];
}

// A new month: season records reset, everyone plays placements again (MMR carries over), a few
// people quit and the same number of new accounts appear from the reserve.
function newSeason(env, key, seasonNo, busy, t) {
  const START = "coalesce((SELECT CAST(value AS REAL) FROM meta WHERE key='start_mmr'), " + START_MMR + ")";
  // new episode: everyone back on the starting line; new act: a quarter of the way back
  const pull = hardAct(seasonNo) ? 1 : SOFT_PULL;
  return [
    setMeta(env, "season_start", t),
    run(env, `INSERT INTO meta (key, value) SELECT 'season_' || (SELECT value FROM meta WHERE key='season_key'),
        (SELECT json_group_array(json_array(name, round(mmr), kind)) FROM (
          SELECT name, mmr, 0 AS kind FROM bots WHERE state=0 AND s_wins+s_losses>=${PLACEMENTS}
          UNION ALL SELECT p.name, pr.mmr, 1 FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE pr.ranked=1 AND p.banned=0
          ORDER BY mmr DESC LIMIT 50))
        WHERE true ON CONFLICT(key) DO NOTHING`),
    run(env, `UPDATE bots SET mmr = mmr + (${START} - mmr) * ?1, perf=0`, pull),
    run(env, `UPDATE players SET mmr = mmr + (${START} - mmr) * ?1`, pull),
    run(env, "UPDATE bots SET s_wins=0, s_losses=0, season_peak=mmr, streak=0 WHERE state=0"),
    run(env, "UPDATE players SET s_wins=0, s_losses=0, season_peak=mmr, streak=0, ranked=0, placements_left=?1", PLACEMENTS),
    run(env, `UPDATE player_races SET mmr = mmr + (${START} - mmr) * ?1`, pull),
    run(env, "UPDATE player_races SET s_wins=0, s_losses=0, season_peak=mmr, streak=0, ranked=0, placements_left=?1", PLACEMENTS),
    run(env, `UPDATE bots SET state=1 WHERE state=0 AND mmr < 5000 AND abs(random()) % 100 < 3
        AND id NOT IN (SELECT value FROM json_each(?1))`, JSON.stringify(busy)),
    run(env, `UPDATE bots SET state=0, joined=?1 WHERE id IN (SELECT id FROM bots WHERE state=2 ORDER BY id
        LIMIT max(0, ${TARGET_BOTS} - (SELECT COUNT(*) FROM bots WHERE state=0)))`, key),
    setMeta(env, "season_key", key),
    setMeta(env, "season_no", seasonNo),
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"),
  ];
}

// ------------------------------------------------------------------ the pro circuit
// One Pro Cup is played out between the top 16 Grandmaster bots every Saturday at 20:00 UTC, once
// there are 16 of them. Humans who are Grandmaster enter Pro Cup Opens from their own app and
// report where they finished; both feed the same standings.
const PRO_MIN_LADDER = 300;
const PRO_SEEDS = [0, 15, 7, 8, 3, 12, 4, 11, 1, 14, 6, 9, 2, 13, 5, 10];
const PRO_BO = [3, 3, 3, 5];
const PRO_POINTS = [5, 15, 35, 60, 100];
const PRO_PLACES = { "Top 16": 5, "Top 8": 15, "Top 4": 35, "Runner-up": 60, Champion: 100 };
function proWeek(t) {
  const d = new Date(t * 1000);
  if (d.getUTCDay() !== 6 || d.getUTCHours() < 20) return null;
  return d.toISOString().slice(0, 10);
}
async function runProCup(env, t, key, week) {
  // the 16 best bots, once the ladder has taken shape (300 ranked)
  if (LINES_N < PRO_MIN_LADDER) return false;
  const top = await all(env, `SELECT ${SIM_FIELDS} FROM bots WHERE state=0 AND s_wins+s_losses>=${PLACEMENTS} ORDER BY mmr DESC LIMIT 16`);
  if (top.length < 16) return false;
  const entrants = top.map((b, i) => ({ pid: b.id, name: b.name, race: b.race, mmr: Math.round(b.mmr), seed: i + 1 }));
  const bracket = [[]];
  for (let i = 0; i < 16; i += 2) bracket[0].push({ a: PRO_SEEDS[i], b: PRO_SEEDS[i + 1], wins: [0, 0], winner: null, games: [] });
  for (let n = 4; n >= 1; n = Math.floor(n / 2)) bracket.push(Array.from({ length: n }, () => ({ a: null, b: null, wins: [0, 0], winner: null, games: [] })));
  const out = {};
  let champion = null;
  for (let r = 0; r < bracket.length; r++) {
    const need = Math.floor(PRO_BO[r] / 2) + 1;
    bracket[r].forEach((m, idx) => {
      const A = top[m.a], B = top[m.b];
      while (Math.max(m.wins[0], m.wins[1]) < need) {
        const map = choice(MAPS);
        const aWon = Math.random() < winProb(A, B, raceFor(A), raceFor(B), map);
        m.wins[aWon ? 0 : 1] += 1;
        m.games.push({ map, dur: duration(A, B)[0], w: aWon ? 0 : 1 });
      }
      m.winner = m.wins[0] > m.wins[1] ? m.a : m.b;
      out[String(m.winner === m.a ? m.b : m.a)] = r;
      if (r + 1 < bracket.length) bracket[r + 1][Math.floor(idx / 2)][idx % 2 === 0 ? "a" : "b"] = m.winner;
      else champion = m.winner;
    });
  }
  const n = (await first(env, "SELECT COUNT(*) AS n FROM pro_events WHERE season=?", key)).n + 1;
  const state = { kind: "pro", size: 16, bo: PRO_BO, rounds: ["Round of 16", "Quarterfinals", "Semifinals", "Final"], entrants, bracket, champion, out };
  await run(env, "INSERT OR IGNORE INTO pro_events (season, week, name, ts, state) VALUES (?,?,?,?,?)", key, week, `Pro Cup Week ${n}`, t, JSON.stringify(state)).run();
  return true;
}
async function proView(env, now) {
  const m = await getMeta(env, ["season_key"], now);
  const key = m.season_key;
  const [evs, pts] = await batch(env, [
    run(env, "SELECT id, name, ts, state FROM pro_events WHERE season=? ORDER BY ts DESC LIMIT 8", key),
    run(env, "SELECT pp.player_id, pp.points, pp.events, pp.titles, p.name, p.race, p.mmr FROM pro_points pp JOIN players p ON p.id=pp.player_id WHERE pp.season=? AND p.banned=0", key),
  ]);
  const table = new Map();
  const events = [];
  for (const e of evs.results) {
    const st = JSON.parse(e.state);
    st.entrants.forEach((en, i) => {
      const points = st.champion === i ? PRO_POINTS[4] : PRO_POINTS[Number(st.out[String(i)] || 0)];
      const row = table.get(en.pid) || { pid: en.pid, name: en.name, race: en.race, mmr: en.mmr, points: 0, events: 0, titles: 0 };
      row.points += points; row.events += 1; row.titles += st.champion === i ? 1 : 0;
      table.set(en.pid, row);
    });
    events.push({ id: e.id, name: e.name, ts: e.ts, champion: st.entrants[st.champion].name, champion_pid: st.entrants[st.champion].pid, state: st });
  }
  for (const h of pts.results) table.set(-h.player_id, { pid: -h.player_id, name: h.name, race: h.race, mmr: Math.round(h.mmr), points: h.points, events: h.events, titles: h.titles });
  const standings = [...table.values()].sort((a, b) => b.points - a.points || b.titles - a.titles);
  return json({ season: key, events, standings });
}

// A human finished a tournament in their app: remember the trophy, and pro points for a Pro Cup Open.
async function trophy(env, p, body, now) {
  // cup is the casual Kuro Cup; challengers, pro_league and kwc are the pro circuit (1.8 on); major and pro
  // are the old Kuro Major and Pro Cup, still taken from apps older than 1.8
  const kind = ["cup", "major", "pro", "challengers", "pro_league", "kwc"].includes(body.kind) ? body.kind : null;
  const place = String(body.place || "");
  if (!kind || !(place in PRO_PLACES)) return fail(400, "Unknown tournament result.");
  const rec = safeParse(p.rec);
  if (now - (rec.trophy_at || 0) < 240) return fail(429, "That was too quick after your last tournament.");
  if (kind === "pro") await getMeta(env, ["season_key"], now);
  if (kind === "pro" && !(p.ranked && GM_N > 0 && p.mmr >= GM_CUT)) return fail(403, "Pro Cups are for Grandmasters.");
  const tr = (rec.trophies ||= {});
  tr[`${kind}:${place}`] = (tr[`${kind}:${place}`] || 0) + 1;
  rec.trophy_at = now;
  p.rec = rec;
  const freshAch = [];
  if (place === "Champion") {
    const g = progOf(p);
    grant(g, `${kind}_champ`, now, freshAch);
    const sm = await getMeta(env, ["season_key", "season_no"], now);
    const c = ((g.champ ||= {})[sm.season_key] ||= { no: Number(sm.season_no) || 0, won: {} });
    c.won[kind] = (c.won[kind] || 0) + 1;
  }
  const stmts = [run(env, "UPDATE players SET rec=? WHERE id=?", JSON.stringify(rec), p.id)];
  if (kind === "pro") {
    const m = await getMeta(env, ["season_key"], now);
    stmts.push(run(env, `INSERT INTO pro_points (player_id, season, points, events, titles) VALUES (?1, ?2, ?3, 1, ?4)
        ON CONFLICT(player_id, season) DO UPDATE SET points=points+?3, events=events+1, titles=titles+?4`,
      p.id, m.season_key, PRO_PLACES[place], place === "Champion" ? 1 : 0));
  }
  await batch(env, stmts);
  return json({ ok: true, trophies: tr, achievements: freshAch, me: mine(p) });
}

// ------------------------------------------------------------------ ranked games between friends
// Both players' apps find the same replay in their own StarCraft II folder and report it under the
// same key. Nothing is rated until both have reported and agree on who won, and only friends pair up.
function mineAfter(p, extra) { return { ...extra, me: mine(p) }; }
async function friendGame(env, p, body, now) {
  const key = String(body.key || "").toLowerCase();
  if (!/^[0-9a-f]{16,64}$/.test(key)) return fail(400, "Bad game key.");
  const outcome = body.outcome === "win" ? "win" : body.outcome === "loss" ? "loss" : null;
  if (!outcome) return fail(400, "Bad result.");
  const row = await first(env, "SELECT * FROM friend_games WHERE key=?", key);
  if (!row) {
    const info = { dur: clamp(Math.floor(Number(body.duration) || 0), 0, 4 * 3600), map: String(body.map || "").slice(0, 40),
      race: RACES.includes(body.my_race) ? body.my_race : "", opp_race: RACES.includes(body.opp_race) ? body.opp_race : "",
      opp_name: String(body.opp_name || "").slice(0, 24), as: cleanRace(body.race) || "" };
    await run(env, "INSERT OR IGNORE INTO friend_games (key, p1, o1, info, created) VALUES (?,?,?,?,?)", key, p.id, outcome, JSON.stringify(info), now).run();
    return json({ status: "waiting" });
  }
  const info = safeParse(row.info);
  if (row.done) {
    if (row.done === 1 && (row.p1 === p.id || row.p2 === p.id)) return json(mineAfter(p, { status: "rated", ...(info.result || {})[String(p.id)] }));
    return json({ status: row.done === 2 ? "conflict" : "already" });
  }
  if (row.p1 === p.id) return json({ status: now - row.created > 48 * 3600 ? "expired" : "waiting" });
  if (now - row.created > 48 * 3600) return json({ status: "expired" });
  const fr = await first(env, "SELECT added FROM friends WHERE player_id=? AND friend_id=?", p.id, row.p1);
  if (!fr) return json({ status: "not_friends" });
  if (outcome === row.o1) {
    await run(env, "UPDATE friend_games SET done=2, p2=? WHERE key=? AND done=0", p.id, key).run();
    return json({ status: "conflict" });
  }
  const other = await first(env, "SELECT * FROM players WHERE id=? AND banned=0", row.p1);
  if (!other) return json({ status: "expired" });
  await loadRaces(env, other);
  const claim = await run(env, "UPDATE friend_games SET done=1, p2=? WHERE key=? AND done=0", p.id, key).run();
  if (claim.meta.changes !== 1) return json({ status: "already" });
  const m = await getMeta(env, ["season_no", "season_key", "start_mmr"], now);
  const seasonNo = Number(m.season_no) || 0;
  const [w, l] = outcome === "win" ? [p, other] : [other, p];
  const raceOf = (x) => (x.id === other.id ? info.race : info.opp_race) || x.race;
  // each side's game counts for the race they queued as; apps older than 1.7.0 do not say, so the race they played
  const asOf = (x) => cleanRace(x.id === other.id ? info.as : body.race) || cleanRace(raceOf(x)) || "terran";
  const ew = entryOf(w, asOf(w)), el = entryOf(l, asOf(l));
  const result = {};
  const before = { [w.id]: ew.mmr, [l.id]: el.mmr };
  const dw = humanDelta(ew, el.mmr, true, seasonNo);
  const dl = humanDelta(el, ew.mmr, false, seasonNo);
  for (const [x, e, won, delta, opp] of [[w, ew, true, dw, l], [l, el, false, dl, w]]) {
    const placement = e.placements_left > 0, streakBefore = e.streak;
    e.mmr = Math.max(800, e.mmr + delta);
    bump(e, won, now);
    e.best_streak = Math.max(e.best_streak, e.streak);
    if (placement) { e.placements_left -= 1; if (e.placements_left === 0) { e.ranked = 1; e.season_peak = e.mmr; } }
    if (e.ranked) { e.peak = Math.max(e.peak, e.mmr); e.season_peak = Math.max(e.season_peak, e.mmr); }
    addRecord(x, won, raceOf(opp), info.map);
    const earned = progress(x, { won, race: raceOf(x), dur: info.dur, placement, friend: true, oppAbove: before[opp.id] - before[x.id], streakBefore,
      seasonKey: m.season_key, seasonNo }, now, e);
    syncMirror(x);
    result[String(x.id)] = { race: e.race, before: before[x.id], after: e.mmr, delta: e.mmr - before[x.id], placement, placements_left: e.placements_left,
      ranked: !!e.ranked, won, opp: { id: -opp.id, name: opp.name, before: before[opp.id] }, progress: earned };
  }
  for (const x of [w, l]) result[String(x.id)].opp.after = (x.id === w.id ? el : ew).mmr;
  info.result = result;
  const upd = (x) => run(env, `UPDATE players SET mmr=?, peak=?, season_peak=?, wins=?, losses=?, s_wins=?, s_losses=?, streak=?, best_streak=?,
      placements_left=?, ranked=?, rec=? WHERE id=?`, x.mmr, x.peak, x.season_peak, x.wins, x.losses, x.s_wins, x.s_losses, x.streak,
    x.best_streak, x.placements_left, x.ranked, JSON.stringify(x.rec), x.id);
  await batch(env, [
    saveEntry(env, w.id, ew), saveEntry(env, l.id, el),
    upd(w), upd(l),
    gameInsert(env, [[now, -w.id, -l.id, -w.id, info.map, info.dur, r1(before[w.id]), r1(before[l.id]), r1(dw), "friend game",
      raceOf(w), raceOf(l), r1(ew.mmr), r1(el.mmr), w.name, l.name, null]]),
    run(env, "UPDATE friend_games SET info=? WHERE key=?", JSON.stringify(info), key),
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"),
  ]);
  return json(mineAfter(p, { status: "rated", ...result[String(p.id)] }));
}

// What every app shows on its home page, built once a minute so reading it costs one row.
async function buildWorld(env, t, key, seasonNo, st, holds) {
  const [feed, humans] = await batch(env, [
    run(env, "SELECT ts,a,b,winner,map,dur,delta,note,a_race,b_race,a_after,b_after,a_name,b_name FROM games ORDER BY id DESC LIMIT 14"),
    run(env, "SELECT id,name,race,mmr,ranked,status,last_seen FROM players WHERE last_seen > ?1 AND banned=0 ORDER BY last_seen DESC LIMIT 50", t - 150),
  ]);
  const live = [...st.live].sort((x, y) => (y.am || 0) + (y.bm || 0) - (x.am || 0) - (x.bm || 0)).slice(0, 40)
    .map((g) => ({ a: g.a, b: g.b, an: g.an, bn: g.bn, ra: g.ra, rb: g.rb, am: g.am, bm: g.bm, map: g.map, start: g.start }));
  const world = {
    t, version: VERSION, season: { key, no: seasonNo, ends: seasonEnd(t) },
    lines: { lines: LINES, gm_n: GM_N, gm_cut: GM_CUT, n: LINES_N, offset: SR_OFFSET },
    online: Object.keys(st.sessions).length, in_game: st.live.length * 2 + holds.size,
    games_day: st.hist.reduce((s, h) => s + h[1], 0), live, feed: feed.results,
    humans: humans.results.map((h) => ({ id: h.id, name: h.name, race: h.race, mmr: h.ranked ? Math.round(h.mmr) : null, status: safeParse(h.status) })),
  };
  await go(setMeta(env, "world", JSON.stringify(world)));
}
const safeParse = (s) => { try { return JSON.parse(s || "{}"); } catch { return {}; } };

// ------------------------------------------------------------------ players
async function sha(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
const randomHex = (n) => [...crypto.getRandomValues(new Uint8Array(n))].map((b) => b.toString(16).padStart(2, "0")).join("");
function friendCode() {
  const abc = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
  return [...crypto.getRandomValues(new Uint8Array(6))].map((b) => abc[b % abc.length]).join("");
}
const cleanName = (s) => String(s || "").replace(/[^\w\- ]/g, "").trim().slice(0, 16);

async function auth(env, req) {
  const m = /^Bearer (\d+)\.([0-9a-f]{32,})$/.exec(req.headers.get("authorization") || "");
  if (!m) return null;
  const p = await first(env, "SELECT * FROM players WHERE id=?", Number(m[1]));
  if (!p || p.banned || p.token !== (await sha(m[2]))) return null;
  await loadRaces(env, p);
  return p;
}

// ---- per-race ratings. A player has one rating for each race they queue as (Random is a race of its
// own). Each has its own MMR, placements, streak and record, and its own row on the ladder. Ratings
// start on the ladder's starting MMR with full-size placements the first time they are played.
const RACE_KEYS = ["terran", "zerg", "protoss", "random"];
const cleanRace = (r) => (RACE_KEYS.includes(r) ? r : null);
const ENTRY_COLS = ["mmr", "peak", "season_peak", "wins", "losses", "s_wins", "s_losses", "streak", "best_streak",
  "placements_left", "ranked", "last_played"];
const freshEntry = (race) => ({ race, mmr: ENTRY_START, peak: 0, season_peak: 0, wins: 0, losses: 0, s_wins: 0, s_losses: 0,
  streak: 0, best_streak: 0, placements_left: PLACEMENTS, ranked: 0, last_played: 0 });
async function loadRaces(env, p) {
  p.races = {};
  const q = () => all(env, "SELECT * FROM player_races WHERE player_id=?", p.id);
  let rows;
  try { rows = await q(); } catch (e) {
    // a request that lands between an update going live and the next minute's tick: upgrade first
    if (!String(e && e.message).includes("no such table")) throw e;
    await getMeta(env, ["sim_time"], Date.now() / 1000);
    rows = await q();
  }
  for (const r of rows) p.races[r.race] = r;
  return p.races;
}
function entryOf(p, race) {
  p.races ||= {};
  return (p.races[race] ||= freshEntry(race));
}
// The rating columns on players stand for the player as a whole (friends lists, Pro Cup checks and
// apps older than 1.7.0): the best ranked race, career totals summed over every race.
function syncMirror(p) {
  const es = Object.values(p.races || {}).filter((e) => e.wins + e.losses > 0 || e.ranked);
  if (!es.length) return;
  const ranked = es.filter((e) => e.ranked);
  const best = (ranked.length ? ranked : es).reduce((a, b) => (b.mmr > a.mmr ? b : a));
  const sum = (k) => es.reduce((t, e) => t + (e[k] || 0), 0);
  Object.assign(p, { mmr: best.mmr, peak: Math.max(...es.map((e) => e.peak || 0)), season_peak: best.season_peak, wins: sum("wins"),
    losses: sum("losses"), s_wins: sum("s_wins"), s_losses: sum("s_losses"), streak: best.streak,
    best_streak: Math.max(p.best_streak || 0, ...es.map((e) => e.best_streak || 0)), placements_left: best.placements_left,
    ranked: ranked.length ? 1 : 0 });
}
const saveEntry = (env, pid, e) => run(env, `INSERT INTO player_races (player_id, race, ${ENTRY_COLS.join(",")}) VALUES (?,?,${ENTRY_COLS.map(() => "?").join(",")})
    ON CONFLICT(player_id, race) DO UPDATE SET ${ENTRY_COLS.map((c) => `${c}=excluded.${c}`).join(",")}`,
  pid, e.race, ...ENTRY_COLS.map((c) => (c === "ranked" ? (e.ranked ? 1 : 0) : e[c] ?? 0)));
const entryOut = (e) => ({ race: e.race, mmr: e.mmr, peak: e.peak, season_peak: e.season_peak, wins: e.wins, losses: e.losses,
  s_wins: e.s_wins, s_losses: e.s_losses, streak: e.streak, best_streak: e.best_streak, placements_left: e.placements_left, ranked: !!e.ranked });
const mine = (p) => ({ id: p.id, code: p.code, name: p.name, race: p.race, mmr: p.mmr, peak: p.peak, season_peak: p.season_peak,
  wins: p.wins, losses: p.losses, s_wins: p.s_wins, s_losses: p.s_losses, streak: p.streak, best_streak: p.best_streak,
  placements_left: p.placements_left, ranked: !!p.ranked, created: p.created, region: p.region || "NA", linked: !!p.webhook,
  avatar: p.avatar || 0, rec: typeof p.rec === "string" ? safeParse(p.rec) : (p.rec || {}),
  races: Object.fromEntries(RACE_KEYS.map((r) => [r, entryOut((p.races || {})[r] || freshEntry(r))])) });

// ------------------------------------------------------------------ progress: XP, levels, achievements, titles
// Everything lives in the player's own record (rec.prog), so it costs no extra rows. XP comes from
// rated games only (ladder games and friend games): 100 for playing, 60 for a win, 4 a minute of game
// time up to 60, 40 for a placement game and 100 for the first win of the day (UTC). The account
// level counts all of it; each race has its own level from games played as that race. Level 1 to 2
// takes 400 XP and every level after takes 100 more than the one before.
const LEVEL_MAX = 100;
const levelNeed = (level) => 400 + 100 * (level - 1);
function levelOf(xp) {
  let level = 1, left = Math.max(0, Math.floor(xp || 0));
  while (level < LEVEL_MAX && left >= levelNeed(level)) { left -= levelNeed(level); level += 1; }
  return { level, into: level >= LEVEL_MAX ? 0 : left, need: levelNeed(level) };
}
// An achievement with a title lets you wear that title next to your name.
const ACHIEVEMENTS = [
  { id: "first_win", name: "First blood", desc: "Win a rated game.", title: "Rookie" },
  { id: "placed", name: "On the board", desc: "Finish your placement games." },
  { id: "wins_10", name: "Ten down", desc: "Win 10 rated games." },
  { id: "wins_50", name: "Grinder", desc: "Win 50 rated games.", title: "Grinder" },
  { id: "wins_100", name: "Centurion", desc: "Win 100 rated games.", title: "Centurion" },
  { id: "wins_250", name: "Ladder rat", desc: "Win 250 rated games.", title: "Ladder Rat" },
  { id: "games_100", name: "Regular", desc: "Play 100 rated games." },
  { id: "streak_3", name: "Heating up", desc: "Win 3 in a row." },
  { id: "streak_5", name: "On fire", desc: "Win 5 in a row.", title: "On Fire" },
  { id: "streak_8", name: "Unstoppable", desc: "Win 8 in a row.", title: "Unstoppable" },
  { id: "giant", name: "Giant slayer", desc: "Beat someone rated 300 or more above you.", title: "Giant Slayer" },
  { id: "comeback", name: "Bounce back", desc: "Win straight after three or more losses in a row.", title: "Comeback Kid" },
  { id: "quick", name: "Speedrun", desc: "Win a game in under 5 minutes.", title: "Speedrunner" },
  { id: "marathon", name: "Marathon", desc: "Win a game that lasts 25 minutes or more.", title: "Marathon Runner" },
  { id: "triple", name: "Triple threat", desc: "Win a rated game as Terran, as Zerg and as Protoss.", title: "Triple Threat" },
  { id: "friend_win", name: "Friendly fire", desc: "Win a rated game against a friend.", title: "Friendly Fire" },
  { id: "league_gold", name: "Gold", desc: "Reach Gold." },
  { id: "league_platinum", name: "Platinum", desc: "Reach Platinum." },
  { id: "league_diamond", name: "Diamond", desc: "Reach Diamond.", title: "Diamond" },
  { id: "league_masters", name: "Masters", desc: "Reach Masters.", title: "Master" },
  { id: "league_grandmaster", name: "Grandmaster", desc: "Reach Grandmaster.", title: "Grandmaster" },
  { id: "level_10", name: "Seasoned", desc: "Reach account level 10." },
  { id: "level_25", name: "Veteran", desc: "Reach account level 25.", title: "Veteran" },
  { id: "level_50", name: "Elder", desc: "Reach account level 50.", title: "Elder" },
  { id: "cup_champ", name: "Cup champion", desc: "Win a Kuro Cup.", title: "Cup Champion" },
  { id: "major_champ", name: "Major champion", desc: "Win a Kuro Major.", title: "Major Champion" },
  { id: "pro_champ", name: "Pro champion", desc: "Win a Pro Cup.", title: "Pro Champion" },
  { id: "challengers_champ", name: "Challenger", desc: "Win a Challengers Open.", title: "Challenger" },
  { id: "turn_pro", name: "Turned pro", desc: "Make it into the Pro League.", title: "Pro" },
  { id: "pro_league_champ", name: "Pro League champion", desc: "Win a Pro League week.", title: "Pro League Champion" },
  { id: "kwc_champ", name: "World champion", desc: "Win the Kuro World Cup.", title: "World Champion" },
];
const ACH = Object.fromEntries(ACHIEVEMENTS.map((a) => [a.id, a]));
const LEAGUE_KEYS = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"];
function leagueKey(mmr) {
  if (GM_N > 0 && GM_CUT != null && mmr >= GM_CUT) return "grandmaster";
  for (let i = 0; i < 5; i++) if (mmr < LINES[i + 1]) return LEAGUE_KEYS[i];
  return "masters";
}
function progOf(p) {
  const rec = typeof p.rec === "string" ? (p.rec = safeParse(p.rec)) : (p.rec ||= {});
  const g = (rec.prog ||= {});
  g.xp = g.xp || 0; g.rx ||= {}; g.ach ||= {}; g.g = g.g || 0; g.w = g.w || 0; g.rw ||= {}; g.acts ||= {};
  return g;
}
// tier 3 (low) to 1 (high) inside a league, as the app works it out; 0 for Grandmaster
function tierOf(mmr, league) {
  const i = LEAGUE_KEYS.indexOf(league);
  if (i < 0 || league === "grandmaster") return 0;
  const lo = LINES[i], hi = LINES[i + 1];
  const pos = (mmr - lo) / ((hi - lo) / 3);
  return pos < 1 ? 3 : pos < 2 ? 2 : 1;
}
// Act titles ("E1 A2 Diamond 1") and tournament titles ("E1 A2 Kuro Cup Champion") need the act's number.
// Badges saved before 1.7.1 only have the month, and acts are calendar months in a row, so count back.
function actNo(key, nowKey, nowNo) {
  const [y, m] = String(key).split("-").map(Number), [y2, m2] = String(nowKey).split("-").map(Number);
  const back = (y2 - y) * 12 + (m2 - m);
  return Number.isFinite(back) && back >= 0 && nowNo - back >= 0 ? nowNo - back : null;
}
function fillActNos(g, nowKey, nowNo) {
  for (const [k, v] of Object.entries(g.acts || {})) if (v && v.no == null) { const n = actNo(k, nowKey, nowNo); if (n != null) v.no = n; }
  for (const [k, v] of Object.entries(g.champ || {})) if (v && v.no == null) { const n = actNo(k, nowKey, nowNo); if (n != null) v.no = n; }
  for (const [k, v] of Object.entries(g.pro || {})) if (v && v.no == null) { const n = actNo(k, nowKey, nowNo); if (n != null) v.no = n; }
}
// The titles a player can wear besides achievement titles: "act:<month>", "champ:<month>:<kind>" and
// "pro:<month>" (a pro in the Pro League that act).
function titleOk(g, id) {
  if (ACH[id]) return !!(ACH[id].title && g.ach[id]);
  const [kind, key, ev] = String(id).split(":");
  if (kind === "act") return !!(g.acts && g.acts[key] && g.acts[key].no != null);
  if (kind === "pro") return !!(g.pro && g.pro[key] && g.pro[key].no != null && g.pro[key].tier === "t1");
  if (kind === "champ") return !!(g.champ && g.champ[key] && g.champ[key].no != null && (g.champ[key].won || {})[ev] > 0);
  return false;
}
function grant(g, id, now, fresh) { if (ACH[id] && !g.ach[id]) { g.ach[id] = Math.floor(now); if (fresh) fresh.push(id); } }
// One rated game for one player. ev: { won, race, dur, placement, friend, oppAbove, streakBefore, seasonKey }.
// Call it after the player's MMR, record and streak have been updated. Returns what this game earned.
function progress(p, ev, now, r = p) {
  const g = progOf(p);
  const before = levelOf(g.xp).level, raceBefore = levelOf(g.rx[ev.race] || 0).level;
  const parts = [["Game played", 100]];
  if (ev.won) parts.push(["Win", 60]);
  const mins = Math.min(60, Math.floor(Math.max(0, ev.dur || 0) / 60) * 4);
  if (mins) parts.push(["Time played", mins]);
  if (ev.placement) parts.push(["Placement game", 40]);
  const day = new Date(now * 1000).toISOString().slice(0, 10);
  if (ev.won && g.day !== day) { g.day = day; parts.push(["First win of the day", 100]); }
  const xp = parts.reduce((sum, x) => sum + x[1], 0);
  g.xp += xp; g.g += 1;
  if (RACES.includes(ev.race)) { g.rx[ev.race] = (g.rx[ev.race] || 0) + xp; if (ev.won) g.rw[ev.race] = (g.rw[ev.race] || 0) + 1; }
  if (ev.won) g.w += 1;
  const fresh = [];
  if (g.w >= 1) grant(g, "first_win", now, fresh);
  if (r.ranked) grant(g, "placed", now, fresh);
  for (const n of [10, 50, 100, 250]) if (g.w >= n) grant(g, "wins_" + n, now, fresh);
  if (g.g >= 100) grant(g, "games_100", now, fresh);
  for (const n of [3, 5, 8]) if (r.streak >= n) grant(g, "streak_" + n, now, fresh);
  if (ev.won && ev.oppAbove >= 300) grant(g, "giant", now, fresh);
  if (ev.won && ev.streakBefore <= -3) grant(g, "comeback", now, fresh);
  if (ev.won && ev.dur > 0 && ev.dur < 300) grant(g, "quick", now, fresh);
  if (ev.won && ev.dur >= 1500) grant(g, "marathon", now, fresh);
  if (RACES.every((r) => g.rw[r] > 0)) grant(g, "triple", now, fresh);
  if (ev.won && ev.friend) grant(g, "friend_win", now, fresh);
  let league = null;
  if (r.ranked) {
    league = leagueKey(r.mmr);
    const at = LEAGUE_KEYS.indexOf(league);
    for (let i = 2; i <= at; i++) grant(g, "league_" + LEAGUE_KEYS[i], now, fresh);
    // the best league reached in each act is kept as that act's badge
    const best = g.acts[ev.seasonKey];
    if (ev.seasonKey && (!best || at > LEAGUE_KEYS.indexOf(best.league) || (best.league === league && r.mmr > best.mmr))) {
      g.acts[ev.seasonKey] = { league, tier: tierOf(r.mmr, league), mmr: Math.round(r.mmr), race: r.race || ev.race, no: ev.seasonNo ?? null };
    }
    if (ev.seasonKey && ev.seasonNo != null) fillActNos(g, ev.seasonKey, ev.seasonNo);
  }
  const after = levelOf(g.xp).level;
  for (const n of [10, 25, 50]) if (after >= n) grant(g, "level_" + n, now, fresh);
  return { xp, parts, level_before: before, level: after, race: ev.race, race_level_before: raceBefore,
    race_level: levelOf(g.rx[ev.race] || 0).level, achievements: fresh, league };
}

async function register(env, body, now) {
  const name = cleanName(body.name);
  if (name.length < 2) return fail(400, "Pick a name with at least 2 letters or numbers.");
  const race = ["terran", "zerg", "protoss", "random"].includes(body.race) ? body.race : "terran";
  const taken = await first(env, "SELECT (SELECT COUNT(*) FROM players WHERE name_l=?1) + (SELECT COUNT(*) FROM bots WHERE lower(name)=?1) AS n, " +
    "(SELECT COUNT(*) FROM players) AS total", name.toLowerCase());
  if (taken.n) return fail(409, "That name is taken on the shared ladder. Pick another.");
  if (taken.total >= 2000) return fail(403, "The shared ladder is full.");
  const token = randomHex(24);
  // Everyone starts on the same MMR as the bots did (nobody picks a league); placements do the rest.
  const sm = await first(env, "SELECT value FROM meta WHERE key='start_mmr'");
  const mmr = Number(sm && sm.value) || START_MMR;
  for (let i = 0; i < 4; i++) {
    try {
      const r = await run(env, "INSERT INTO players (code, token, name, name_l, race, mmr, created, last_seen, placements_left, region) VALUES (?,?,?,?,?,?,?,?,?,?)",
        friendCode(), await sha(token), name, name.toLowerCase(), race, mmr, now, now, PLACEMENTS, cleanRegion(body.region) || "NA").run();
      const p = await first(env, "SELECT * FROM players WHERE id=?", r.meta.last_row_id);
      return json({ token: `${p.id}.${token}`, me: mine(p) });
    } catch (e) {
      if (String(e.message).includes("name_l")) return fail(409, "That name is taken on the shared ladder. Pick another.");
    }
  }
  return fail(500, "Could not create the account. Try again.");
}

// The app calls this every half minute: it keeps "online" fresh and brings back everything the
// home page needs in one go.
async function ping(env, p, body, now) {
  const status = JSON.stringify(body.status || {}).slice(0, 400);
  const writes = [];
  if (status !== p.status || now - p.last_seen > 55) writes.push(run(env, "UPDATE players SET status=?1, last_seen=?2 WHERE id=?3", status, now, p.id));
  const reads = [
    run(env, "SELECT value FROM meta WHERE key='world'"),
    run(env, `SELECT p.id, p.code, p.name, p.race, p.mmr, p.ranked, p.s_wins, p.s_losses, p.streak, p.status, p.last_seen, p.region, p.avatar
        FROM friends f JOIN players p ON p.id=f.friend_id WHERE f.player_id=?1 AND p.banned=0`, p.id),
    run(env, "SELECT bot_id, created, info FROM holds WHERE player_id=?1", p.id),
  ];
  const res = await batch(env, [...reads, ...writes]);
  const world = res[0].results[0] ? res[0].results[0].value : "null";
  const friends = res[1].results.map((f) => ({ ...f, mmr: f.ranked ? Math.round(f.mmr) : null, ranked: !!f.ranked,
    status: safeParse(f.status), online: now - f.last_seen < 150 }));
  const hold = res[2].results[0] || null;
  return json(`{"world":${world},"me":${JSON.stringify(mine(p))},"friends":${JSON.stringify(friends)},"hold":${JSON.stringify(hold)}}`);
}

// Find an opponent: a bot near your MMR that is online and not in a game, the way the app picks one.
async function queue(env, p, body, now) {
  const m = await getMeta(env, ["state", "start_mmr", "lines"], now);
  const st = JSON.parse(m.state || "{}");
  const busy = new Set();
  for (const g of st.live || []) { busy.add(g.a); busy.add(g.b); }
  const online = new Set(Object.keys(st.sessions || {}).map(Number));
  const exclude = new Set([...(body.exclude || []).map(Number), ...safeParse(p.last_opps).slice(-6)]);
  // the rating of the race you queue as decides who you meet (apps older than 1.7.0 do not say: their profile race)
  const race = cleanRace(body.race) || cleanRace(p.race) || "terran";
  const mmr = entryOf(p, race).mmr;
  const [cands, held] = await batch(env, [
    run(env, "SELECT * FROM bots WHERE state=0 ORDER BY abs(mmr - ?1) LIMIT 160", mmr),
    run(env, "SELECT bot_id FROM holds WHERE until > ?1 AND player_id != ?2", now, p.id),
  ]);
  for (const h of held.results) busy.add(h.bot_id);
  for (const b of cands.results) b.est = est(b);
  const free = cands.results.filter((b) => !busy.has(b.id) && !exclude.has(b.id)).sort((x, y) => Math.abs(x.est - mmr) - Math.abs(y.est - mmr));
  if (!free.length) return fail(503, "Nobody is free to play right now. Try again in a moment.");
  let pool = [];
  for (let w = 90; w <= 900 && pool.length < 3; w += 60) pool = free.filter((b) => online.has(b.id) && Math.abs(b.est - mmr) <= w);
  if (pool.length < 3) pool = free.slice(0, 8);
  const weights = pool.map((b) => 1 / (40 + Math.abs(b.est - mmr)));
  for (let attempt = 0; attempt < 4 && pool.length; attempt++) {
    let roll = Math.random() * weights.reduce((a, b) => a + b, 0), idx = 0;
    while (idx < pool.length - 1 && (roll -= weights[idx]) > 0) idx += 1;
    const b = pool[idx];
    // how well this bot plays tonight: skill, daily form, luck; now and then an off game or a hot one
    const r = Math.random();
    let luck = gauss(0, 80);
    if (r < 0.07) luck -= uniform(200, 450); else if (r > 0.955) luck += uniform(120, 260);
    const level = Math.round(clamp(strength(b) + b.form + luck + (b.streak < 0 ? -Math.min(-b.streak, 5) * 14 * b.tilt : 0), 1200, 6500));
    const info = { mode: body.mode === "unranked" ? "unranked" : "ranked", level, bot_race: raceFor(b), bot_name: b.name, race,
      client_race: !!cleanRace(body.race) };
    const res = await batch(env, [
      run(env, "DELETE FROM holds WHERE player_id=?1", p.id),
      run(env, "INSERT OR IGNORE INTO holds (bot_id, player_id, created, until, info) VALUES (?,?,?,?,?)", b.id, p.id, now, now + 5400, JSON.stringify(info)),
    ]);
    if (res[1].meta.changes === 1) {
      const { skill, pot, learn, perf, form, trend, est: e, ...pub } = b;
      return json({ bot: { ...pub, rec: safeParse(b.rec), ranked: isRanked(b), est: Math.round(e) }, level, bot_race: info.bot_race, mode: info.mode, race });
    }
    pool.splice(idx, 1); weights.splice(idx, 1);      // someone else got that bot a moment ago
  }
  return fail(503, "Nobody is free to play right now. Try again in a moment.");
}

async function result(env, p, body, now, ctx) {
  const hold = await first(env, "SELECT * FROM holds WHERE player_id=?", p.id);
  if (!hold) return fail(409, "No game in progress.");
  const info = safeParse(hold.info);
  const outcome = body.outcome === "win" || body.outcome === "loss" ? body.outcome : "void";
  const release = run(env, "DELETE FROM holds WHERE player_id=?1", p.id);
  const idle = run(env, "UPDATE players SET status='{}', last_seen=?1 WHERE id=?2", now, p.id);
  const dur = clamp(Math.floor(Number(body.duration) || 0), 0, 4 * 3600);
  // a real game cannot be shorter than the time since the opponent was found
  const minGame = Number(env.MIN_GAME_S ?? 45);
  if (outcome === "void" || info.mode !== "ranked" || now - hold.created < minGame || dur > now - hold.created + 120 + (minGame ? 0 : 1e6)) {
    await batch(env, [release, idle]);
    return json({ counted: false, me: mine(p) });
  }
  const m = await getMeta(env, ["season_no", "season_key", "start_mmr", "lines"], now);
  const seasonNo = Number(m.season_no) || 0;
  const b = await first(env, "SELECT * FROM bots WHERE id=?", hold.bot_id);
  if (!b) { await batch(env, [release, idle]); return json({ counted: false, me: mine(p) }); }
  const won = outcome === "win";
  const map = MAPS.includes(body.map) ? body.map : String(body.map || "").slice(0, 40);
  const myRace = RACES.includes(body.my_race) ? body.my_race : (RACES.includes(p.race) ? p.race : "terran");
  // the rating this game counts for: the race queued as (Random included). Apps older than 1.7.0 do
  // not say which race they queued as, so for them it is the race they played.
  const race = info.client_race ? cleanRace(info.race) || myRace : RACES.includes(body.my_race) ? body.my_race : cleanRace(info.race) || myRace;
  const e = entryOf(p, race);
  const before = e.mmr, bBefore = b.mmr;
  const placement = e.placements_left > 0;
  const oppEst = est(b), streakBefore = e.streak;
  const delta = humanDelta(e, oppEst, won, seasonNo);
  e.mmr = Math.max(800, e.mmr + delta);
  bump(e, won, now);
  e.best_streak = Math.max(e.best_streak, e.streak);
  if (placement) { e.placements_left -= 1; if (e.placements_left === 0) { e.ranked = 1; e.season_peak = e.mmr; } }
  if (e.ranked) { e.peak = Math.max(e.peak, e.mmr); e.season_peak = Math.max(e.season_peak, e.mmr); }
  addRecord(p, won, info.bot_race, map);
  const earned = progress(p, { won, race: myRace, dur, placement, friend: false, oppAbove: oppEst - before, streakBefore, seasonKey: m.season_key, seasonNo }, now, e);
  syncMirror(p);
  const opps = [...safeParse(p.last_opps), b.id].slice(-10);
  // the bot's side of the same game
  b.mmr = clamp(b.mmr + botDelta(b, before, !won, seasonNo), 600, BOT_MMR_MAX);
  bump(b, !won, now);
  if (isRanked(b)) { b.peak = Math.max(b.peak, b.mmr); b.season_peak = Math.max(b.season_peak, b.mmr); }
  addRecord(b, !won, myRace, map);
  practice(b, !won);
  const stats = body.stats ? JSON.stringify(body.stats).slice(0, 6000) : null;
  await batch(env, [
    saveEntry(env, p.id, e),
    run(env, `UPDATE players SET mmr=?, peak=?, season_peak=?, wins=?, losses=?, s_wins=?, s_losses=?, streak=?, best_streak=?,
        placements_left=?, ranked=?, last_opps=?, rec=?, status='{}', last_seen=? WHERE id=?`,
      p.mmr, p.peak, p.season_peak, p.wins, p.losses, p.s_wins, p.s_losses, p.streak, p.best_streak, p.placements_left,
      p.ranked, JSON.stringify(opps), JSON.stringify(p.rec), now, p.id),
    run(env, `UPDATE bots SET skill=?, pot=?, mmr=?, peak=?, season_peak=?, wins=?, losses=?, s_wins=?, s_losses=?, streak=?,
        last_played=?, rec=? WHERE id=?`,
      b.skill, b.pot, b.mmr, b.peak, b.season_peak, b.wins, b.losses, b.s_wins, b.s_losses, b.streak, now, JSON.stringify(b.rec), b.id),
    gameInsert(env, [[now, -p.id, b.id, won ? -p.id : b.id, map, dur, r1(before), r1(bBefore), r1(delta), String(body.note || "").slice(0, 40),
      myRace, info.bot_race, r1(e.mmr), r1(b.mmr), p.name, b.name, stats]]),
    release,
    run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')"),
  ]);
  return json({ counted: true, race, before, after: e.mmr, delta, placement, placements_left: e.placements_left, ranked: !!e.ranked,
    bot: { before: bBefore, after: b.mmr }, progress: earned, me: mine(p) });
}

// ------------------------------------------------------------------ Discord
// A player can link a Discord channel (a webhook they paste in Settings). Their own app posts their
// games there; this sends the same summary to the channels their friends linked, so one channel
// shows the whole group. The text comes from the player's app, so it is cut to size and can never
// ping anyone.
const HOOK_OK = /^https:\/\/(?:ptb\.|canary\.)?discord(?:app)?\.com\/api\/webhooks\/\d+\/[\w-]+$/;
const cleanHook = (u) => (HOOK_OK.test(String(u || "").trim()) ? String(u).trim() : "");
async function relay(env, ctx, playerIds, text) {
  text = String(text || "").slice(0, 1800);
  if (!text.trim() || !playerIds.length) return 0;
  const ids = JSON.stringify(playerIds);
  const rows = await all(env, `SELECT DISTINCT p.webhook AS w FROM friends f JOIN players p ON p.id=f.friend_id
      WHERE f.player_id IN (SELECT value FROM json_each(?1)) AND p.banned=0 AND p.webhook != ''
      AND p.webhook NOT IN (SELECT webhook FROM players WHERE id IN (SELECT value FROM json_each(?1)))`, ids);
  const send = Promise.allSettled(rows.slice(0, 8).map((r) => fetch((env.HOOK_BASE || "") + (env.HOOK_BASE ? encodeURIComponent(r.w) : r.w), {
    method: "POST", headers: { "content-type": "application/json", "user-agent": "KuroLadder" },
    body: JSON.stringify({ content: text, username: "KuroLadder", allowed_mentions: { parse: [] } }) })));
  if (ctx && ctx.waitUntil) ctx.waitUntil(send); else await send;
  return rows.length;
}

// ------------------------------------------------------------------ public views
async function ladder(env, now) {
  const m = await getMeta(env, ["ladder"], now).catch(() => ({}));
  if (m.ladder) {
    const at = Number(m.ladder.slice(6, m.ladder.indexOf(",")));
    if (now - at < 60) return json(m.ladder);
  }
  const row = await first(env, `SELECT json_group_array(json_array(id,name,clan,country,race,round(mmr),s_wins,s_losses,streak,region)) AS j FROM (
      SELECT id, name, clan, country, race, mmr, s_wins, s_losses, streak, ${BOT_REGION} AS region FROM bots WHERE state=0 AND s_wins+s_losses>=${PLACEMENTS}
      UNION ALL SELECT -p.id, p.name, '', p.country, pr.race, pr.mmr, pr.s_wins, pr.s_losses, pr.streak, p.region
        FROM player_races pr JOIN players p ON p.id=pr.player_id WHERE pr.ranked=1 AND p.banned=0
      ORDER BY mmr DESC)`);
  const counts = await first(env, "SELECT (SELECT COUNT(*) FROM bots WHERE state=0) AS bots, (SELECT COUNT(*) FROM players WHERE banned=0) AS players");
  // rows: [id (negative = human), name, clan, country, race, mmr, season wins, season losses, streak, region], best first.
  // A human has one row for each race they are ranked with (race is terran, zerg, protoss or random).
  const body = `{"at":${Math.floor(now)},"total":${counts.bots + counts.players},"rows":${row.j}}`;
  await setMeta(env, "ladder", body).run();
  return json(body);
}

// Everything an app needs to draw the ladder itself: every active bot and every human, one blob,
// rebuilt at most once a minute. Bot rows:
// [id,name,clan,country,race,mmr,s_wins,s_losses,streak,wins,losses,peak,season_peak,style,manner,gg,activity,fav_map,joined,bg,arc,talk,panic,tilt,region]
// Human rows: [id (negative),name,race,country,mmr,s_wins,s_losses,streak,wins,losses,peak,season_peak,ranked,last_seen,placements_left,region]
// (a human row stands for the player's best ranked race). Race rows, one per race a human has played:
// [id (negative),race,mmr,s_wins,s_losses,streak,wins,losses,peak,season_peak,ranked,placements_left]
async function roster(env, now) {
  const m = await getMeta(env, ["roster"], now).catch(() => ({}));
  if (m.roster) {
    const at = Number(m.roster.slice(6, m.roster.indexOf(",")));
    if (now - at < 120) return json(m.roster);
  }
  const [bots, humans, races] = await batch(env, [
    run(env, `SELECT json_group_array(json_array(id,name,clan,country,race,round(mmr,1),s_wins,s_losses,streak,wins,losses,round(peak),
        round(season_peak),style,manner,gg,activity,fav_map,joined,bg,arc,talk,panic,tilt,${BOT_REGION})) AS j FROM bots WHERE state=0`),
    run(env, `SELECT json_group_array(json_array(-id,name,race,country,round(mmr,1),s_wins,s_losses,streak,wins,losses,round(peak),
        round(season_peak),ranked,last_seen,placements_left,region)) AS j FROM players WHERE banned=0`),
    run(env, `SELECT json_group_array(json_array(-pr.player_id,pr.race,round(pr.mmr,1),pr.s_wins,pr.s_losses,pr.streak,pr.wins,pr.losses,
        round(pr.peak),round(pr.season_peak),pr.ranked,pr.placements_left)) AS j FROM player_races pr JOIN players p ON p.id=pr.player_id
        WHERE p.banned=0`),
  ]);
  const body = `{"at":${Math.floor(now)},"bots":${bots.results[0].j},"humans":${humans.results[0].j},"races":${races.results[0].j}}`;
  await setMeta(env, "roster", body).run();
  return json(body);
}

async function profile(env, id) {
  const human = id < 0;
  const who = human
    ? await first(env, `SELECT ${PUBLIC_PLAYER} FROM players WHERE id=? AND banned=0`, -id)
    : await first(env, `SELECT ${PUBLIC_BOT} FROM bots WHERE id=?`, id);
  if (!who) return fail(404, "No such player.");
  const games = await all(env, `SELECT id,ts,a,b,winner,map,dur,a_mmr,b_mmr,delta,note,a_race,b_race,a_after,b_after,a_name,b_name
      FROM games WHERE a=?1 OR b=?1 ORDER BY ts DESC LIMIT 60`, id);
  who.rec = safeParse(who.rec);
  if (human) {
    who.id = id; who.status = safeParse(who.status); who.ranked = !!who.ranked; if (!who.ranked) who.mmr = null;
    who.races = {};
    for (const e of await all(env, "SELECT * FROM player_races WHERE player_id=?", -id)) who.races[e.race] = entryOut(e);
  }
  else { who.ranked = isRanked(who); if (!who.ranked) who.mmr = null; }
  return json({ who, human, games });
}

// Profile pictures. Anything the player's app sends is allowed: PNG, JPEG, WebP or GIF, up to about
// 1 MB (the app shrinks still pictures to 256 pixels first; a GIF is kept as it is so it still moves).
const AVATAR_MAX_CHARS = 1400000;
const AVATAR_MIME = ["image/png", "image/jpeg", "image/webp", "image/gif"];
async function avatarSet(env, p, body, now) {
  if (body.clear) {
    await batch(env, [run(env, "DELETE FROM avatars WHERE player_id=?", p.id), run(env, "UPDATE players SET avatar=0 WHERE id=?", p.id)]);
    return json({ ok: true, me: mine({ ...p, avatar: 0 }) });
  }
  const mime = String(body.mime || "");
  const data = String(body.data || "");
  if (!AVATAR_MIME.includes(mime)) return fail(400, "Use a PNG, JPEG, WebP or GIF picture.");
  if (data.length < 40 || data.length > AVATAR_MAX_CHARS || !/^[A-Za-z0-9+/]+={0,2}$/.test(data)) return fail(400, "That picture could not be read, or it is over 1 MB.");
  const ver = Math.floor(now);
  await batch(env, [
    run(env, "INSERT INTO avatars (player_id, mime, data, updated) VALUES (?1, ?2, ?3, ?4) ON CONFLICT(player_id) DO UPDATE SET mime=?2, data=?3, updated=?4", p.id, mime, data, now),
    run(env, "UPDATE players SET avatar=?1 WHERE id=?2", ver, p.id),
  ]);
  return json({ ok: true, me: mine({ ...p, avatar: ver }) });
}
async function avatarGet(env, id) {
  const row = await first(env, "SELECT a.mime, a.data FROM avatars a JOIN players p ON p.id=a.player_id WHERE a.player_id=? AND p.banned=0", Math.abs(id));
  if (!row) return fail(404, "No picture.");
  const bin = atob(row.data), bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  // the address carries the picture's version, so a copy can be kept for a long time
  return new Response(bytes, { headers: { "content-type": row.mime, "cache-control": "public, max-age=604800, immutable",
    "access-control-allow-origin": "*", "x-content-type-options": "nosniff" } });
}

async function friend(env, p, body, now) {
  const code = String(body.code || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  const other = await first(env, "SELECT id, name FROM players WHERE code=? AND banned=0", code);
  if (!other) return fail(404, "No player has that friend code.");
  if (other.id === p.id) return fail(400, "That is your own code.");
  if (body.remove) {
    await batch(env, [run(env, "DELETE FROM friends WHERE player_id=?1 AND friend_id=?2", p.id, other.id),
      run(env, "DELETE FROM friends WHERE player_id=?2 AND friend_id=?1", p.id, other.id)]);
    return json({ ok: true, removed: other.name });
  }
  await batch(env, [run(env, "INSERT OR IGNORE INTO friends (player_id, friend_id, added) VALUES (?,?,?)", p.id, other.id, now),
    run(env, "INSERT OR IGNORE INTO friends (player_id, friend_id, added) VALUES (?,?,?)", other.id, p.id, now)]);
  return json({ ok: true, added: other.name });
}

// ------------------------------------------------------------------ entry points
export default {
  async scheduled(event, env, ctx) {
    await tick(env, Date.now() / 1000);
  },

  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";
    const now = Date.now() / 1000;
    try {
      if (req.method === "GET") {
        if (path === "/") return json({ name: "KuroLadder shared ladder", version: VERSION });
        if (path === "/health") {
          const m = await getMeta(env, ["sim_time", "season_key", "season_no", "created", "state", "usage"], now);
          const st = safeParse(m.state);
          return json({ ok: true, version: VERSION, sim_time: Number(m.sim_time), behind_minutes: Math.floor((now - Number(m.sim_time)) / 60),
            season: m.season_key, season_no: Number(m.season_no), created: Number(m.created),
            online: Object.keys(st.sessions || {}).length, in_game: (st.live || []).length * 2,
            // database rows the ladder itself used, per UTC day (free plan: 5,000,000 read, 100,000 written)
            usage: safeParse(m.usage) });
        }
        if (path === "/world") { const m = await getMeta(env, ["world"], now); return json(m.world || "null"); }
        if (path === "/ladder") return await ladder(env, now);
        if (path === "/roster") return await roster(env, now);
        if (path === "/pro") return await proView(env, now);
        if (path === "/profile") return await profile(env, Number(url.searchParams.get("id")) || 0);
        if (path === "/catalog") return json({ achievements: ACHIEVEMENTS, level_max: LEVEL_MAX, level_base: 400, level_step: 100 });
        if (path === "/avatar") return await avatarGet(env, Number(url.searchParams.get("id")) || 0);
        return fail(404, "Not found.");
      }
      if (req.method !== "POST") return fail(405, "Use GET or POST.");
      const text = await req.text();
      if (text.length > (path === "/avatar" ? AVATAR_MAX_CHARS + 2000 : 20000)) return fail(413, path === "/avatar" ? "That picture is too big. Keep it under 1 MB." : "Too large.");
      let body = {};
      try { body = text ? JSON.parse(text) : {}; } catch { return fail(400, "Bad request."); }
      if (path === "/register") return await register(env, body, now);
      if (path.startsWith("/admin/")) return await admin(env, req, path, body, now);
      const p = await auth(env, req);
      if (!p) return fail(401, "Not signed in to the shared ladder.");
      if (path === "/ping") return await ping(env, p, body, now);
      if (path === "/queue") return await queue(env, p, body, now);
      if (path === "/result") return await result(env, p, body, now, ctx);
      if (path === "/relay") return json({ sent: await relay(env, ctx, [p.id], body.summary) });
      if (path === "/cancel") { await run(env, "DELETE FROM holds WHERE player_id=?", p.id).run(); return json({ ok: true }); }
      if (path === "/friend") return await friend(env, p, body, now);
      if (path === "/friend_game") return await friendGame(env, p, body, now);
      if (path === "/trophy") return await trophy(env, p, body, now);
      if (path === "/avatar") return await avatarSet(env, p, body, now);
      if (path === "/me") {
        const race = ["terran", "zerg", "protoss", "random"].includes(body.race) ? body.race : p.race;
        const region = cleanRegion(body.region) || p.region || "NA";
        const hook = body.webhook === undefined ? (p.webhook || "") : cleanHook(body.webhook);
        // a title is worn only if the achievement behind it has been earned; "" takes it off
        const g = progOf(p);
        // the pro circuit runs in the app; it tells us the player's tier for this act ("t1" a pro, "t2" Challengers)
        if (body.pro_tier !== undefined) {
          const tier = ["t1", "t2"].includes(body.pro_tier) ? body.pro_tier : "";
          const sm = await getMeta(env, ["season_key", "season_no"], now);
          const pro = (g.pro ||= {});
          const was = pro[sm.season_key];
          // a pro stays a pro for the whole act, even if a later report says otherwise
          if (tier && !(was && was.tier === "t1")) pro[sm.season_key] = { no: Number(sm.season_no) || 0, tier };
          if (tier === "t1") grant(g, "turn_pro", now);
          const keys = Object.keys(pro).sort();
          for (const k of keys.slice(0, Math.max(0, keys.length - 36))) delete pro[k];
        }
        if (body.title !== undefined) {
          const want = String(body.title || "");
          if (want && !ACH[want]) { const sm = await getMeta(env, ["season_key", "season_no"], now); fillActNos(g, sm.season_key, Number(sm.season_no) || 0); }
          if (!want) delete g.title;
          else if (titleOk(g, want)) g.title = want;
          else return fail(400, "You have not unlocked that title.");
        }
        await run(env, "UPDATE players SET race=?, region=?, webhook=?, rec=? WHERE id=?", race, region, hook, JSON.stringify(p.rec), p.id).run();
        if (region !== p.region) await run(env, "DELETE FROM meta WHERE key IN ('ladder','roster')").run();
        return json({ me: mine({ ...p, race, region, webhook: hook }) });
      }
      return fail(404, "Not found.");
    } catch (e) {
      return fail(500, "Server error: " + String(e && e.message).slice(0, 200));
    }
  },
};

// Owner-only tools. They work only when an ADMIN_KEY secret is set on the Worker.
async function admin(env, req, path, body, now) {
  if (!env.ADMIN_KEY || req.headers.get("x-admin-key") !== env.ADMIN_KEY) return fail(403, "Not allowed.");
  if (path === "/admin/tick") return json(await tick(env, Number(body.now) || now, Number(body.steps) || 10));
  if (path === "/admin/procup") return json({ ran: await runProCup(env, now, seasonKey(now), String(body.week || "test-" + Math.floor(now))) });
  if (path === "/admin/ban") { await run(env, "UPDATE players SET banned=?1 WHERE name_l=?2", body.undo ? 0 : 1, String(body.name || "").toLowerCase()).run(); return json({ ok: true }); }
  if (path === "/admin/sql" && env.ALLOW_SQL) return json(await all(env, String(body.sql)));
  return fail(404, "Not found.");
}
