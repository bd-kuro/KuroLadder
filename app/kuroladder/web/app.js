"use strict";
/* KuroLadder front end. Plain JavaScript, no libraries, works offline. */

const $ = (s, el) => (el || document).querySelector(s);
const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = { state: null, route: "", race: null, mode: "ranked", ladder: { league: "", q: "", page: 0 }, custom: {}, flow: null, showGraph: false };
const LEAGUES = ["grandmaster", "masters", "diamond", "platinum", "gold", "silver", "bronze"];
const LNAME = { grandmaster: "Grandmaster", masters: "Masters", diamond: "Diamond", platinum: "Platinum", gold: "Gold", silver: "Silver", bronze: "Bronze", unranked: "Unranked" };
const LCOLOR = { bronze: "#c07f52", silver: "#b3bdca", gold: "#e6b84a", platinum: "#68d5cd", diamond: "#6ea8ff", masters: "#c98bff", grandmaster: "#ff4264", unranked: "#6c637b" };
const RNAME = { NA: "Americas", EU: "Europe", KR: "Korea", CN: "China" };
const regionTag = (r) => (r ? `<span class="rtag r-${esc(r)}" title="${esc(RNAME[r] || r)}">${esc(r)}</span>` : "");
// league lines are fixed MMR numbers; they come with the app state so the graph can draw them
const LNAMES = ["Silver", "Gold", "Platinum", "Diamond", "Masters"];
const leagueLines = () => { const l = S.state && S.state.lines && S.state.lines.lines; return l ? LNAMES.map((n, i) => [l[i + 1], n]) : []; };

async function api(name, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let r;
  try { r = await fetch("/api/" + name, opt); } catch (e) { throw new Error("The app is not responding. Close this window and start KuroLadder again."); }
  const j = await r.json().catch(() => ({ error: "Bad answer from the app." }));
  if (!r.ok || j.error) throw new Error(j.error || "Request failed.");
  return j;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.style.display = "block";
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.style.display = "none"), 5200);
}
const fmtDur = (s) => { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
const fmtNum = (n) => (n == null ? "–" : Math.round(n).toLocaleString("en-US"));
function ago(ts) {
  const d = Date.now() / 1000 - ts;
  if (d < 60) return "just now"; if (d < 3600) return Math.floor(d / 60) + " min ago";
  if (d < 86400) return Math.floor(d / 3600) + " h ago"; if (d < 86400 * 14) return Math.floor(d / 86400) + " d ago";
  return new Date(ts * 1000).toLocaleDateString();
}
const dateStr = (ts) => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const raceChip = (r) => `<span class="race ${esc(r || "random")}" title="${esc(cap(r || "random"))}">${esc((r || "r")[0].toUpperCase())}</span>`;
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");
const signed = (n) => (n > 0 ? "+" : "") + Math.round(n);
const pct = (w, l) => (w + l ? Math.round((100 * w) / (w + l)) + "%" : "–");

/* League emblem: an original shard mark. More shards = higher tier inside the league. */
function emblem(league, tier, size) {
  size = size || 64; const c = LCOLOR[league] || LCOLOR.unranked;
  if (league === "unranked") return `<svg width="${size}" height="${size}" viewBox="0 0 64 64" aria-label="Unranked"><path d="M32 5 56 20v24L32 59 8 44V20Z" fill="none" stroke="${c}" stroke-width="2" stroke-dasharray="5 4"/><text x="32" y="41" text-anchor="middle" font-family="Dela, sans-serif" font-size="24" fill="${c}">?</text></svg>`;
  const shards = league === "grandmaster" ? 5 : 4 - (tier || 3);
  let inner = "";
  const sets = { 1: [[32, 14, 44]], 2: [[24, 18, 42], [40, 18, 42]], 3: [[20, 22, 42], [32, 12, 46], [44, 22, 42]], 5: [[14, 28, 40], [23, 20, 44], [32, 10, 48], [41, 20, 44], [50, 28, 40]] };
  for (const [x, top, bot] of sets[shards] || sets[1]) inner += `<path d="M${x} ${top} l5 ${(bot - top) * 0.62} -5 ${(bot - top) * 0.38} -5 -${(bot - top) * 0.38}Z" fill="${c}"/>`;
  const crown = league === "grandmaster" ? `<path d="M18 52h28l-3 5H21Z" fill="${c}"/>` : "";
  return `<svg width="${size}" height="${size}" viewBox="0 0 64 64" aria-label="${esc(LNAME[league] || "")}"><path d="M32 3 58 18v26L32 61 6 44V18Z" fill="#0c0a11" stroke="${c}" stroke-width="2.5"/><path d="M32 3 58 18v26L32 61 6 44V18Z" fill="${c}" opacity=".10"/>${inner}${crown}</svg>`;
}
// A Grandmaster still under the Masters line shows as "(GM) Diamond 1": GM is the top 50, whatever their MMR.
const gmSub = (r) => r.sub || (r.league_name && String(r.league_name).startsWith("(GM) ") ? String(r.league_name).slice(5) : null);
const leagueText = (r) => gmSub(r) ? `<span class="lg-grandmaster">(GM)</span> <span class="lg-${esc(String(gmSub(r)).split(" ")[0].toLowerCase())}">${esc(gmSub(r))}</span>`
  : `<span class="lg-${esc(r.league)}">${esc(LNAME[r.league] || "")}${r.tier ? " " + r.tier : ""}</span>`;
// The pro mark: a gold crest next to the name of every Pro League player (tier 1) this act.
const PRO_MARK = `<svg class="promark" width="15" height="15" viewBox="0 0 16 16" role="img" aria-label="Pro"><title>Pro: plays in the Pro League this act</title><defs><linearGradient id="pmg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffe08a"/><stop offset="1" stop-color="#b07a1a"/></linearGradient></defs><path d="M8 .8 14.6 3v5.1c0 3.6-2.7 6.2-6.6 7.4C4.1 14.3 1.4 11.7 1.4 8.1V3z" fill="url(#pmg)"/><path d="M8 3.6l1.3 2.7 3 .4-2.2 2.1.5 3L8 10.4l-2.6 1.4.5-3-2.2-2.1 3-.4z" fill="#3a2606"/></svg>`;
const pname = (r) => `${r.clan ? `<span class="clan">&lt;${esc(r.clan)}&gt;</span>` : ""}${esc(r.name)}${r.pro ? " " + PRO_MARK : ""}`;

/* ---------------------------------------------------------------- navigation */
// one section per game, then the things that belong to the app as a whole
const NAV = [["", "StarCraft II"], ["play", "Play"], ["ladder", "Ladder"], ["chat", "Chat"], ["friends", "Friends"], ["matches", "Matches"], ["stats", "Stats"], ["learn", "Learn"], ["events", "Tournaments"], ["orgs", "Orgs"], ["profile/0", "Profile"],
  ["", "Dota 2"], ["dota", "Play"], ["dladder", "Ladder"], ["dchat", "Chat"], ["dfriends", "Friends"], ["dteams", "Teams"], ["dmatches", "Matches"], ["dstats", "Stats"], ["dlearn", "Learn"], ["dcups", "Tournaments"], ["dprofile", "Profile"],
  ["", "KuroLadder"], ["inbox", "Inbox"], ["settings", "Settings"]];
const NAV_ALSO = { match: "matches", event: "events", dmatch: "dmatches", dbot: "dladder", bfriends: "chat", dteam: "dteams" };      // pages that light up another entry
function drawRail() {
  const st = S.state; const base = S.route.split("/")[0];
  $("#nav").innerHTML = NAV.map(([k, label]) => {
    if (!k) return `<div class="navh">${label}</div>`;
    const on = (k.split("/")[0] === base || NAV_ALSO[base] === k) && (k !== "profile/0" || S.route === "profile/0");
    const tag = k === "events" && st && st.event && st.event.waiting ? '<span class="tag">match</span>'
      : k === "inbox" && st && st.inbox_unread ? `<span class="tag">${st.inbox_unread}</span>`
      : k === "dchat" && SOC.dota.unread ? `<span class="tag">${SOC.dota.unread}</span>` : k === "dfriends" && SOC.dota.requests ? `<span class="tag">${SOC.dota.requests}</span>`
      : k === "chat" && SOC.sc2.unread + SOC.sc2.requests ? `<span class="tag">${SOC.sc2.unread + SOC.sc2.requests}</span>` : "";
    return `<a class="${on ? "on" : ""}" href="#/${k}">${label}${tag}</a>`;
  }).join("");
  if (st) $("#railfoot").innerHTML = `<div title="${esc(st.season.name)}"><b>${esc(st.season.name.split(" (")[0])}</b></div><div title="${st.season.next_hard ? "The next act opens a new episode: everyone goes back to the same starting MMR and plays full placements." : "The next act is a soft reset: every MMR is pulled a quarter of the way back to the start, then five small placement games."}">${st.season.days_left} days left, then ${st.season.next_hard ? "a new episode" : "a soft reset"}</div>
    <div class="mt8"><span class="dot"></span><b>${st.online}</b> online, <b>${st.in_game}</b> in a game</div><div>${fmtNum(st.games_today)} games in the last day</div>${st.shared && st.shared.on ? `<div class="mt8" style="color:var(--violet2)"><b>Shared ladder</b>${st.shared.ok ? "" : " (offline)"}</div>` : ""}`;
}
function go(route) { location.hash = "#/" + route; }
window.addEventListener("hashchange", render);

async function refreshState() { if (!S.maps) S.maps = (await api("maps")).maps; S.update = await api("update").catch(() => null); S.state = await api("state"); if (S.race == null) S.race = S.state.player.race; drawRail(); drawFbar().catch(() => {}); return S.state; }

async function render() {
  S.route = (location.hash.replace(/^#\/?/, "") || "play");
  const [name, arg] = S.route.split("/");
  try {
    if (!S.state) await refreshState();
    drawRail();
    if (!S.state.player.onboarded) showOnboarding();
    const fn = { friends: pageFriends, play: pagePlay, ladder: pageLadder, matches: pageMatches, match: pageMatch, stats: pageStats, learn: pageLearn, dota: pageDota, dmatch: pageDotaMatch, dladder: pageDotaLadder, dmatches: pageDotaMatches, dstats: pageDotaStats, dprofile: pageDotaProfile, dbot: pageDotaBot, dchat: pageDotaChat, dfriends: pageDotaFriends, dcups: pageDotaCups, dteams: pageDotaTeams, dteam: pageDotaTeam, dlearn: pageDotaLearn, orgs: pageSc2Orgs, chat: pageSc2Chat, bfriends: pageSc2BotFriends, events: pageEvents, event: pageEvent, profile: pageProfile, settings: pageSettings, inbox: pageInbox }[name] || pagePlay;
    await fn(arg);
    if (S.state && S.state.recap && !S.recapShown) showRecap(S.state.recap);
    else maybeTurnedPro();
    $("#main").scrollTop = 0;
  } catch (e) { $("#page").innerHTML = `<div class="panel"><h2>Something went wrong</h2><p class="muted">${esc(e.message)}</p><button class="btn" onclick="location.reload()">Reload</button></div>`; }
}

/* ---------------------------------------------------------------- shared ladder bits */
const tagHuman = (r) => (r.friend ? ' <span class="badge" style="border-color:var(--violet);color:var(--violet2)">friend</span>' : r.human ? ' <span class="badge">player</span>' : "");
function friendLine(f, extra) {
  const what = f.state === "playing" ? `in a game vs ${esc(f.opp || "?")}${f.map ? " on " + esc(f.map) : ""}` : f.state === "found" ? "match found" : f.online ? "online" : "offline";
  return `<div class="it" style="cursor:pointer" onclick="go('profile/${f.id}')"><span class="on-dot ${f.state === "playing" ? "game" : f.online ? "on" : ""}"></span>${raceChip(f.race)}<b>${esc(f.name)}</b>
    <span class="lg-${f.league}">${f.ranked ? esc(f.league_name) + " · " + f.mmr : "Unranked"}</span><span class="t">${what}</span>${extra || ""}</div>`;
}
async function sharedFriends() { try { return await api("net_friends"); } catch (e) { return { friends: [], code: null }; } }
/* ---- progress: pictures, trophies, levels, achievements. All drawn here; nothing is borrowed art. */
const hashStr = (t) => { let h = 2166136261; for (const c of String(t)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619) >>> 0; } return h; };
// A picture for anyone who has not uploaded one: a 5x5 mirrored tile pattern made from their name.
function tileFace(name, size) {
  const h = hashStr(name), hue = h % 360;
  let bits = (hashStr(name + "#") ^ (h >>> 13)) & 0x7fff, on = 0;
  for (let i = 0; i < 15; i++) on += (bits >>> i) & 1;
  if (on < 5) bits ^= 0x5ab5;                    // never a blank or nearly blank tile
  let cells = "";
  for (let y = 0; y < 5; y++) for (let x = 0; x < 3; x++) if ((bits >>> (y * 3 + x)) & 1) {
    cells += `<rect x="${x}" y="${y}" width="1" height="1"/>${x < 2 ? `<rect x="${4 - x}" y="${y}" width="1" height="1"/>` : ""}`;
  }
  return `<svg class="pfp" width="${size}" height="${size}" viewBox="-1 -1 7 7" role="img" aria-label="${esc(name)}"><rect x="-1" y="-1" width="7" height="7" fill="hsl(${hue} 32% 13%)"/><g fill="hsl(${(hue + 40) % 360} 70% 66%)">${cells}</g></svg>`;
}
const face = (p, size) => (p.avatar_url ? `<img class="pfp" width="${size}" height="${size}" src="${esc(p.avatar_url)}" alt="" onerror="this.outerHTML=tileFace(this.dataset.n, ${size})" data-n="${esc(p.name)}">` : tileFace(p.name, size));
// Trophies: the shape says which tournament (Cup, Major, Pro Cup), the metal says where you finished.
const TROPHY_KIND = { cup: "Kuro Cup", major: "Kuro Major", pro: "Pro Cup", pro_player: "Pro Cup", challengers: "Challengers",
  challengers_open: "Challengers", pro_league: "Pro League", kwc: "Kuro World Cup" };
const TROPHY_METAL = { Champion: ["#f3cd62", "#a9781c"], "Runner-up": ["#cfd6e0", "#77808d"], "Top 4": ["#d18f5e", "#7d4a26"], "Top 8": ["#7f7890", "#463f55"], "Top 16": ["#5d566c", "#37313f"] };
function trophyArt(kind, place, size) {
  const [hi, lo] = TROPHY_METAL[place] || TROPHY_METAL["Top 16"], id = "tg" + hashStr(kind + place);
  const k = { pro_player: "pro", pro_league: "pro", challengers: "major", challengers_open: "major" }[kind] || kind;
  if (k === "kwc") {      // the World Cup: a globe held up between two handles, on a tall base
    return `<svg width="${size}" height="${size}" viewBox="0 -5 48 48" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${hi}"/><stop offset="1" stop-color="${lo}"/></linearGradient></defs><g fill="url(#${id})"><circle cx="24" cy="9" r="10"/><path d="M13 12c-2 6 1 11 7 13l-1 3h10l-1-3c6-2 9-7 7-13-1 5-5 9-11 9s-10-4-11-9z"/><rect x="18" y="29" width="12" height="3"/><rect x="14" y="32" width="20" height="4"/><rect x="11" y="36" width="26" height="5"/></g><g fill="none" stroke="rgba(0,0,0,.35)" stroke-width="1"><ellipse cx="24" cy="9" rx="4.5" ry="10"/><path d="M14 9h20M15.5 4h17M15.5 14h17"/></g></svg>`;
  }
  const bowl = k === "cup" ? `<path d="M14 8h20v8a10 10 0 0 1-20 0z"/>`
    : k === "major" ? `<path d="M12 6h24v9a12 12 0 0 1-24 0z"/><path d="M12 8H6a6 6 0 0 0 7 8M36 8h6a6 6 0 0 1-7 8" fill="none" stroke="url(#${id})" stroke-width="2.4"/>`
    : `<path d="M11 6h26v8a13 13 0 0 1-26 0z"/><path d="M11 8H5a7 7 0 0 0 8 9M37 8h6a7 7 0 0 1-8 9" fill="none" stroke="url(#${id})" stroke-width="2.4"/><path d="M24 -3l2.2 4.6 5 .6-3.7 3.4 1 5-4.5-2.6-4.5 2.6 1-5L16.8 2.2l5-.6z"/>`;
  const stem = k === "cup" ? `<rect x="22" y="25" width="4" height="7"/><rect x="16" y="32" width="16" height="4"/>`
    : k === "major" ? `<rect x="22" y="26" width="4" height="6"/><rect x="15" y="32" width="18" height="3"/><rect x="12" y="35" width="24" height="4"/>`
    : `<rect x="22" y="26" width="4" height="5"/><rect x="16" y="31" width="16" height="3"/><rect x="13" y="34" width="22" height="3"/><rect x="10" y="37" width="28" height="4"/>`;
  return `<svg width="${size}" height="${size}" viewBox="0 -5 48 48" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${hi}"/><stop offset="1" stop-color="${lo}"/></linearGradient></defs><g fill="url(#${id})">${bowl}${stem}</g></svg>`;
}
const TROPHY_ORDER = ["kwc", "pro_league", "challengers", "challengers_open", "pro", "pro_player", "major", "cup"], PLACE_ORDER = ["Champion", "Runner-up", "Top 4", "Top 8", "Top 16"];
const troBadges = (o) => Object.entries(o || {}).map(([k, v]) => { const [kind, place] = k.split(":"); return [kind, place, v]; })
  .sort((x, y) => TROPHY_ORDER.indexOf(x[0]) - TROPHY_ORDER.indexOf(y[0]) || PLACE_ORDER.indexOf(x[1]) - PLACE_ORDER.indexOf(y[1]))
  .map(([kind, place, v]) => `<span class="trophy" title="${esc(TROPHY_KIND[kind] || kind)}: ${esc(place)}">${trophyArt(kind, place, 40)}<span><b>${esc(TROPHY_KIND[kind] || kind)}</b><br><span class="muted">${esc(place)}${v > 1 ? " ×" + v : ""}</span></span></span>`).join("");
async function catalog() { if (!S.catalog) S.catalog = await api("catalog").catch(() => ({ achievements: [] })); return S.catalog; }
// Titles: achievement titles, act titles ("E1 A2 Diamond 1": your best league that act) and tournament
// titles ("E1 A2 Kuro Cup Champion"). Acts are counted from 0 on the service; three acts make an episode.
const actTag = (no) => `E${Math.floor(no / 3) + 1} A${(no % 3) + 1}`;
function actNoOf(key, v) {
  if (v && v.no != null) return v.no;
  const se = S.state && S.state.season; if (!se || !se.key) return null;
  const [y, m] = key.split("-").map(Number), [y2, m2] = se.key.split("-").map(Number), back = (y2 - y) * 12 + (m2 - m);
  return back >= 0 && se.number - back >= 0 ? se.number - back : null;
}
function tierFromMmr(league, mmr) {
  const l = S.state && S.state.lines && S.state.lines.lines, i = ["bronze", "silver", "gold", "platinum", "diamond", "masters"].indexOf(league);
  if (!l || i < 0) return 0;
  const pos = (mmr - l[i]) / ((l[i + 1] - l[i]) / 3);
  return pos < 1 ? 3 : pos < 2 ? 2 : 1;
}
function titleText(cat, prog, id) {
  if (!id) return "";
  const a = (cat.achievements || []).find((x) => x.id === id); if (a) return a.title || "";
  const [kind, key, ev] = String(id).split(":");
  if (kind === "act") {
    const v = (prog.acts || {})[key], no = actNoOf(key, v); if (!v || no == null) return "";
    const tier = v.league === "grandmaster" ? 0 : (v.tier || tierFromMmr(v.league, v.mmr));
    return `${actTag(no)} ${LNAME[v.league] || v.league}${tier ? " " + tier : ""}`;
  }
  if (kind === "champ") {
    const v = (prog.champ || {})[key], no = actNoOf(key, v); if (!v || no == null || !((v.won || {})[ev] > 0)) return "";
    if (ev === "kwc") return `E${Math.floor(no / 3) + 1} KWC Champion`;     // once an episode, so it carries only the episode
    return `${actTag(no)} ${TROPHY_KIND[ev] || ev} Champion`;
  }
  if (kind === "pro") {      // a pro in the Pro League that act
    const v = (prog.pro || {})[key], no = actNoOf(key, v); if (!v || no == null || v.tier !== "t1") return "";
    return `${actTag(no)} T1 Pro`;
  }
  return "";
}
function titleChoices(cat, g) {
  const out = (cat.achievements || []).filter((a) => a.title && (g.achievements || {})[a.id]).map((a) => [a.id, a.title]);
  const recent = (o) => Object.keys(o || {}).sort().reverse();
  for (const k of recent(g.champ)) for (const ev of Object.keys(g.champ[k].won || {})) { const id = `champ:${k}:${ev}`, t = titleText(cat, g, id); if (t) out.push([id, t]); }
  for (const k of recent(g.pro)) { const id = `pro:${k}`, t = titleText(cat, g, id); if (t) out.push([id, t]); }
  for (const k of recent(g.acts)) { const id = `act:${k}`, t = titleText(cat, g, id); if (t) out.push([id, t]); }
  return out;
}
// pro-play titles wear the pro mark beside them
const proTitle = (id) => /^pro:|^champ:[^:]+:(kwc|pro_league)$|^(turn_pro|kwc_champ|pro_league_champ)$/.test(String(id || ""));
const titleOf = (cat, prog) => (prog && prog.title ? titleText(cat, prog, prog.title) : "");
const levelBar = (label, lv, cls) => `<div class="lvl ${cls || ""}"><div class="row spread"><span>${label}</span><span class="num"><b>Level ${lv.level}</b> <span class="muted">${lv.level >= 100 ? "max" : lv.into + " / " + lv.need + " XP"}</span></span></div><div class="bar"><i style="width:${lv.level >= 100 ? 100 : (100 * lv.into / lv.need).toFixed(1)}%"></i></div></div>`;
function progressPanels(p, cat, mine) {
  const g = p.progress; if (!g) return "";
  const got = g.achievements || {}, list = cat.achievements || [];
  const ach = list.map((a) => `<div class="ach ${got[a.id] ? "got" : ""}" title="${got[a.id] ? "Unlocked " + new Date(got[a.id] * 1000).toLocaleDateString() : "Locked"}"><b>${esc(a.name)}</b><span>${esc(a.desc)}</span>${a.title ? `<em>Title: ${esc(a.title)}</em>` : ""}</div>`).join("");
  const n = list.filter((a) => got[a.id]).length;
  const titles = titleChoices(cat, g);
  const pick = mine ? `<div class="row gap6 wrap mt8"><label class="small muted" for="titlesel">Title</label><select id="titlesel" class="sel"><option value="">None</option>${titles.map(([tid, t]) => `<option value="${esc(tid)}" ${g.title === tid ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>${titles.length ? "" : '<span class="small muted">Finish placements, win a tournament or unlock achievements to earn titles.</span>'}</div>` : "";
  const acts = Object.entries(g.acts || {}).sort().map(([k, v]) => { const no = actNoOf(k, v); return `<span class="actbadge lg-${esc(v.league)}" title="Best league in ${esc(k)}: ${v.mmr} MMR">${emblem(v.league, v.tier || 1, 34)}<span>${no == null ? esc(k) : actTag(no)}</span></span>`; }).join("");
  return `<div class="grid g2 mb"><div class="panel"><h2>Levels</h2>${levelBar("Account", g.account, "main")}
      ${levelBar(raceChip("terran") + " Terran", g.races.terran)}${levelBar(raceChip("zerg") + " Zerg", g.races.zerg)}${levelBar(raceChip("protoss") + " Protoss", g.races.protoss)}
      <p class="small muted" style="margin:10px 0 0">XP comes from rated games: 100 for playing, 60 for a win, up to 60 for time played, 40 for a placement game, 100 for your first win of the day.</p>${pick}
      ${acts ? `<h3 class="mt">Best league each act</h3><div class="row gap6 wrap">${acts}</div>` : ""}</div>
    <div class="panel"><h2>Achievements <span class="muted small">${n} of ${list.length}</span></h2><div class="achs">${ach || '<div class="empty">Nothing to show yet.</div>'}</div></div></div>`;
}
function earnedPanel(e, cat) {
  if (!e) return "";
  const names = (e.achievements || []).map((id) => (cat.achievements || []).find((a) => a.id === id)).filter(Boolean);
  return `<div class="panel mb earned"><div class="row spread wrap"><h2 style="margin:0">+${e.xp} XP</h2><span class="muted small">${e.parts.map(([k, v]) => `${esc(k)} ${v}`).join(" · ")}</span></div>
    ${e.level > e.level_before ? `<p class="up">Account level ${e.level_before} to ${e.level}</p>` : ""}${e.race_level > e.race_level_before ? `<p class="up">${cap(e.race)} level ${e.race_level_before} to ${e.race_level}</p>` : ""}
    ${names.map((a) => `<p class="up">Achievement: <b>${esc(a.name)}</b> <span class="muted">${esc(a.desc)}</span>${a.title ? ` You can now wear the title <b>${esc(a.title)}</b>.` : ""}</p>`).join("")}</div>`;
}
// Pictures: a still image is cropped square and shrunk to 256 pixels; a GIF is sent as it is so it keeps moving.
function readPicture(file) {
  return new Promise((resolve, reject) => {
    if (!/^image\/(png|jpeg|webp|gif)$/.test(file.type)) return reject(new Error("Use a PNG, JPEG, WebP or GIF picture."));
    const rd = new FileReader();
    rd.onerror = () => reject(new Error("That file could not be read."));
    if (file.type === "image/gif") {
      if (file.size > 1000000) return reject(new Error("That GIF is over 1 MB. Pick a smaller one."));
      rd.onload = () => resolve({ mime: "image/gif", data: String(rd.result).split(",")[1] });
      return rd.readAsDataURL(file);
    }
    rd.onload = () => { const img = new Image();
      img.onerror = () => reject(new Error("That picture could not be opened."));
      img.onload = () => { const c = document.createElement("canvas"); c.width = c.height = 256; const side = Math.min(img.width, img.height);
        c.getContext("2d").drawImage(img, (img.width - side) / 2, (img.height - side) / 2, side, side, 0, 0, 256, 256);
        let url = c.toDataURL("image/webp", 0.86); if (!url.startsWith("data:image/webp")) url = c.toDataURL("image/jpeg", 0.88);
        resolve({ mime: url.slice(5, url.indexOf(";")), data: url.split(",")[1] }); };
      img.src = String(rd.result); };
    rd.readAsDataURL(file);
  });
}
// The friends bar on the right of every page while you are on the shared ladder.
async function drawFbar() {
  const sh = (S.state && S.state.shared) || {};
  const on = !!(sh.on && sh.registered);
  $("#app").classList.toggle("fb", on);
  if (!on) return;
  const typed = $("#fbcode") ? $("#fbcode").value : "";
  const hadFocus = document.activeElement && document.activeElement.id === "fbcode";
  const nf = await sharedFriends();
  const row = (f) => { const game = f.state === "playing";
    const what = game ? `In a game vs ${esc(f.opp || "?")}` : f.state === "found" ? "Match found" : f.online ? "Online" : "Offline";
    return `<div class="f ${f.online ? "" : "off"}" onclick="go('profile/${f.id}')"><div class="n"><span class="on-dot ${game ? "game" : f.online ? "on" : ""}"></span>${esc(f.name)}</div>
      <div class="s"><span class="lg-${f.league}">${f.ranked ? esc(f.league_name) + " · " + f.mmr : "Unranked"}</span></div><div class="s ${game ? "game" : ""}">${what}</div></div>`; };
  $("#fbar").innerHTML = `<h3><span>FRIENDS</span><span>${nf.friends.filter((f) => f.online).length} online</span></h3>
    <div class="flist">${nf.friends.length ? nf.friends.map(row).join("") : `<div class="empty">Nobody yet. Swap friend codes to see each other here.</div>`}</div>
    <div class="foot">Your friend code<div class="code" id="fbmine" title="Click to copy">${esc(nf.code || "")}</div>
      <input type="text" id="fbcode" maxlength="8" placeholder="Friend's code" value="${esc(typed)}"><button class="btn" id="fbadd">Add friend</button></div>`;
  if (hadFocus) $("#fbcode").focus();
  $("#fbmine").onclick = async () => { try { await navigator.clipboard.writeText(nf.code); toast("Code copied."); } catch (e) { toast("Your code is " + nf.code); } };
  $("#fbadd").onclick = async () => { const code = $("#fbcode").value.trim(); if (!code) return; try { await api("net_friend", { code }); $("#fbcode").value = ""; toast("Friend added."); } catch (e) { toast(e.message); } drawFbar(); };
}

/* ---------------------------------------------------------------- play */
function rankBlock(p) {
  if (!p.ranked) {
    const done = p.placements_total - p.placements_left; let pips = "";
    for (let i = 0; i < p.placements_total; i++) pips += `<i class="${i < done ? "done" : ""}"></i>`;
    return `<div class="rank">${emblem("unranked", 0, 104)}<div><div class="lname lg-unranked">Unranked</div>
      <div class="mmr">Placement ${done} of ${p.placements_total}</div><div class="pips">${pips}</div>
      <div class="small muted mt8">Play ${p.placements_left} more ranked game${p.placements_left === 1 ? "" : "s"} to get your league and MMR.</div></div></div>`;
  }
  let bar = "";
  if (p.band_hi) { const f = Math.max(0, Math.min(1, (p.mmr - p.band_lo) / (p.band_hi - p.band_lo)));
    bar = `<div class="bar"><i style="width:${(f * 100).toFixed(1)}%"></i></div><div class="row spread small muted"><span class="num">${p.band_lo}</span><span>${Math.max(0, p.band_hi - p.mmr)} MMR to the next step up</span><span class="num">${p.band_hi}</span></div>`;
  } else bar = `<div class="small muted mt8">Grandmaster is the top 50 players who have reached Masters. You need ${p.gm_cut} MMR to get in right now.</div>`;
  return `<div class="rank">${emblem(p.league, p.tier, 104)}<div style="flex:1"><div class="lname lg-${p.league}">${esc(p.league_name)}</div>
    <div class="mmr num">${p.mmr} MMR <span class="dim" style="font-size:15px">rank ${p.rank} of ${p.total}</span></div>${bar}</div></div>`;
}
// Every race has its own rating. One line per race: its league and MMR, how far its placements are, or "new".
function raceStanding(r) {
  if (r.ranked) return `<span class="lg-${r.league}">${esc(r.league_name)}</span> <span class="num">${r.mmr}</span>`;
  if (r.played) return `<span class="muted">placements ${5 - r.placements_left}/5</span>`;
  return `<span class="dim">new</span>`;
}
function raceStrip(rs) {
  if (!rs || !rs.length) return "";
  return `<div class="row wrap small mt8" style="gap:14px">${rs.map((r) => `<span${r.active ? ' style="font-weight:600"' : ""}>${raceChip(r.race)} ${raceStanding(r)}</span>`).join("")}</div>
    <div class="small dim">Each race has its own MMR and placements. Random counts as a race of its own.</div>`;
}
function racesPanel(p) {
  const rs = (p.races || []).filter((r) => r.played || r.ranked);
  if (!rs.length) return "";
  return `<div class="panel mb"><h2>Races</h2><table><tbody>${rs.map((r) => `<tr><td>${raceChip(r.race)} ${cap(r.race)}${r.active ? ' <span class="badge">playing as</span>' : ""}</td>
    <td>${raceStanding(r)}${r.ranked ? ` <span class="muted small">rank ${r.rank}</span>` : ""}</td><td class="r num">${r.s_wins}–${r.s_losses} <span class="dim small">this act</span></td>
    <td class="r num">${r.wins}–${r.losses} <span class="dim small">all time</span></td></tr>`).join("")}</tbody></table></div>`;
}
async function pagePlay() {
  const st = await refreshState(); const p = st.player; const c = st.current;
  if (c && ["found", "launching", "playing"].includes(c.phase)) startFlow(c);
  let banners = updateBanner();
  const sh = st.shared || {};
  const nf = null;
  if (sh.on && !sh.ok) banners += `<div class="banner">The shared ladder can't be reached right now${sh.error ? ": " + esc(sh.error) : "."} Ranked games can't start until it is back. <button class="btn" onclick="location.reload()">Try again</button></div>`;
  if (sh.on && sh.pending) banners += `<div class="banner violet">Your last result has not reached the shared ladder yet. It is being sent again automatically.</div>`;
  if (!st.sc2.found) banners += `<div class="banner">StarCraft II was not found on this PC. <button class="btn" onclick="go('settings')">Open settings</button></div>`;
  if (st.sc2.maps < 3) banners += `<div class="banner">Map files are missing from the app's maps folder (${st.sc2.maps} of 3 found). Unzip KuroLadder again.</div>`;
  if (c && c.phase === "review") banners += `<div class="banner violet"><span>Your StarCraft II window from the last game is still open, so you can look around. It closes when you start the next game.</span><button class="btn" id="closesc2">Close it now</button>${c.result_id ? `<button class="btn" onclick="go('match/${c.result_id}')">Score screen</button>` : ""}</div>`;
  if (c && c.phase === "done" && c.error) banners += `<div class="banner">${esc(c.error)} <button class="btn" id="dismiss">OK</button></div>`;
  if (st.event && st.event.waiting) banners += `<div class="banner violet"><span><b>${esc(st.event.name)}</b>, ${esc(st.event.round)}: you play <b>${esc(st.event.opponent)}</b>${st.event.bo > 1 ? ` (best of ${st.event.bo}, ${st.event.score[0]}–${st.event.score[1]})` : ""}.</span><button class="btn red" id="playevent">Play this match</button><button class="btn" onclick="go('event/${st.event.id}')">Bracket</button></div>`;
  S.race = p.race;
  const races = ["terran", "zerg", "protoss", "random"].map((r) => `<button class="${S.race === r ? "on" : ""}" data-race="${r}">${cap(r)}</button>`).join("");
  const modes = `<button class="${S.mode === "ranked" ? "on" : ""}" data-mode="ranked">Ranked</button><button class="${S.mode === "unranked" ? "on" : ""}" data-mode="unranked">Unranked</button>`;
  const custom = S.mode !== "unranked" ? "" : `<div class="row wrap mt" style="align-items:flex-end">
      <label class="field" style="margin:0">Opponent MMR<input type="number" id="cmmr" min="1200" max="6500" step="50" value="${S.custom.mmr || (p.mmr || 2700)}" style="width:120px"></label>
      <label class="field" style="margin:0">Their race<select id="crace"><option value="">Any</option><option value="terran">Terran</option><option value="zerg">Zerg</option><option value="protoss">Protoss</option></select></label>
      <label class="field" style="margin:0">Playstyle<select id="cstyle"><option value="">Any</option><option value="standard">Standard</option><option value="macro">Greedy macro</option><option value="allin">All-in</option><option value="turtle">Turtle</option><option value="harass">Harasser</option><option value="cheese">Cheeser</option><option value="timing">Timing attacks</option></select></label>
      <label class="field" style="margin:0">Map<select id="cmap"><option value="">Any</option>${(S.maps || []).map((m) => `<option value="${esc(m.key)}">${esc(m.name)}</option>`).join("")}</select></label></div>
      <div class="small muted mt8">Unranked games never change MMR. Use them to practice against a specific kind of opponent.</div>`;
  const record = `<div class="tiles mt"><div class="tile"><div class="v num">${p.s_wins}–${p.s_losses}</div><div class="k">this act</div></div>
    <div class="tile"><div class="v num">${pct(p.s_wins, p.s_losses)}</div><div class="k">win rate</div></div>
    <div class="tile"><div class="v num ${p.streak > 0 ? "win" : p.streak < 0 ? "loss" : ""}">${p.streak > 0 ? "W" + p.streak : p.streak < 0 ? "L" + -p.streak : "–"}</div><div class="k">streak</div></div>
    <div class="tile"><div class="v num">${p.ranked ? p.season_peak : "–"}</div><div class="k">act peak</div></div></div>`;
  const fresh = st.ranked_count < 60 ? `<div class="panel mb"><h2>A brand new ladder</h2><p class="muted" style="margin:0">Everyone starts ${esc(st.season.name.split(" (")[0])} unranked, bots included. ${st.ranked_count} of ${st.ladder_size} players have finished placements so far. Leagues fill in as games get played, in real time, so the top of the ladder takes days to take shape.</p></div>` : "";
  const live = st.live.length ? st.live.slice(0, 7).map((g) => `<div class="it">${raceChip(g.a_race)}<span class="link" onclick="go('profile/${g.a_id}')">${esc(g.a)}</span><span class="dim">vs</span>${raceChip(g.b_race)}<span class="link" onclick="go('profile/${g.b_id}')">${esc(g.b)}</span>${g.friend ? '<span class="badge red">friend</span>' : ""}<span class="t">${esc(g.map)} ${fmtDur(g.elapsed)}</span></div>`).join("") : `<div class="empty">Nobody is in a game right now.</div>`;
  const feed = st.feed.length ? st.feed.slice(0, 9).map((g) => `<div class="it">${raceChip(g.w_race)}<span class="link" onclick="go('profile/${g.winner_id}')">${esc(g.winner)}</span><span class="dim">beat</span><span class="link" onclick="go('profile/${g.loser_id}')">${esc(g.loser)}</span>${g.note ? `<span class="badge red">${esc(g.note)}</span>` : ""}<span class="t">${fmtDur(g.dur)}, ${ago(g.ts)}</span></div>`).join("") : `<div class="empty">No finished games yet. Give it a few minutes.</div>`;
  const recent = st.recent.length ? `<table><tbody>${st.recent.map(matchRow).join("")}</tbody></table>` : `<div class="empty">You have not played yet. Pick a race and find a match.</div>`;
  const friendsPanel = !nf ? "" : `<div class="panel mb"><div class="row spread"><h2>Friends</h2><span class="muted small">Your friend code: <b class="num" style="color:var(--violet2);letter-spacing:2px">${esc(nf.code || "")}</b> <a class="link" onclick="go('friends')">Add a friend</a></span></div>
      ${nf.friends.length ? `<div class="feed">${nf.friends.slice(0, 8).map((f) => friendLine(f)).join("")}</div>` : `<p class="muted" style="margin:0">Nobody added yet. Give a friend your code, or type theirs on the Friends page. You will see their rank and what they are doing here.</p>`}</div>`;
  $("#page").innerHTML = `${banners}${fresh}${friendsPanel}
    <div class="grid g2">
      <div class="grid">
        <div class="panel red cut">${rankBlock(p)}${record}</div>
        <div class="panel">
          <div class="row spread wrap"><div class="seg" id="modes">${modes}</div><div class="row gap6"><span class="muted small">Play as</span><div class="seg" id="races">${races}</div></div></div>
          ${raceStrip(p.races)}
          ${custom}
          <div class="row mt" style="margin-top:24px"><button class="btn red big" id="find">Find match</button>
          <div class="small muted">${S.mode === "ranked" ? (p.ranked ? "Ranked games move your MMR. Your league follows your MMR straight away, up or down." : "Ranked placement game.") : "Practice game."}<br>Opens StarCraft II ${st.settings.display_mode === "windowed" ? "in a " + esc(st.settings.window_size.replace("x", " x ")) + " window" : (st.settings.display_mode === "borderless" ? "in windowed fullscreen" : "in fullscreen (" + esc(st.sc2.display || "your saved settings") + ")")}.</div></div>
        </div>
        <div class="panel"><div class="row spread"><h2>Your last games</h2><a class="link small muted" href="#/matches">All matches</a></div>${recent}</div>
      </div>
      <div class="grid" style="align-content:start">
        ${newsPanel(st.news)}
        <div class="panel feed"><h2>In a game right now</h2>${live}</div>
        <div class="panel feed"><h2>Just finished</h2>${feed}</div>
      </div>
    </div>`;
  for (const [id, k] of [["#crace", "race"], ["#cstyle", "style"], ["#cmap", "map"]]) if ($(id) && S.custom[k]) $(id).value = S.custom[k];
  $("#races").onclick = async (e) => { const r = e.target.dataset.race; if (!r || r === p.race) return;
    try { await api("me", { race: r }); S.race = r; S.state = null; pagePlay(); } catch (err) { toast(err.message); } };
  $("#modes").onclick = (e) => { const m = e.target.dataset.mode; if (m) { S.mode = m; pagePlay(); } };
  $("#find").onclick = () => {
    let opts = {};
    if (S.mode === "unranked") { opts = { mmr: +$("#cmmr").value, race: $("#crace").value, style: $("#cstyle").value, map: $("#cmap").value }; S.custom = opts; }
    queue(S.mode, opts);
  };
  wireUpdate();
  if ($("#closesc2")) $("#closesc2").onclick = async () => { await api("close_sc2", {}); pagePlay(); };
  if ($("#dismiss")) $("#dismiss").onclick = async () => { await api("dismiss", {}); pagePlay(); };
  if ($("#playevent")) $("#playevent").onclick = () => queue("event", {});
  clearTimeout(pagePlay.t);
  pagePlay.t = setTimeout(() => { if (S.route === "play" && !S.flow && document.visibilityState === "visible") pagePlay(); }, 20000);
}
function matchRow(m) {
  const res = m.outcome === "win" ? '<b class="win">WIN</b>' : m.outcome === "loss" ? '<b class="loss">LOSS</b>' : '<b class="muted">' + esc(m.outcome.toUpperCase()) + "</b>";
  const d = m.kind === "friend" ? (m.placement ? '<span class="muted">placement, friend</span>' : m.delta ? `<span class="num ${m.delta >= 0 ? "win" : "loss"}">${signed(m.delta)}</span> <span class="muted">friend</span>` : '<span class="muted">friend, not rated</span>') : m.kind === "ranked" && (m.outcome === "win" || m.outcome === "loss") ? (m.placement ? '<span class="muted">placement</span>' : `<span class="num ${m.delta >= 0 ? "win" : "loss"}">${signed(m.delta)}</span>`) : `<span class="muted">${esc(m.kind === "event" ? "tournament" : m.kind)}</span>`;
  return `<tr class="click" onclick="go('match/${m.id}')"><td>${res}</td><td>${raceChip(m.my_race)} <span class="dim">vs</span> ${raceChip(m.opp_race)} <b>${esc(m.opp_name)}</b></td><td class="muted">${esc(m.map_name)}</td><td class="num muted">${fmtDur(m.duration)}</td><td class="r">${d}</td><td class="r dim small">${ago(m.ts)}</td></tr>`;
}

/* ---------------------------------------------------------------- updates */
function updateBanner() {
  const u = S.update; if (!u || !u.available) return "";
  const notes = (u.notes || "").split("\n").filter((l) => l.trim()).slice(0, 4).map((l) => esc(l.replace(/^[-*#\s]+/, ""))).join(" · ");
  return `<div class="banner violet"><span><b>KuroLadder ${esc(u.latest)} is out</b> (you have ${esc(u.current)}).${notes ? " " + notes : ""}</span><button class="btn red" id="doupdate">Update now</button></div>`;
}
function wireUpdate() {
  const b = $("#doupdate"); if (!b) return;
  b.onclick = async () => {
    b.disabled = true; b.textContent = "Updating...";
    try {
      const want = S.update.latest; await api("update_apply", {});
      toast("Update installed. Restarting KuroLadder...");
      for (let i = 0; i < 60; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        try { const p = await fetch("/api/ping").then((r) => r.json()); if (p.version === want) { location.reload(); return; } } catch (e) { /* restarting */ }
      }
      toast("The app did not come back by itself. Close this window and start KuroLadder again.");
    } catch (e) { toast(e.message); b.disabled = false; b.textContent = "Update now"; }
  };
}

/* ---------------------------------------------------------------- match flow overlay */
async function queue(mode, opts) {
  try { const r = await api("queue", { mode, race: S.race, opts }); startFlow(r.current, true); }
  catch (e) { toast(e.message); }
}
function startFlow(c, fresh) {
  if (S.flow && S.flow.token === c.token) return;
  S.flow = { token: c.token, c, t0: Date.now(), searching: !!fresh && c.phase === "found", launched: c.phase !== "found" };
  $("#overlay").classList.add("show");
  drawFlow(); clearInterval(startFlow.i); startFlow.i = setInterval(tickFlow, 500);
}
function endFlow() { clearInterval(startFlow.i); S.flow = null; $("#overlay").classList.remove("show"); }
function vsCard(c) {
  const p = S.state.player; const o = c.card;
  const me = `<div class="side">${emblem(p.ranked ? p.league : "unranked", p.tier, 76)}<div class="name">${esc(p.name)}</div><div class="row gap6" style="justify-content:center">${raceChip(c.race)}<span class="muted">${p.ranked ? esc(p.league_name) + ", " + p.mmr + " MMR" : "Unranked"}</span></div></div>`;
  const them = `<div class="side opp">${emblem(o.league, o.tier, 76)}<div class="name">${pname(o)}${isRival(c.bot_id != null ? c.bot_id : o.id) ? ' <span class="badge rival">rival</span>' : ""}</div><div class="row gap6" style="justify-content:center">${raceChip(o.race)}<span class="muted">${o.ranked ? esc(o.league_name) + ", " + o.mmr + " MMR" : "Unranked, in placements"}</span></div>
    <div class="small muted mt8">${o.wins}–${o.losses} this act${o.h2h[0] + o.h2h[1] ? `, you are ${o.h2h[0]}–${o.h2h[1]} against them` : ""}</div>${o.style_name ? `<div class="small mt8">Known for: <b>${esc(o.style_name)}</b></div>` : ""}</div>`;
  return `<div class="vs">${me}<div class="mid">VS</div>${them}</div>`;
}
function drawFlow() {
  const f = S.flow; if (!f) return; const c = f.c; const box = $("#overlaybox");
  const label = c.mode === "test" ? "Setup test, 45 seconds" : c.mode === "ranked" ? (c.placement ? "Ranked placement" : "Ranked") : c.mode === "event" ? (c.series ? `${esc(c.series.event)}, ${esc(c.series.round)}` : "Tournament") : "Unranked";
  if (f.searching) {
    box.innerHTML = `<div class="pulse"></div><div class="stage">Searching for an opponent</div><p class="muted">${label}, ${fmtDur((Date.now() - f.t0) / 1000)}</p><button class="btn" id="cancel">Cancel</button>`;
    $("#cancel").onclick = async () => { await api("cancel", {}); endFlow(); };
    return;
  }
  const stakes = c.stakes ? `<span class="win num">+${c.stakes.win}</span> for a win, <span class="loss num">${c.stakes.loss}</span> for a loss` : c.placement ? "Placement game" : c.series && c.series.bo > 1 ? `Best of ${c.series.bo}, series ${c.series.score[0]}–${c.series.score[1]}` : "No MMR on the line";
  let stage = "Match found";
  let msg = `${esc(c.map_name)}. ${stakes}.`;
  if (c.phase === "launching") { stage = "Starting StarCraft II"; msg = esc((c.status && c.status.message) || "Opening the game") + ". This takes about half a minute."; }
  if (c.phase === "playing") { stage = "Game in progress"; msg = `${esc(c.map_name)}, ${fmtDur(c.status.game_time)}. Good luck.`; }
  box.innerHTML = `<div class="muted">${label}</div><div class="stage">${stage}</div>${vsCard(c)}<p class="muted">${msg}</p>`;
}
async function tickFlow() {
  const f = S.flow; if (!f) return;
  try {
    if (f.searching) {
      if ((Date.now() - f.t0) / 1000 >= f.c.search_s) { f.searching = false; f.foundAt = Date.now(); }
      drawFlow(); return;
    }
    if (!f.launched) {
      if (!f.foundAt) f.foundAt = Date.now();
      if (Date.now() - f.foundAt > 2600) { f.launched = true; const r = await api("launch", {}); f.c = r.current; }
      drawFlow(); return;
    }
    const r = await api("current"); const c = r.current;
    if (!c || c.token !== f.token) { endFlow(); render(); return; }
    f.c = c; drawFlow();
    if (c.phase === "review" || c.phase === "done") {
      endFlow(); S.state = null;
      if (c.result_id) go("match/" + c.result_id);
      else { if (c.mode === "test") { toast(c.test_note || c.error || "Test finished."); await api("dismiss", {}); } await refreshState(); if (c.mode === "test") render(); else { go("play"); render(); } }
    }
  } catch (e) { toast(e.message); endFlow(); try { await api("cancel", {}); } catch (_) {} S.state = null; render(); }
}

/* ---------------------------------------------------------------- ladder */
async function pageLadder() {
  const L = S.ladder;
  L.region = L.region || "";
  const d = await api(`ladder?league=${encodeURIComponent(L.league)}&q=${encodeURIComponent(L.q)}&page=${L.page}&region=${L.region}${L.around ? "&around=1" : ""}`);
  L.around = false; L.page = d.page;
  const tabs = [["", "Everyone", d.size]].concat(d.counts.friends || L.league === "friends" ? [["friends", "Friends", d.counts.friends || 0]] : []).concat(LEAGUES.map((k) => [k, LNAME[k], d.counts[k] || 0])).concat([["unranked", "Unranked", d.counts.unranked || 0]])
    .map(([k, n, c]) => `<button class="${L.league === k ? "on" : ""}" data-l="${k}">${n}<small>${c}</small></button>`).join("");
  const rows = d.rows.map((r) => `<tr class="click ${r.is_player ? "me" : ""}" onclick="go('profile/${r.id}')">
      <td class="num">${r.rank || "–"}</td><td><span class="on-dot ${r.in_game ? "game" : r.online ? "on" : ""}" title="${r.in_game ? "In a game" : r.online ? "Online" : "Offline"}"></span>${pname(r)}${r.is_player ? ' <span class="badge red">you</span>' : tagHuman(r)}</td>
      <td>${regionTag(r.region)}</td><td>${raceChip(r.race)}</td><td>${r.ranked ? leagueText(r) : `<span class="lg-unranked">Placements ${r.placements}/5</span>`}</td>
      <td class="r num"><b>${r.mmr == null ? "–" : r.mmr}</b></td><td class="r num">${r.wins}–${r.losses}</td><td class="r num muted">${pct(r.wins, r.losses)}</td>
      <td class="r num ${r.streak > 0 ? "win" : r.streak < 0 ? "loss" : "muted"}">${r.streak > 0 ? "W" + r.streak : r.streak < 0 ? "L" + -r.streak : "–"}</td></tr>`).join("");
  const pages = Math.max(1, Math.ceil(d.total / d.per));
  const note = L.league === "grandmaster" && !d.gm_open ? `<div class="empty">No Grandmasters yet. Grandmaster is the top 50 players who have reached the Masters line, so it opens when the first player gets to Masters and can hold fewer than 50 early in an act.</div>` : "";
  $("#page").innerHTML = `<h1>Ladder</h1><p class="sub">${d.size} ranked, ${d.counts.unranked || 0} still in placements. ${d.online} online, ${d.in_game} in a game. Leagues are set MMR lines, the same for everyone. Grandmaster is the top 50 players who have reached Masters, so early in an act it can hold fewer than 50. One ladder for every region. Standings refresh every 5 minutes.</p>
    <div class="row spread wrap mb"><div class="tabs" id="tabs" style="margin:0">${tabs}</div>
    <div class="row gap6"><div class="seg" id="regs">${[["", "All"], ["NA", "NA"], ["EU", "EU"], ["KR", "KR"], ["CN", "CN"]].map(([k, n]) => `<button class="${L.region === k ? "on" : ""}" data-r="${k}">${n}</button>`).join("")}</div><input type="text" id="q" placeholder="Search a name or clan" value="${esc(L.q)}" style="width:210px"><button class="btn" id="findme">Find me</button></div></div>
    <div class="panel" style="padding:6px 8px">${note || (rows ? `<table><thead><tr><th>Rank</th><th>Player</th><th>Server</th><th>Race</th><th>League</th><th class="r">MMR</th><th class="r">This act</th><th class="r">Win rate</th><th class="r">Streak</th></tr></thead><tbody>${rows}</tbody></table>` : `<div class="empty">${L.q ? "Nobody matches that search." : "Nobody here yet."}</div>`)}</div>
    <div class="pager"><button class="btn" id="prev" ${d.page <= 0 ? "disabled" : ""}>Previous</button><span class="muted num">Page ${d.page + 1} of ${pages}</span><button class="btn" id="next" ${d.page >= pages - 1 ? "disabled" : ""}>Next</button></div>`;
  $("#tabs").onclick = (e) => { const b = e.target.closest("button"); if (b) { L.league = b.dataset.l; L.page = 0; pageLadder(); } };
  $("#q").onchange = (e) => { L.q = e.target.value.trim(); L.page = 0; pageLadder(); };
  // standings move while you watch: redraw every 5 minutes, keeping your place on the page
  clearTimeout(pageLadder.timer);
  pageLadder.timer = setTimeout(() => {
    if (S.route !== "ladder" && !String(S.route || "").startsWith("ladder")) return;
    if (document.activeElement && document.activeElement.id === "q") return pageLadder.timer = setTimeout(() => pageLadder(), 60000);
    const y = window.scrollY, main = document.querySelector("main"), my = main ? main.scrollTop : 0;
    pageLadder().then(() => { window.scrollTo(0, y); if (main) main.scrollTop = my; }).catch(() => {});
  }, 300000);
  $("#regs").onclick = (e) => { const b = e.target.closest("button"); if (b) { L.region = b.dataset.r; L.page = 0; pageLadder(); } };
  $("#prev").onclick = () => { L.page--; pageLadder(); }; $("#next").onclick = () => { L.page++; pageLadder(); };
  $("#findme").onclick = () => { L.league = S.state.player.ranked ? "" : "unranked"; L.q = ""; L.around = true; pageLadder(); };
}

/* ---------------------------------------------------------------- charts */
function mmrChart(points, opts) {
  opts = opts || {};
  if (!points || points.length < 2) return `<div class="empty">${opts.empty || "The graph appears after a couple of ranked games."}</div>`;
  const W = 900, H = 260, L = 52, R = 14, T = 14, B = 26;
  let lo = Math.min(...points.map((p) => p.mmr)), hi = Math.max(...points.map((p) => p.mmr));
  const pad = Math.max(40, (hi - lo) * 0.12); lo = Math.floor((lo - pad) / 50) * 50; hi = Math.ceil((hi + pad) / 50) * 50;
  const x = (i) => L + ((W - L - R) * i) / (points.length - 1), y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  let grid = ""; const step = Math.max(50, Math.ceil((hi - lo) / 5 / 50) * 50);
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) grid += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#2a2337"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end" font-size="12" fill="#9a90ab">${v}</text>`;
  for (const [v, n] of leagueLines()) if (v > lo && v < hi) grid += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="${LCOLOR[n.toLowerCase()]}" stroke-dasharray="6 5" opacity=".7"/><text x="${W - R - 4}" y="${y(v) - 5}" text-anchor="end" font-size="12" fill="${LCOLOR[n.toLowerCase()]}">${n}</text>`;
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.mmr).toFixed(1)}`).join(" ");
  const dots = points.length > 140 ? "" : points.map((p, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(p.mmr).toFixed(1)}" r="3.4" fill="${p.win == null ? "#b79bff" : p.win ? "#54d18c" : "#ff5a76"}"><title>${p.mmr} MMR${p.delta != null ? " (" + signed(p.delta) + ")" : ""}, ${dateStr(p.ts)}</title></circle>`).join("");
  const last = points[points.length - 1];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="MMR over time">${grid}<path d="${path}" fill="none" stroke="#ff4264" stroke-width="2.2" stroke-linejoin="round"/>${dots}
    <text x="${L}" y="${H - 6}" font-size="12" fill="#6c637b">${dateStr(points[0].ts)}</text><text x="${W - R}" y="${H - 6}" text-anchor="end" font-size="12" fill="#6c637b">${dateStr(last.ts)}, ${points.length} games</text></svg>`;
}
function gameChart(g) {
  const W = 900, H = 220, L = 44, R = 12, T = 12, B = 24; const all = g.me.concat(g.opp); if (all.length < 4) return "";
  const tmax = Math.max(...all.map((p) => p[0])), smax = Math.max(40, ...all.map((p) => p[1] || 0));
  const x = (t) => L + ((W - L - R) * t) / tmax, y = (v) => T + (H - T - B) * (1 - v / smax);
  const line = (pts, col, dash) => `<path d="${pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)} ${y(p[1] || 0).toFixed(1)}`).join(" ")}" fill="none" stroke="${col}" stroke-width="2" ${dash ? 'stroke-dasharray="6 4"' : ""}/>`;
  let grid = "";
  for (let v = 0; v <= smax; v += 50) grid += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#2a2337"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" font-size="12" fill="#9a90ab">${v}</text>`;
  for (let m = 2; m * 60 < tmax; m += 2) grid += `<text x="${x(m * 60)}" y="${H - 6}" text-anchor="middle" font-size="12" fill="#6c637b">${m}:00</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Supply over time">${grid}${line(g.opp, "#9a90ab", true)}${line(g.me, "#ff4264")}</svg><div class="small muted">Supply over time. Solid red is you, dashed grey is your opponent.</div>`;
}

/* ---------------------------------------------------------------- matches + score screen */
async function pageMatches() {
  const d = await api("matches?limit=100");
  $("#page").innerHTML = `<h1>Matches</h1><p class="sub">${d.total} game${d.total === 1 ? "" : "s"} played. Every game's replay is saved with its date.</p>
    <div class="row mb"><button class="btn" id="openrep">Open the replays folder</button></div>
    <div class="panel" style="padding:6px 8px">${d.rows.length ? `<table><thead><tr><th>Result</th><th>Matchup</th><th>Map</th><th>Length</th><th class="r">MMR</th><th class="r">When</th></tr></thead><tbody>${d.rows.map(matchRow).join("")}</tbody></table>` : `<div class="empty">No games yet.</div>`}</div>`;
  $("#openrep").onclick = () => api("open_folder", { which: "replays" }).catch((e) => toast(e.message));
}
function cell(v, other, lowerBetter) {
  if (v == null) return "<td>–</td>";
  let cls = ""; if (other != null && v !== other) cls = (lowerBetter ? v < other : v > other) ? "win" : "";
  return `<td class="num ${cls}">${fmtNum(v)}</td>`;
}
async function pageMatch(id, chkOverride) {
  if (!S.learnC) S.learnC = await api("learn").catch(() => null);
  const m = await api("match?id=" + (+id)); const s = m.score || {}; const rt = s.rating || {}; const cur = S.state.current;
  const word = m.outcome === "win" ? "VICTORY" : m.outcome === "loss" ? "DEFEAT" : m.outcome === "tie" ? "TIE" : "NO RESULT";
  let ratingLine = "";
  if (m.kind === "ranked" && rt.pending) ratingLine = `<div><div class="delta">Result saved</div><div class="muted">The shared ladder could not be reached. Your MMR updates as soon as it is back.</div></div>`;
  else if (m.kind === "ranked" && (m.outcome === "win" || m.outcome === "loss")) {
    if (rt.placement && !rt.ranked) ratingLine = `<div><div class="delta">Placement ${5 - rt.placements_left} of 5</div><div class="muted">${rt.placements_left} more to get your league</div></div>`;
    else if (rt.placement && rt.ranked) ratingLine = `<div><div class="delta">Placed in ${esc(rt.league)}</div><div class="muted num">${rt.after} MMR, rank ${rt.rank}</div></div>`;
    else ratingLine = `<div><div class="delta num ${m.delta >= 0 ? "win" : "loss"}">${signed(m.delta)} MMR</div><div class="muted num">${rt.before} to ${rt.after}${rt.league ? ", " + esc(rt.league) : ""}${rt.league_before && rt.league && rt.league_before !== rt.league ? ` <b class="${m.delta >= 0 ? "win" : "loss"}">(${m.delta >= 0 ? "up" : "down"} from ${esc(rt.league_before)})</b>` : ""}</div></div>`;
  } else if (m.kind === "friend") ratingLine = !rt.rated ? `<div><div class="delta muted">Friend game, not rated</div><div class="muted">Played before you added ${esc(m.opp_name)}, so it is history only.</div></div>`
      : rt.placement ? `<div><div class="delta">Friend game, placement ${5 - rt.placements_left} of 5</div><div class="muted">${rt.ranked ? "Placed in " + esc(rt.league) + ", " + rt.after + " MMR" : rt.placements_left + " more to get your league"}</div></div>`
      : `<div><div class="delta num ${m.delta >= 0 ? "win" : "loss"}">${signed(m.delta)} MMR</div><div class="muted num">Friend game. You ${rt.before} to ${rt.after}${rt.league ? ", " + esc(rt.league) : ""}. ${esc(m.opp_name)} ${rt.friend_before} to ${rt.friend_after} on your side.</div></div>`;
  else if (m.kind === "event") ratingLine = `<div><div class="delta">${esc((s.series && s.series.event) || "Tournament")}</div><div class="muted">${s.series ? esc(s.series.round) : ""}${s.event ? `. You finished: <b>${esc(s.event.place)}</b>` : ""}</div></div>`;
  else if (m.kind === "unranked") ratingLine = `<div><div class="delta muted">Unranked</div><div class="muted">No MMR change</div></div>`;
  const oi = s.opp_info || {};
  const why = m.outcome === "void" ? esc(m.reason) : oi.ragequit ? `${esc(m.opp_name)} rage quit at ${fmtDur(m.duration)}.` : oi.left ? `${esc(m.opp_name)} left the game.` : m.reason === "left the game" ? "You left the game." : "";
  let rows = "";
  const pts = (s.checkpoints || []).concat(s.final ? [Object.assign({ end: true }, s.final)] : []);
  for (const c of pts) {
    const a = c.me || {}, b = c.opp || {}; const ref = !c.end && s.ref && s.ref.rows ? s.ref.rows[String(c.t)] : null;
    rows += `<tr class="t"><td class="time num" rowspan="${ref ? 3 : 2}">${c.end ? "End<br><span class='small muted'>" + fmtDur(c.t) + "</span>" : fmtDur(c.t)}</td><td class="nm"><b>${esc(s.me.name)}</b></td>${cell(a.sup, b.sup)}${cell(a.wrk, b.wrk)}${cell(a.inc, b.inc)}${cell(a.unsp, b.unsp, true)}${cell(a.army, b.army)}${cell(a.lost, b.lost, true)}</tr>
      <tr class="opp"><td class="nm">${esc(s.opp.name)}</td>${cell(b.sup)}${cell(b.wrk)}${cell(b.inc)}${cell(b.unsp)}${cell(b.army)}${cell(b.lost)}</tr>`;
    if (ref) rows += `<tr class="ref"><td class="nm">${esc(s.ref.label)}</td><td class="num">${fmtNum(ref.sup)}</td><td class="num">${fmtNum(ref.wrk)}</td><td>–</td><td class="num">${fmtNum(ref.unsp)}</td><td>–</td><td>–</td></tr>`;
  }
  const table = rows ? `<table class="score"><thead><tr><th>Time</th><th></th><th>Supply</th><th>Workers</th><th>Income</th><th>Unspent</th><th>Army value</th><th>Army lost</th></tr></thead><tbody>${rows}</tbody></table>` : `<div class="empty">No numbers were recorded for this game.</div>`;
  const ex = s.extras || {}; const me = s.me || {}, op = s.opp || {};
  const tile = (v, k) => (v == null ? "" : `<div class="tile"><div class="v num">${v}</div><div class="k">${k}</div></div>`);
  const tiles = tile(me.apm, "your APM") + tile(op.apm, "their APM") + tile(me.supply_block_s != null ? fmtDur(me.supply_block_s) : null, "supply blocked") + tile(fmtNum(me.avg_unspent), "average unspent")
    + tile(ex.idle_production_s != null ? fmtDur(ex.idle_production_s) : null, "idle production") + tile(ex.mule_energy_banked_pct != null ? ex.mule_energy_banked_pct + "%" : null, "time with a MULE banked")
    + tile(ex.inject_uptime_pct != null ? ex.inject_uptime_pct + "%" : null, "inject uptime") + tile(ex.chrono_energy_banked_pct != null ? ex.chrono_energy_banked_pct + "%" : null, "time with 2 chronos banked")
    + tile(fmtNum(me.peak_army), "your biggest army") + tile(fmtNum(op.peak_army), "their biggest army");
  const fights = (s.fights || []).map((f) => { const tot = Math.max(1, f.lost + f.killed);
    return `<div class="fight"><span class="num">${fmtDur(f.t)}</span><div><div class="fightbar"><i style="width:${(100 * f.killed) / tot}%;background:var(--win)"></i><i style="width:${(100 * f.lost) / tot}%;background:var(--loss)"></i></div><div class="small muted">you killed ${fmtNum(f.killed)}, lost ${fmtNum(f.lost)}</div></div><b class="${f.verdict === "won" ? "win" : f.verdict === "lost" ? "loss" : "muted"}">${f.verdict}</b></div>`; }).join("");
  const blocks = (me.supply_blocks || []).slice(0, 8).map((b) => `${fmtDur(b[0])} (${b[1]}s)`).join(", ");
  const build = (b) => (b && b.length ? `<div class="build">${b.map((x) => `<span class="num muted">${fmtDur(x[0])}</span><span class="num dim">${x[2]}</span><span class="${x[3]}">${esc(x[1].replace(/([a-z])([A-Z])/g, "$1 $2"))}</span>`).join("")}</div>` : `<div class="empty">No build order recorded.</div>`);
  const reviewNote = cur && cur.phase === "review" && cur.result_id === m.id ? `<div class="banner violet"><span>StarCraft II is still open on this game so you can look around. It closes when you start the next one.</span><button class="btn" id="closesc2">Close it now</button></div>` : "";
  $("#page").innerHTML = `${reviewNote}<div class="result"><div class="word ${m.outcome}">${word}</div>${ratingLine}
      <div style="margin-left:auto" class="right"><div>${raceChip(m.my_race)} <span class="dim">vs</span> ${raceChip(m.opp_race)} <span class="link" onclick="go('${m.kind === "friend" ? "friends" : "profile/" + m.opp_id}')">${esc(m.opp_name)}</span>${isRival(m.opp_id) ? ' <span class="badge rival">rival</span>' : ""}</div><div class="muted small">${esc(m.map_name)}, ${fmtDur(m.duration)}, ${dateStr(m.ts)}</div></div></div>
    ${why ? `<p class="muted">${why}</p>` : ""}
    ${earnedPanel(rt.progress, await catalog())}
    <div class="row mb wrap"><button class="btn red" id="again">Next match</button><button class="btn" id="showrep" ${m.has_replay ? "" : "disabled"}>Show the replay file</button><button class="btn ghost" id="tg">${S.showGraph ? "Hide" : "Show"} supply graph</button>${oi.style_name ? `<span class="muted small">Opponent's style: <b>${esc(oi.style_name)}</b>${oi.cheese ? ", opened with " + esc(oi.cheese.replace("_", " ")) : ""}</span>` : ""}</div>
    <div class="panel mb" style="overflow-x:auto">${table}${S.showGraph && s.graph ? `<div class="mt">${gameChart(s.graph)}</div>` : ""}</div>
    <div class="tiles mb">${tiles}</div>
    ${buildCheckPanel(m, chkOverride !== undefined ? chkOverride : m.build_check)}
    <div class="grid g3">
      <div class="panel"><h2>Fights</h2>${fights || `<div class="empty">No big fights.</div>`}${blocks ? `<h3 class="mt">Supply blocks</h3><div class="small muted">${blocks}</div>` : ""}</div>
      <div class="panel"><h2>Your build</h2>${build(me.build)}</div>
      <div class="panel"><h2>${esc(op.name || "Opponent")}'s build</h2>${build(op.build)}</div>
    </div>`;
  $("#again").onclick = () => { go("play"); };
  if (!maybeTrophy(m, s.event)) maybePromotion(m, rt);
  $("#showrep").onclick = () => api("show_replay", { id: m.id }).catch((e) => toast(e.message));
  $("#tg").onclick = () => { S.showGraph = !S.showGraph; pageMatch(id, chkOverride); };
  if ($("#bcsel")) $("#bcsel").onchange = async (e) => {
    const v = e.target.value; if (!v) return pageMatch(id, null);
    try { pageMatch(id, await api(`build_check?id=${m.id}&build=${encodeURIComponent(v)}`)); } catch (err) { toast(err.message); } };
  if ($("#closesc2")) $("#closesc2").onclick = async () => { await api("close_sc2", {}); S.state = null; await refreshState(); pageMatch(id); };
}

/* ---------------------------------------------------------------- living world: news, inbox, rivals, stories, recap */
const isRival = (id) => !!(S.state && (S.state.rivals || []).some((r) => r.id === id));
const newsLine = (n) => `<div class="it">${n.ids && n.ids[0] != null ? `<span class="link" onclick="go('profile/${n.ids[0]}')">${esc(n.text)}</span>` : `<span>${esc(n.text)}</span>`}<span class="t">${ago(n.ts)}</span></div>`;
function newsPanel(news) {
  if (!news || !news.length) return "";
  return `<div class="panel feed"><h2>Ladder news</h2>${news.slice(0, 6).map(newsLine).join("")}</div>`;
}
async function pageInbox() {
  const d = await api("inbox");
  if (S.state) { S.state.inbox_unread = 0; drawRail(); }
  const items = d.items.length ? d.items.map(newsLine).join("") : `<div class="empty">Nothing yet. Your rivals passing you, friends going up a league, tournament wins and the end of the act show up here.</div>`;
  const news = (await api("news?limit=30")).items;
  $("#page").innerHTML = `<h1>Inbox</h1><p class="sub">What happened on the ladder that has to do with you.</p>
    <div class="grid g2"><div class="panel feed"><h2>For you</h2>${items}</div><div class="panel feed"><h2>Ladder news</h2>${news.length ? news.map(newsLine).join("") : '<div class="empty">No news yet. Give the ladder a few minutes.</div>'}</div></div>`;
}
function storyPanel(p) {
  if (p.is_player) {
    const rv = p.rivals || [];
    return `<div class="panel"><h2>Your rivals</h2>${rv.length ? rv.map((r) => `<div class="row spread"><span>${raceChip(r.race)} <span class="link" onclick="go('profile/${r.id}')">${esc(r.name)}</span></span><span class="num ${r.wins > r.losses ? "win" : r.wins < r.losses ? "loss" : "muted"}">${r.wins}–${r.losses}</span></div>`).join("")
      : '<p class="muted" style="margin:0">Play the same opponent a few times and they become your rival. You hear about it when they pass you on the ladder.</p>'}</div>`;
  }
  const lines = p.story || [], rv = p.rivalry;
  if (!lines.length && !(rv && rv.wins + rv.losses)) return "";
  const head = rv && rv.wins + rv.losses ? `<p style="margin:0 0 8px">${rv.rival ? "Your rival. " : ""}You are <b class="num">${rv.wins}–${rv.losses}</b> against ${esc(p.name)}.</p>` : "";
  return `<div class="panel"><h2>Lately</h2>${head}${lines.map((l) => `<div class="small muted">${esc(l)}</div>`).join("")}</div>`;
}
const LEAGUE_UP = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"];
const labelKey = (label) => { const t = String(label || ""); return t.startsWith("(GM)") || t === "Grandmaster" ? "grandmaster" : t.split(" ")[0].toLowerCase(); };
// A promotion gets its own moment, once, right after the game that earned it.
function maybePromotion(m, rt) {
  if (!rt || !rt.league) return;
  const placed = rt.placement && rt.ranked;
  const from = labelKey(rt.league_before), to = labelKey(rt.league);
  const up = placed || (rt.league_before && LEAGUE_UP.indexOf(to) > LEAGUE_UP.indexOf(from));
  const key = "kl_promo_" + m.id;
  if (!up || Date.now() / 1000 - m.ts > 900 || localStorage.getItem(key)) return;
  localStorage.setItem(key, "1");
  const tier = (String(rt.league).match(/(\d)$/) || [])[1] || 1;
  $("#modalbox").innerHTML = `<div class="promo"><div class="promo-em">${emblem(to, +tier, 150)}</div>
    <div class="promo-word">${placed ? "Placed" : "Promoted"}</div><div class="promo-league lg-${esc(to)}">${esc(rt.league)}</div>
    <p class="muted">${placed ? `Your placements are done. ${rt.after} MMR, rank ${rt.rank}.` : `Up from ${esc(rt.league_before)}. ${rt.after} MMR, rank ${rt.rank}.`}</p>
    <button class="btn red" id="promook">Nice</button></div>`;
  $("#modal").classList.add("show");
  $("#promook").onclick = () => $("#modal").classList.remove("show");
}
// A trophy gets a reveal, once, right after the game that won it.
function maybeTrophy(m, e) {
  if (!e || !e.place || !e.kind) return false;
  const key = "kl_trophy_" + m.id;
  if (Date.now() / 1000 - m.ts > 900 || localStorage.getItem(key)) return false;
  localStorage.setItem(key, "1");
  const champ = e.place === "Champion";
  $("#modalbox").innerHTML = `<div class="promo trophy-reveal"><div class="shine"></div><div class="promo-em">${trophyArt(e.kind, e.place, 170)}</div>
    <div class="promo-word">${champ ? "Champion" : "Trophy earned"}</div><div class="promo-league">${esc(e.name)}</div>
    <p class="muted">${champ ? (e.kind === "kwc" ? "You are the Kuro World Cup champion. The trophy is on your shelf." : "You won it. The trophy is on your shelf.") : `You finished ${esc(e.place)}. It is on your trophy shelf.`}</p>
    <div class="row" style="justify-content:center;gap:10px"><button class="btn red" id="trook">Nice</button><button class="btn" id="troshelf">See my shelf</button></div></div>`;
  $("#modal").classList.add("show");
  $("#trook").onclick = () => $("#modal").classList.remove("show");
  $("#troshelf").onclick = () => { $("#modal").classList.remove("show"); go("profile/0"); };
  return true;
}
// The trophy shelf on a profile: the best trophies first, with how many and (on your own) when.
function trophyShelf(p) {
  const tro = p.trophies || {};
  if (!Object.keys(tro).length) return p.is_player ? `<div class="panel mb shelf"><h2>Trophy shelf</h2><div class="empty">Empty for now. Every tournament you finish in the top 16 puts a trophy here.</div></div>` : "";
  const items = Object.entries(tro).map(([k, v]) => { const [kind, place] = k.split(":"); return [kind, place, v]; })
    .sort((x, y) => TROPHY_ORDER.indexOf(x[0]) - TROPHY_ORDER.indexOf(y[0]) || PLACE_ORDER.indexOf(x[1]) - PLACE_ORDER.indexOf(y[1]));
  const last = (p.trophy_log || []).slice(0, 5).map((t) => `<div class="row spread small"><span>${esc(t.name)}: <b>${esc(t.place)}</b></span><span class="dim">${dateStr(t.ts)}</span></div>`).join("");
  return `<div class="panel mb shelf"><h2>Trophy shelf</h2><div class="shelfrow">${items.map(([kind, place, v]) => `<div class="cab" title="${esc(TROPHY_KIND[kind] || kind)}: ${esc(place)}">${trophyArt(kind, place, 72)}<b>${esc(TROPHY_KIND[kind] || kind)}</b><span class="muted small">${esc(place)}${v > 1 ? " ×" + v : ""}</span></div>`).join("")}</div>
    ${last ? `<h3 class="mt">Latest</h3>${last}` : ""}</div>`;
}
// The act that just ended, once, the first time the app opens in the new act.
// Once per act, the first time you open the app as a pro: a moment for making the Pro League.
function maybeTurnedPro() {
  const st = S.state; if (!st || !st.player || !st.player.pro || $("#modal").classList.contains("show")) return;
  const key = "kl_pro_" + ((st.season && st.season.key) || "");
  if (localStorage.getItem(key)) return;
  localStorage.setItem(key, "1");
  $("#modalbox").innerHTML = `<div class="promo trophy-reveal"><div class="shine"></div><div class="promo-em">${PRO_MARK.replace('width="15" height="15"', 'width="150" height="150"')}</div>
    <div class="promo-word">You are a pro</div><div class="promo-league">Pro League, tier 1</div>
    <p class="muted">Your bracket opens every Saturday at 20:00. Stay out of the bottom 4 this act to keep your spot, and be a pro in an episode's last act to play the Kuro World Cup.</p>
    <div class="row" style="justify-content:center;gap:10px"><button class="btn red" id="prook">Let's go</button><button class="btn" id="proevents">Tournaments</button></div></div>`;
  $("#modal").classList.add("show");
  $("#prook").onclick = () => $("#modal").classList.remove("show");
  $("#proevents").onclick = () => { $("#modal").classList.remove("show"); go("events"); };
}
function showRecap(r) {
  S.recapShown = true;
  if ($("#modal").classList.contains("show")) return;
  const races = r.races.map((x) => `<tr><td>${raceChip(x.race)} ${esc(cap(x.race))}</td><td class="r num">${x.wins}–${x.games - x.wins}</td><td class="r num">${x.peak || "–"}</td><td>${x.league ? `<span class="lg-${esc(x.league_key)}">${esc(x.league)}</span>` : '<span class="muted">Unranked</span>'}</td></tr>`).join("");
  $("#modalbox").innerHTML = `<h2>${esc(r.name ? r.name.split(" (")[0] : "Last act")} is over</h2>
    <p class="muted">${r.games} rated games, ${r.wins} wins and ${r.losses} losses.${r.final ? ` You finished ${esc(r.final)}${r.rank ? ", rank " + r.rank : ""}.` : ""}</p>
    <table><thead><tr><th>Race</th><th class="r">W–L</th><th class="r">Best MMR</th><th>Best league</th></tr></thead><tbody>${races}</tbody></table>
    <div class="tiles mt">${r.best_streak ? `<div class="tile"><div class="v num">W${r.best_streak}</div><div class="k">best streak</div></div>` : ""}
      ${r.best_win ? `<div class="tile"><div class="v num">${r.best_win.mmr}</div><div class="k">best win, ${esc(r.best_win.name)}</div></div>` : ""}
      ${r.rival ? `<div class="tile"><div class="v num">${r.rival.w}–${r.rival.l}</div><div class="k">vs ${esc(r.rival.name)}</div></div>` : ""}</div>
    <div class="row mt"><button class="btn red" id="recapok">On to the new act</button></div>`;
  $("#modal").classList.add("show");
  $("#recapok").onclick = async () => { $("#modal").classList.remove("show"); S.state.recap = null; try { await api("recap_done", {}); } catch (e) { /* shown again next time */ } };
}

/* ---------------------------------------------------------------- stats */
async function pageStats() {
  const d = await api("stats"); const a = d.all, r = d.recent;
  if (!a.games) { $("#page").innerHTML = `<h1>Stats</h1><div class="panel"><div class="empty">Your stats and MMR graph show up here once you have played.</div></div>`; return; }
  const row = (label, k, f) => `<tr><td>${label}</td><td class="r num"><b>${f(r[k])}</b></td><td class="r num">${f(d.season[k])}</td><td class="r num muted">${f(a[k])}</td></tr>`;
  const n1 = (v) => (v == null ? "–" : (Math.round(v * 10) / 10).toLocaleString("en-US")), tm = (v) => (v == null ? "–" : fmtDur(v));
  const avg = `<table><thead><tr><th></th><th class="r">Last 20 games</th><th class="r">This act</th><th class="r">All time</th></tr></thead><tbody>
    ${row("Games", "games", n1)}${row("Win rate", "winrate", (v) => (v == null ? "–" : v + "%"))}${row("APM", "apm", n1)}${row("Workers at 6:00", "wrk6", n1)}${row("Supply at 8:00", "sup8", n1)}
    ${row("Average unspent", "unspent", n1)}${row("Supply blocked per game", "block_s", tm)}${row("Idle production per game", "idle_s", tm)}${row("Biggest army (value)", "peak_army", n1)}
    ${row("Army killed for each 1 lost", "trade", n1)}${row("Game length", "avg_len", tm)}</tbody></table>`;
  const split = (obj, labelFn) => `<table><thead><tr><th></th><th class="r">Games</th><th class="r">W–L</th><th class="r">Win rate</th></tr></thead><tbody>${Object.entries(obj).map(([k, v]) => `<tr><td>${labelFn(k)}</td><td class="r num">${v.games || 0}</td><td class="r num">${v.games ? v.wins + "–" + v.losses : "–"}</td><td class="r num">${v.games ? v.winrate + "%" : "–"}</td></tr>`).join("")}</tbody></table>`;
  const seasons = d.seasons.length ? `<table><thead><tr><th>Act</th><th>Finished</th><th class="r">MMR</th><th class="r">Rank</th><th class="r">W–L</th></tr></thead><tbody>${d.seasons.map((s) => `<tr><td>${esc(s.name)}</td><td>${s.league ? esc(s.league) : '<span class="muted">Unranked</span>'}</td><td class="r num">${s.mmr || "–"}</td><td class="r num">${s.rank || "–"}</td><td class="r num">${s.wins != null ? s.wins + "–" + s.losses : "–"}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">Finished seasons are listed here.</div>`;
  const tro = troBadges(d.trophies);
  $("#page").innerHTML = `<h1>Stats</h1><p class="sub">Peak ${d.peak || "–"} MMR. Best win streak ${d.best_streak}, worst losing streak ${d.worst_streak}.</p>
    <div class="panel mb"><h2>MMR over time</h2>${mmrChart(d.graph.filter((g) => !g.placement))}</div>
    <div class="grid g2"><div class="panel"><h2>Averages</h2>${avg}</div>
      <div class="grid" style="align-content:start"><div class="panel"><h2>By opponent race</h2>${split(d.by_race, (k) => raceChip(k) + " " + cap(k))}</div>
      <div class="panel"><h2>By map</h2>${split(d.by_map, esc)}</div></div></div>
    <div class="grid g2e mt"><div class="panel"><h2>By game length</h2>${split(Object.fromEntries(d.length_buckets.map((b) => [b.label, b])), esc)}</div>
      <div class="panel"><h2>Past acts</h2>${seasons}${tro ? `<h3 class="mt">Trophies</h3><div class="row wrap" style="gap:14px">${tro}</div>` : ""}</div></div>`;
}

/* ---------------------------------------------------------------- profile (same page for bots and you) */
async function pageProfile(id, page) {
  const p = await api(`profile?id=${+id || 0}&page=${page || 0}`);
  setTimeout(() => sc2FriendBar(id), 0);
  const cat = await catalog(), wears = titleOf(cat, p.progress);
  const picTools = p.is_player && p.progress ? `<div class="row gap6 mt8"><button class="btn" id="picbtn">${p.avatar_url ? "Change picture" : "Add a picture"}</button>${p.avatar_url ? '<button class="btn ghost" id="picdel">Remove</button>' : ""}<input type="file" id="picfile" accept="image/png,image/jpeg,image/webp,image/gif" hidden></div>` : "";
  const rec = (o) => Object.entries(o || {}).map(([k, v]) => `<tr><td>${k.length === 1 ? raceChip({ T: "terran", Z: "zerg", P: "protoss" }[k]) + " vs " + { T: "Terran", Z: "Zerg", P: "Protoss" }[k] : esc(k)}</td><td class="r num">${v[0]}–${v[1]}</td><td class="r num">${pct(v[0], v[1])}</td></tr>`).join("") || `<tr><td class="muted">No games yet</td></tr>`;
  const hist = p.history.map((h) => `<tr class="click" onclick="${h.match_id ? `go('match/${h.match_id}')` : `go('profile/${h.opp_id}')`}"><td>${h.won ? '<b class="win">WIN</b>' : '<b class="loss">LOSS</b>'}</td><td>${raceChip(h.my_race)} <span class="dim">vs</span> ${raceChip(h.opp_race)} <b>${esc(h.opp)}</b>${h.opp_id === 0 && !p.is_player ? ' <span class="badge red">you</span>' : ""}</td><td class="muted">${esc(h.map)}</td><td class="num muted">${fmtDur(h.dur)}</td><td>${h.note ? `<span class="badge">${esc(h.note)}</span>` : ""}</td><td class="r num ${h.delta > 0 ? "win" : h.delta < 0 ? "loss" : "muted"}">${h.delta == null || !p.ranked ? "–" : signed(h.delta)}</td><td class="r dim small">${ago(h.ts)}</td></tr>`).join("");
  const pages = Math.max(1, Math.ceil(p.history_total / 25));
  const status = p.is_player ? "" : p.retired ? '<span class="badge">left the ladder</span>' : p.live ? `<span class="badge red">in a game vs ${esc(p.live.opp)}, ${fmtDur(p.live.elapsed)}</span>` : p.online ? '<span class="badge" style="color:var(--win);border-color:var(--win)">online</span>' : '<span class="badge">offline</span>';
  const scout = p.is_player ? (p.code ? `<div class="panel"><h2>Your friend code</h2><p class="num" style="font-size:26px;letter-spacing:4px;color:var(--violet2);margin:0 0 6px">${esc(p.code)}</p><p class="muted small" style="margin:0">Give this to a friend. When either of you adds the other's code on the Friends page, you both show up for each other.</p></div>` : "")
    : p.human ? `<div class="panel"><h2>${p.friend ? "Your friend" : "A real player"}</h2><p class="muted" style="margin:0">${esc(p.name)} plays on the shared ladder like you do. Their rank moves with their own games against the same bots.${p.friend ? "" : " Swap friend codes to see what they are doing from your Play page."}</p></div>`
    : `<div class="panel"><h2>Scouting report</h2>${p.met ? `<p style="margin:0 0 8px"><b>${esc(p.style_name)}.</b> ${esc(p.style_blurb)}</p><p class="muted small" style="margin:0">${esc(p.manner)}. ${esc(p.quits)}. Favourite map: ${esc(p.fav_map)}.</p>` : `<p class="muted" style="margin:0">You have not played ${esc(p.name)} yet. Their playstyle shows up here after your first game against them.</p>`}
      ${p.h2h_wins + p.h2h_losses ? `<h3 class="mt">You against them: ${p.h2h_wins}–${p.h2h_losses}</h3>${p.h2h.slice(0, 6).map((m) => `<div class="row spread small"><span class="link" onclick="go('match/${m.id}')">${m.outcome === "win" ? '<b class="win">WIN</b>' : m.outcome === "loss" ? '<b class="loss">LOSS</b>' : esc(m.outcome)} on ${esc(m.map_name)}</span><span class="dim">${ago(m.ts)}</span></div>`).join("")}` : ""}
      ${p.retired ? "" : `<button class="btn mt" id="challenge">Play an unranked game against them</button>`}</div>`;
  $("#page").innerHTML = `<div class="row wrap" style="gap:22px;margin-bottom:22px">${face(p, 96)}${emblem(p.league, p.tier, 96)}
      <div><h1>${pname(p)}${p.is_player ? "" : tagHuman(p)}${p.rivalry && p.rivalry.rival ? ' <span class="badge rival">rival</span>' : ""}</h1>${wears ? `<div class="ptitle">${proTitle(p.progress.title) ? PRO_MARK + " " : ""}${esc(wears)}</div>` : ""}<div class="row gap6 wrap">${regionTag(p.region)}${raceChip(p.race)}<b class="lg-${p.league}">${esc(p.league_name)}</b>${p.ranked ? `<span class="muted num">${p.mmr} MMR, rank ${p.rank} of ${p.total}</span>` : `<span class="muted">placement ${p.placements} of 5</span>`}${status}</div>
      <div class="muted small mt8">${esc(p.background || "")}${p.activity ? ". " + esc(p.activity) : ""}${p.arc === "rising" ? ". On the rise lately" : p.arc === "falling" ? ". Has been slipping lately" : ""}${p.country ? ". " + esc(p.country) : ""}</div>${picTools}</div></div>
    <div class="tiles mb">${p.progress ? `<div class="tile"><div class="v num">${p.progress.account.level}</div><div class="k">account level</div></div>` : ""}<div class="tile"><div class="v num">${p.wins}–${p.losses}</div><div class="k">this act</div></div><div class="tile"><div class="v num">${pct(p.wins, p.losses)}</div><div class="k">act win rate</div></div>
      <div class="tile"><div class="v num">${p.career_wins}–${p.career_losses}</div><div class="k">all time</div></div><div class="tile"><div class="v num">${p.peak || "–"}</div><div class="k">peak MMR</div></div>
      <div class="tile"><div class="v num ${p.streak > 0 ? "win" : p.streak < 0 ? "loss" : ""}">${p.streak > 0 ? "W" + p.streak : p.streak < 0 ? "L" + -p.streak : "–"}</div><div class="k">streak</div></div></div>
    ${trophyShelf(p)}${racesPanel(p)}${progressPanels(p, cat, p.is_player)}
    <div class="grid g2"><div class="panel"><h2>MMR over time${p.is_player && p.races && p.races.length ? ` <span class="muted small">${esc(cap(p.race))}</span>` : ""}</h2>${mmrChart(p.graph, { empty: p.ranked ? "Not enough games yet." : "Hidden until placements are finished." })}</div>
      <div class="grid" style="align-content:start">${storyPanel(p)}${scout}<div class="panel"><h2>Records</h2><table><tbody>${rec(p.vs)}${rec(p.maps)}</tbody></table></div></div></div>
    <div class="panel mt" style="padding:14px 8px 6px"><h2 style="padding:0 12px">Match history <span class="muted small">${p.history_total} games</span></h2>${hist ? `<table><thead><tr><th>Result</th><th>Matchup</th><th>Map</th><th>Length</th><th></th><th class="r">MMR</th><th class="r">When</th></tr></thead><tbody>${hist}</tbody></table>` : `<div class="empty">No games played yet.</div>`}</div>
    <div class="pager"><button class="btn" id="prev" ${p.page <= 0 ? "disabled" : ""}>Newer</button><span class="muted num">Page ${p.page + 1} of ${pages}</span><button class="btn" id="next" ${p.page >= pages - 1 ? "disabled" : ""}>Older</button></div>`;
  $("#prev").onclick = () => pageProfile(id, p.page - 1); $("#next").onclick = () => pageProfile(id, p.page + 1);
  if ($("#challenge")) $("#challenge").onclick = () => queue("unranked", { bot_id: p.id });
  if ($("#titlesel")) $("#titlesel").onchange = async (e) => { try { await api("title", { id: e.target.value }); toast(e.target.value ? "Title set." : "Title removed."); pageProfile(id, p.page); } catch (err) { toast(err.message); } };
  if ($("#picbtn")) { $("#picbtn").onclick = () => $("#picfile").click();
    $("#picfile").onchange = async (e) => { const f = e.target.files[0]; if (!f) return;
      try { const pic = await readPicture(f); await api("avatar", pic); toast("Picture saved."); pageProfile(id, p.page); } catch (err) { toast(err.message); } }; }
  if ($("#picdel")) $("#picdel").onclick = async () => { try { await api("avatar", { clear: true }); toast("Picture removed."); pageProfile(id, p.page); } catch (err) { toast(err.message); } };
}

/* ---------------------------------------------------------------- friends */
async function pageFriends() {
  const d = await api("friends");
  const sh = (S.state && S.state.shared) || {};
  const nf = sh.on && sh.registered ? await sharedFriends() : null;
  const sharedBox = nf ? `<div class="grid g2 mb"><div class="panel"><div class="row spread"><h2>Shared ladder friends</h2><span class="muted small">${nf.friends.filter((f) => f.online).length} online</span></div>
        ${nf.friends.length ? `<div class="feed">${nf.friends.map((f) => friendLine(f, `<button class="btn ghost" style="padding:2px 8px;font-size:12px;margin-left:8px" data-unf="${esc(f.code)}">Remove</button>`)).join("")}</div>` : `<div class="empty">No friends added yet.</div>`}</div>
      <div class="panel"><h2>Add by friend code</h2><p class="muted small" style="margin:0 0 10px">Your code: <b class="num" style="font-size:20px;letter-spacing:3px;color:var(--violet2)">${esc(nf.code || "")}</b> <button class="btn ghost" id="copycode" style="padding:2px 8px;font-size:12px">Copy</button></p>
        <label class="field">A friend's code<input type="text" id="ncode" maxlength="8" placeholder="e.g. 7KQ2MX" style="text-transform:uppercase;letter-spacing:3px;width:170px"></label>
        <button class="btn red" id="nadd">Add friend</button>
        <p class="small muted mt8">You are both on the same ladder against the same bots. Adding a code makes you friends both ways: you each see the other's rank, whether they are online, who they are playing, and their profile and match history.</p></div></div>`
    : sh.on ? "" : `<div class="banner violet mb"><span>Want to see your friends' ranks and games live, on one ladder you all share? Turn on the <b>shared ladder</b> in Settings.</span><button class="btn" onclick="go('settings')">Open settings</button></div>`;
  const rows = d.friends.map((f) => `<tr><td>${emblem(f.league_key, f.tier, 30)}</td><td><b>${esc(f.name)}</b></td><td class="lg-${f.league_key}">${esc(f.league)}</td><td class="r num"><b>${f.rating}</b> <button class="btn ghost" style="padding:2px 8px;font-size:12px" data-mmr="${f.id}">set</button></td>
      <td class="r num">${f.wins}–${f.losses}</td><td class="r num muted">${pct(f.wins, f.losses)}</td><td class="r dim small">${f.last_ts ? ago(f.last_ts) : "no games yet"}</td><td class="r"><button class="btn ghost" data-rm="${f.id}">Remove</button></td></tr>`).join("");
  const games = d.games.length ? `<table><tbody>${d.games.map(matchRow).join("")}</tbody></table>` : `<div class="empty">No friend games found yet.</div>`;
  const scan = d.scan && d.scan.ts ? `Last looked ${ago(d.scan.ts)}: ${d.scan.replays} replays in your StarCraft II folder${d.scan.left ? `, ${d.scan.left} still to go through` : ""}.` : "";
  if (sh.on) {
    $("#page").innerHTML = `<h1>Friends</h1>${sharedBox || `<div class="panel"><p class="muted" style="margin:0">Finish joining the shared ladder to get your friend code.</p></div>`}
      <div class="grid g2"><div class="panel"><h2>Ranked games against a friend</h2>
          <p class="muted" style="margin:0 0 8px">Play a normal 1v1 custom game against a friend in StarCraft II (Battle.net, skins and all). StarCraft II saves the replay for both of you. Each of your apps finds it and reports it, and once both have, the shared ladder rates it for both players like any ranked game.</p>
          <p class="muted small" style="margin:0">You must be friends here (friend codes), and both of you need KuroLadder open at some point within two days of the game. If you disagree about who won, the game is not counted.</p>
          ${(d.waiting || []).length ? `<h3 class="mt">Waiting for your friend's app</h3>${d.waiting.map((w) => `<div class="row spread small"><span>vs <b>${esc(w.opp)}</b> on ${esc(w.map)}</span><span class="dim">${ago(w.ts)}</span></div>`).join("")}` : ""}
          <div class="row mt"><button class="btn" id="fscan">Look for new replays now</button></div>
          ${d.folder_found ? "" : `<p class="loss small mt8">Your StarCraft II replay folder was not found on this PC, so friend games can't be picked up here.</p>`}</div>
        <div class="panel" style="padding:14px 8px 6px"><h2 style="padding:0 12px">Friend games</h2>${d.games.length ? `<table><tbody>${d.games.map(matchRow).join("")}</tbody></table>` : `<div class="empty">No friend games yet.</div>`}</div></div>`;
    if ($("#fscan")) $("#fscan").onclick = async () => { try { await api("friend_scan", {}); toast("Looked through your replays."); } catch (e) { toast(e.message); } pageFriends(); };
    if ($("#nadd")) {
      $("#nadd").onclick = async () => { try { $("#nadd").disabled = true; await api("net_friend", { code: $("#ncode").value }); toast("Friend added."); S.state = null; } catch (e) { toast(e.message); } pageFriends(); };
      $("#copycode").onclick = async () => { try { await navigator.clipboard.writeText(nf.code); toast("Code copied."); } catch (e) { toast("Your code is " + nf.code); } };
      document.querySelectorAll("[data-unf]").forEach((b) => { b.onclick = async (e) => { e.stopPropagation(); if (confirm("Remove this friend? You are removed from each other's lists.")) { try { await api("net_friend", { code: b.dataset.unf, remove: true }); } catch (er) { toast(er.message); } S.state = null; pageFriends(); } }; });
    }
    return;
  }
  $("#page").innerHTML = `<h1>Friends</h1>${sharedBox}<p class="sub">Play your friends in normal StarCraft II (a Battle.net custom game works, skins and all). StarCraft II saves the replay by itself, and KuroLadder picks it up within a minute. Friend games are ranked: they move your ladder MMR and league exactly like a ladder game.</p>
    ${d.folder_found ? "" : `<div class="banner">Your StarCraft II replay folder was not found, so friend games can't be picked up on this PC.</div>`}
    <div class="grid g2"><div class="panel" style="padding:14px 8px 6px"><div class="row spread" style="padding:0 12px"><h2>Your friends</h2><span class="muted small">You: <b class="lg-${d.my_league_key}">${d.my_rating == null ? "Unranked" : d.my_rating + " MMR"}</b></span></div>
        ${rows ? `<table><thead><tr><th></th><th>Name</th><th>League</th><th class="r">Their MMR</th><th class="r">You vs them</th><th class="r">Win rate</th><th class="r">Last game</th><th></th></tr></thead><tbody>${rows}</tbody></table>` : `<div class="empty">Add a friend to start. Past replays against them count too.</div>`}</div>
      <div class="panel"><h2>Add a friend</h2>
        <label class="field">Their StarCraft II name, exactly as it shows in game<input type="text" id="fname" maxlength="24" placeholder="Nightheart"></label>
        <label class="field">Their KuroLadder MMR, if they have told you<input type="number" id="fmmr" min="800" max="7500" step="10" placeholder="e.g. 2950" style="width:150px"></label>
        <label class="field">Otherwise, roughly what league are they?<select id="fleague">${[["unsure", "About my level"], ["bronze", "Bronze"], ["silver", "Silver"], ["gold", "Gold"], ["platinum", "Platinum"], ["diamond", "Diamond"], ["masters", "Masters+"]].map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select></label>
        <div class="row wrap"><button class="btn red" id="fadd">Add friend</button><button class="btn" id="fscan">Look for new replays now</button></div>
        <p class="small muted mt8">${scan} Only 1v1 games between you and one friend count, and only games played after you add them are rated (older ones show as history).</p>
        <p class="small muted">Your app can't see your friend's app yet, so "Their MMR" is the number you gave it, moved by your games together. If it drifts from their real MMR (they post it in the Discord channel after every game), press "set" and type the real one.</p></div></div>
    <div class="panel mt"><h2>Friend games</h2>${games}</div>`;
  $("#fadd").onclick = async () => { try { $("#fadd").disabled = true; await api("friend_add", { name: $("#fname").value, league: $("#fmmr").value || $("#fleague").value }); toast("Added. Went through your old replays too."); } catch (e) { toast(e.message); } pageFriends(); };
  $("#fscan").onclick = async () => { try { await api("friend_scan", {}); } catch (e) { toast(e.message); } pageFriends(); };
  $("#page").onclick = async (e) => { const mid = e.target.dataset.mmr; if (mid) { const v = prompt("Their current KuroLadder MMR:"); if (v && +v) { await api("friend_mmr", { id: +mid, mmr: +v }); pageFriends(); } return; }
    const id = e.target.dataset.rm; if (id && confirm("Remove this friend? Games already counted stay in your history.")) { await api("friend_remove", { id: +id }); pageFriends(); } };
}

/* ---------------------------------------------------------------- tournaments */
function bracketHtml(e) {
  const nm = (i) => (i == null ? '<span class="dim">to be decided</span>' : esc(e.entrants[i].name));
  return `<div class="bracket">${e.bracket.map((rnd, r) => `<div class="col"><h3>${esc(e.rounds[r])}${e.bo[r] > 1 ? " (best of " + e.bo[r] + ")" : ""}</h3>${rnd.map((m) => {
    const line = (i, w) => `<div class="${m.winner == null ? "" : m.winner === i ? "w" : "l"} ${i === e.player ? "me" : ""}"><span>${nm(i)}</span><span class="num">${m.winner == null && !m.games.length ? "" : w}</span></div>`;
    return `<div class="m">${line(m.a, m.wins[0])}${line(m.b, m.wins[1])}</div>`; }).join("")}</div>`).join("")}</div>`;
}
async function pageEvents() {
  const d = await api("events"); const a = d.active, c = d.circuit || {};
  const act = a ? `<div class="panel red mb"><h2>${esc(a.name)}</h2>${a.waiting ? `<p>${esc(a.round)}: you play <b>${esc(a.opponent)}</b> ${raceChip(a.opp_race)}${a.bo > 1 ? `, best of ${a.bo}, series ${a.score[0]}–${a.score[1]}` : ""}.</p><div class="row"><button class="btn red" id="playevent">Play this match</button><button class="btn" onclick="go('event/${a.id}')">Bracket</button><button class="btn ghost" id="leave">Withdraw</button></div>` : `<p class="muted">Waiting for the bracket.</p>`}</div>` : "";
  const sat = c.next_week ? new Date(c.next_week * 1000).toLocaleString([], { weekday: "long", hour: "numeric", minute: "2-digit" }) : null;
  // where you stand on the pro path
  let path;
  if (!c.started) path = `<p class="muted" style="margin:0">The pro circuit starts once ${c.need} players are ranked. The 16 best bots become the first pros.</p>`;
  else if (c.tier === "t1") path = `<p style="margin:0">${PRO_MARK} <b>You are a pro this act.</b> Your Pro League bracket opens every Saturday at 20:00 and waits for you until the next one. Finish in the bottom ${c.movers} at the act's end and you drop to Challengers.</p>`;
  else if (c.tier === "t2") path = `<p style="margin:0"><b>Challengers is open to you.</b> Enter one Open a week. The top ${c.movers} in the Challengers standings when the act ends move up to the Pro League.</p>`;
  else path = `<p style="margin:0">Challengers opens once your best MMR this act reaches <b>Diamond (${c.diamond})</b>. Your best this act: <b class="num">${c.peak || "not ranked yet"}</b>.</p>`;
  const openOk = c.can_open && !a;
  const openWhy = !c.started ? "Not started yet" : c.tier === "t1" ? "You play the Pro League" : c.tier !== "t2" ? `Reach Diamond (${c.diamond}) this act` : c.open_done ? "Played this week" : a ? "Finish your current tournament first" : "Enter";
  const card = (kind, title, text, ok, label) => `<div class="panel"><h2>${title}</h2><p class="muted" style="min-height:66px">${text}</p><button class="btn ${ok ? "red" : ""}" data-kind="${kind}" ${ok ? "" : "disabled"}>${label}</button></div>`;
  const table = (rows, mark, empty) => rows.length ? `<table><thead><tr><th>#</th><th>Player</th><th class="r">Points</th><th class="r">Events</th><th class="r">Wins</th></tr></thead><tbody>${rows.map((r, i) => `<tr class="click ${r.me ? "me" : ""} ${mark(i, rows.length)}" onclick="go('profile/${r.pid}')"><td class="num">${i + 1}</td><td>${raceChip(r.race)} ${pname(r)}</td><td class="r num"><b>${r.points}</b></td><td class="r num">${r.events}</td><td class="r num">${r.titles}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">${empty}</div>`;
  const league = table(c.league || [], (i, n) => (i >= n - c.movers ? "dropzone" : ""), "The Pro League starts with the circuit.");
  const chl = table(c.challengers || [], (i) => (i < c.movers ? "upzone" : ""), "No Challengers points yet this act. Challengers Week runs every Saturday at 20:00.");
  const k = c.kwc || {};
  const kwc = `<div class="panel mb kwc"><div class="row gap6">${trophyArt("kwc", "Champion", 44)}<div><h2 style="margin:0">Kuro World Cup E${k.episode || 1}</h2><p class="muted" style="margin:4px 0 0">${
    k.played ? "This episode's World Cup has been played. The results are in the list below."
      : k.final_act ? `The 16 pros play it in the last ${7} days of this act, seeded by their Pro League points this episode. It opens ${new Date(k.at * 1000).toLocaleDateString([], { month: "long", day: "numeric" })}.`
      : "Once an episode, in its last act, the 16 pros play for the biggest title there is. Be a pro by then to play in it."}</p></div></div></div>`;
  const log = (c.log || []).length ? c.log.slice(0, 3).map((l) => `<p class="small" style="margin:0 0 6px"><b>${esc(l.key)}</b>: up ${l.up.map((x) => esc(x.name)).join(", ") || "nobody"}; down ${l.down.map((x) => esc(x.name)).join(", ") || "nobody"}.</p>`).join("") : "";
  const list = d.list.length ? `<table><thead><tr><th>Tournament</th><th>Winner</th><th>You</th><th class="r">When</th></tr></thead><tbody>${d.list.map((e) => `<tr class="click" onclick="go('event/${e.id}')"><td>${esc(e.name)}</td><td>${e.champion ? esc(e.champion) : '<span class="muted">in progress</span>'}</td><td>${e.player ? esc(e.player_place || "still in") : '<span class="dim">–</span>'}</td><td class="r dim small">${ago(e.finished || e.created)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">No tournaments played yet.</div>`;
  $("#page").innerHTML = `<h1>Tournaments</h1><p class="sub">Your own series are real games. Everyone else's are played out by the ladder. Tournament games never change MMR.</p>${act}
    <div class="panel mb violet-edge"><h2>Your pro path</h2>${path}<p class="small muted" style="margin:8px 0 0">Challengers (tier 2) → Pro League (tier 1) → Kuro World Cup.${sat ? ` Next circuit week: ${esc(sat)}.` : ""}</p></div>
    <div class="grid g2e mb" id="cards">${card("cup", "Kuro Cup", "Casual. 8 players around your MMR, single elimination, best of 1. Play as many as you like for small trophies.", !a, a ? "Finish your current tournament first" : "Enter")}
      ${card("challengers", "Challengers Open", "Tier 2. 16 players around your level, best of 1, then best of 3. Earns Challengers points. One a week.", openOk, openWhy)}</div>
    ${kwc}
    <div class="grid g2e mb"><div class="panel"><h2>Pro League standings</h2>${league}<p class="small muted" style="margin:8px 0 0">The bottom ${c.movers || 4} drop to Challengers when the act ends.</p></div>
      <div class="panel"><h2>Challengers standings</h2>${chl}<p class="small muted" style="margin:8px 0 0">The top ${c.movers || 4} move up to the Pro League when the act ends.</p>${log ? `<h3 class="mt8">Last moves</h3>${log}` : ""}</div></div>
    <div class="panel"><h2>Past and running tournaments</h2>${list}</div>`;
  $("#cards").onclick = async (ev) => { const kd = ev.target.dataset.kind; if (!kd || ev.target.disabled) return;
    try { const r = await api("event_start", { kind: kd }); S.state = null; await refreshState(); go("event/" + r.event.id); } catch (e) { toast(e.message); } };
  if ($("#playevent")) $("#playevent").onclick = () => queue("event", {});
  if ($("#leave")) $("#leave").onclick = async () => { if (confirm("Withdraw from this tournament? Your current series counts as a loss.")) { await api("event_leave", {}); S.state = null; await refreshState(); pageEvents(); } };
}
async function pageEvent(id) {
  const e = await api("event?id=" + (+id)); const st = S.state;
  const mine = st.event && st.event.id === e.id && st.event.waiting;
  $("#page").innerHTML = `<h1>${esc(e.name)}</h1><p class="sub">${e.status === "finished" ? `Won by <b>${esc(e.entrants[e.champion].name)}</b>.` : "In progress."}${e.player_place ? ` You finished: <b>${esc(e.player_place)}</b>.` : ""}</p>
    ${mine ? `<div class="banner violet"><span>${esc(st.event.round)}: you play <b>${esc(st.event.opponent)}</b>${st.event.bo > 1 ? `, series ${st.event.score[0]}–${st.event.score[1]}` : ""}.</span><button class="btn red" id="playevent">Play this match</button></div>` : ""}
    <div class="panel mb">${bracketHtml(e)}</div>
    <div class="panel"><h2>Players</h2><table><tbody>${e.entrants.map((x) => `<tr class="click ${x.pid === 0 ? "me" : ""}" onclick="go('profile/${x.pid}')"><td class="num muted">Seed ${x.seed}</td><td>${raceChip(x.race)} ${pname(x)}</td><td class="r num">${x.mmr}</td></tr>`).join("")}</tbody></table></div>`;
  if ($("#playevent")) $("#playevent").onclick = () => queue("event", {});
}

/* ---------------------------------------------------------------- settings + onboarding */
async function pageSettings() {
  const st = await refreshState(); const s = st.settings; const p = st.player;
  const tg = (k, title, text) => `<label class="toggle"><input type="checkbox" data-k="${k}" ${s[k] ? "checked" : ""}><div><b>${title}</b><span>${text}</span></div></label>`;
  const u = S.update || {};
  $("#page").innerHTML = `<h1>Settings</h1><p class="sub">KuroLadder ${esc(u.current || st.version)}. ${u.available ? "" : u.latest ? "You have the newest version." : "Could not check for updates (offline?)."} <a class="link" id="chk">Check for updates</a></p>${updateBanner()}
    <div class="panel mb" style="border-color:var(--violet)"><div class="row spread wrap"><div style="flex:1;min-width:300px"><h2>${st.shared.on ? "You are on the shared ladder" : "Shared ladder (play on one ladder with friends)"}</h2>
        <p class="muted small" style="margin:0">${st.shared.on ? `Bots, standings and friends come from the online ladder${st.shared.code ? `. Your friend code is <b class="num" style="color:var(--violet2);letter-spacing:2px">${esc(st.shared.code)}</b>` : ""}. ${st.shared.humans} real player${st.shared.humans === 1 ? "" : "s"} so far. Your private ladder is saved separately and waits for you.`
          : "Everyone who turns this on plays the same 1,500 bots on one ladder, sees the same standings, and can add each other with friend codes to see rank, live games and profiles. Needs internet. Your private ladder keeps its own save, so you can switch back any time."}</p></div>
        <button class="btn ${st.shared.on ? "" : "red"}" id="modeswitch">${st.shared.on ? "Switch to my private ladder" : "Switch to the shared ladder"}</button></div></div>
    <div class="grid g2e"><div class="panel"><h2>You</h2>
        <label class="field">Name shown in games<input type="text" id="name" maxlength="16" value="${esc(p.name)}" ${st.shared.on ? 'disabled title="Names are fixed on the shared ladder"' : ""}></label>
        <label class="field">Race you play as<select id="race">${["terran", "zerg", "protoss", "random"].map((r) => `<option value="${r}" ${p.race === r ? "selected" : ""}>${cap(r)}</option>`).join("")}</select></label>
        <label class="field">Your server<select id="region">${Object.entries(RNAME).map(([k, n]) => `<option value="${k}" ${(p.region || "NA") === k ? "selected" : ""}>${n} (${k})</option>`).join("")}</select></label>
        <button class="btn red" id="save">Save</button>
        <h2 class="mt" style="margin-top:26px">Map pool</h2>
        <p class="small muted">${S.maps.filter((m) => m.on).length} of ${S.maps.length} maps on. Untick the ones you never want. Drop more .SC2Map files into the app's maps folder to add them.</p>
        <div id="mappool" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px 14px">${S.maps.map((m) => `<label class="row gap6 small" style="cursor:pointer"><input type="checkbox" data-map="${esc(m.key)}" ${m.on ? "checked" : ""} ${m.bad ? "disabled" : ""}>${esc(m.name)}${m.bad ? ' <span class="loss">(would not load)</span>' : ""}</label>`).join("")}</div></div>
      <div class="panel"><h2>Games</h2>
        <label class="field">Play matches in<select id="dmode">${[["fullscreen", "Fullscreen (true fullscreen)"], ["borderless", "Windowed fullscreen (borderless)"], ["windowed", "Windowed"]].map(([k, n]) => `<option value="${k}" ${s.display_mode === k ? "selected" : ""}>${n}</option>`).join("")}</select></label>
        <label class="field" id="wsizebox" style="${s.display_mode === "windowed" ? "" : "display:none"}">Window size<select id="wsize">${["1280x720", "1600x900", "1920x1080", "2560x1440"].map((k) => `<option value="${k}" ${s.window_size === k ? "selected" : ""}>${k.replace("x", " x ")}</option>`).join("")}</select></label>
        <label class="field">In-game gamma <span class="num" id="gval"></span>
          <input type="range" id="gamma" min="0.5" max="2.8" step="0.05" value="${s.gamma > 0 ? s.gamma : (st.sc2.gamma || 1)}" style="width:100%"></label>
        <div class="row wrap gap6" style="margin:-4px 0 6px"><button class="btn" id="gsave">Save gamma</button><button class="btn" id="greset">Use my StarCraft II gamma${st.sc2.gamma ? " (" + st.sc2.gamma + ")" : ""}</button></div>
        <p class="small muted" id="gnote" style="margin:0 0 14px"></p>
        ${tg("mute_bot", "Mute the opponent's hidden game window", "The bot runs in a second, small StarCraft II window behind yours.")}
        ${tg("confine_cursor", "Keep the mouse inside the game", "Fullscreen and windowed fullscreen only. The mouse is held in your game while it has focus, and let go the moment you alt-tab out.")}
        ${tg("search_feel", "Short search before a match", "A few seconds of searching, like a real queue.")}
        ${tg("discord", "Show KuroLadder on Discord", "Rich Presence: your league and who you are playing.")}</div></div>
    <div class="grid g2e mt"><div class="panel"><h2>App window</h2>
        <label class="field">Open the app window with<select id="browser">${[["auto", "Automatic (Brave, then Chrome, then Edge)"], ["brave", "Brave"], ["chrome", "Chrome"], ["edge", "Microsoft Edge"]].map(([k, n]) => `<option value="${k}" ${s.browser === k ? "selected" : ""}>${n}</option>`).join("")}</select></label>
        <p class="small muted">KuroLadder draws its window with a browser you already have, in app mode: no tabs, no address bar, its own separate profile. Takes effect the next time you start the app.</p>
        <div class="row wrap"><button class="btn" id="shortcut">Put a KuroLadder shortcut on the desktop</button></div>
        <p class="small muted mt8">The shortcut has the KuroLadder icon. Pin that shortcut (right-click it, Pin to taskbar or Pin to Start) instead of pinning the open window.</p></div>
      <div class="panel"><h2>Discord channel</h2>
        <label class="field">Webhook link for the channel your results should post to<input type="text" id="webhook" placeholder="https://discord.com/api/webhooks/..." value="${esc(s.discord_webhook)}"></label>
        <p class="small muted">On the shared ladder your friends' ranked results post here too, with a short summary of each game.</p>
        <label class="row gap6 small" style="cursor:pointer;margin:6px 0 10px"><input type="checkbox" id="sharer" ${s.share_results !== false ? "checked" : ""}> Post my results in my friends' channels as well</label>
        <p class="small muted">In Discord: channel settings, Integrations, Webhooks, New Webhook, Copy Webhook URL. Every ranked and tournament result posts one line there. Friends who paste the same link post to the same channel. Leave it empty to stay fully offline.</p>
        <div class="row wrap"><button class="btn" id="savehook">Save link</button><button class="btn" id="testhook">Send a test message</button></div></div></div>
    <div class="panel mt"><h2>StarCraft II</h2>
      <p class="${st.sc2.found ? "muted" : "loss"}" style="margin:0 0 10px">${st.sc2.found ? "Found at " + esc(st.sc2.path) : "Not found. Type the folder StarCraft II is installed in (the one that contains the Versions folder)."}</p>
      <div class="row"><input type="text" id="sc2path" style="flex:1" placeholder="C:\\Program Files (x86)\\StarCraft II" value="${esc(s.sc2_path)}"><button class="btn" id="savepath">Save folder</button></div>
      <p class="muted small mt8">Display: ${esc(st.sc2.display || "unknown")}. Hotkey profile: ${esc(st.sc2.hotkeys || "default")}. Maps in the app: ${st.sc2.maps} of 3. Your StarCraft II settings and hotkeys are only read, never changed, apart from putting the display lines back after each game and a gamma value if you save one for fullscreen.</p>
      <div class="row mt wrap"><button class="btn red" id="testgame">Run a 45-second test game</button><span class="small muted">Checks that both game windows start, yours opens in the display mode and gamma you picked, and your hotkeys and sound are right. Nothing is recorded.</span></div>
      <div class="row mt wrap"><button class="btn" data-open="replays">Replays folder</button><button class="btn" data-open="logs">Logs folder</button><button class="btn" data-open="data">Save data folder</button></div></div>`;
  $("#page").onchange = async (e) => { const k = e.target && e.target.dataset ? e.target.dataset.k : null; if (k) { await api("settings", { [k]: e.target.checked }); S.state = null; } };
  $("#save").onclick = async () => { await api("me", { name: $("#name").value, race: $("#race").value, region: $("#region").value }); S.race = $("#race").value; S.state = null; toast("Saved."); pageSettings(); };
  $("#mappool").onchange = async () => { const off = [...document.querySelectorAll("#mappool input")].filter((i) => !i.checked && !i.disabled).map((i) => i.dataset.map);
    if (off.length >= S.maps.length) { toast("Keep at least one map on."); S.maps = null; return pageSettings(); }
    await api("settings", { maps_off: off.join(","), veto_map: "" }); S.maps = null; S.state = null; await refreshState(); };
  $("#modeswitch").onclick = async () => { try { $("#modeswitch").disabled = true; await api("mode", { online: !st.shared.on }); location.hash = "#play"; location.reload(); } catch (e) { toast(e.message); $("#modeswitch").disabled = false; } };
  const gnote = () => {
    const mode = $("#dmode").value, g = Number($("#gamma").value), own = st.sc2.gamma || 0;
    $("#gval").textContent = s.gamma > 0 || Math.abs(g - (own || 1)) > 0.001 ? g.toFixed(2) : g.toFixed(2) + " (your StarCraft II value)";
    $("#wsizebox").style.display = mode === "windowed" ? "" : "none";
    $("#gnote").textContent = mode === "fullscreen"
      ? "Higher is brighter. In true fullscreen the game applies gamma itself, so a value you save here is written into your StarCraft II settings and stays for normal games too."
      : "Higher is brighter. StarCraft II ignores its own gamma in this mode, so KuroLadder brightens the monitor the game is on while the game is open and puts it back when the game closes. Other windows on that monitor look brighter too during the game.";
  };
  gnote();
  $("#gamma").oninput = gnote;
  $("#dmode").onchange = async (e) => { e.stopPropagation(); await api("settings", { display_mode: $("#dmode").value }); S.state = null; gnote(); toast("Display mode saved."); };
  $("#wsize").onchange = async (e) => { e.stopPropagation(); await api("settings", { window_size: $("#wsize").value }); S.state = null; toast("Window size saved."); };
  $("#gsave").onclick = async () => { await api("settings", { gamma: Number($("#gamma").value) }); S.state = null; toast("Gamma saved. It applies from your next game."); pageSettings(); };
  $("#greset").onclick = async () => { await api("settings", { gamma: 0 }); S.state = null; toast("Using your StarCraft II gamma."); pageSettings(); };
  wireUpdate();
  $("#chk").onclick = async () => { S.update = await api("update_check", {}).catch(() => S.update); toast(S.update && S.update.available ? "Update found." : S.update && S.update.latest ? "You have the newest version." : "Could not reach GitHub."); pageSettings(); };
  $("#testgame").onclick = () => queue("test", {});
  $("#browser").onchange = async (e) => { await api("settings", { browser: e.target.value }); S.state = null; toast("Saved. Close KuroLadder and start it again to switch."); };
  $("#shortcut").onclick = async () => { try { const r = await api("shortcut", { where: "desktop" }); toast("Shortcut created: " + r.path); } catch (e) { toast(e.message); } };
  $("#savehook").onclick = async () => { await api("settings", { discord_webhook: $("#webhook").value.trim(), share_results: $("#sharer").checked }); S.state = null; toast("Saved."); };
  $("#sharer").onchange = async (e) => { await api("settings", { share_results: e.target.checked }); S.state = null; };
  $("#testhook").onclick = async () => { try { await api("settings", { discord_webhook: $("#webhook").value.trim() }); await api("webhook_test", {}); toast("Sent. Check the channel."); } catch (e) { toast(e.message); } };
  $("#savepath").onclick = async () => { await api("settings", { sc2_path: $("#sc2path").value.trim() }); S.state = null; pageSettings(); };
  $("#page").onclick = (e) => { const w = e.target.dataset.open; if (w) api("open_folder", { which: w }).catch((er) => toast(er.message)); };
}
function showOnboarding() {
  if ($("#modal").classList.contains("show")) return;
  let race = "terran", league = "unsure", region = (S.state && S.state.player.region) || "NA";
  const draw = () => {
    const shared = S.state && S.state.shared && S.state.shared.on;
    const typed = $("#oname") ? $("#oname").value : (shared && S.state.player.name !== "Player" ? S.state.player.name : "");
    const head = shared ? `<h1>Join the shared ladder</h1><p class="muted">One ladder for you and your friends: the same 1,500 bots, the same standings, and you can see each other's rank and games. It has its own save, so your private ladder is untouched.</p>
      <label class="field">Your name on the shared ladder<input type="text" id="oname" maxlength="16" value="${esc(typed)}" placeholder="KuRo"></label>
      <p class="small muted" style="margin-top:-6px">Everyone on the shared ladder sees this name, and it can't be changed later.</p>`
      : `<h1>Welcome to KuroLadder</h1><p class="muted">A private ranked ladder against 1,000 bots that play, tilt and type like people. Episode 1, Act 1 starts now and everybody is unranked.</p>
      <label class="field">Your name<input type="text" id="oname" maxlength="16" value="${esc(typed)}" placeholder="KuRo"></label>`;
    $("#modalbox").innerHTML = `${head}
      <label class="field">Your race<div class="seg" id="orace">${["terran", "zerg", "protoss", "random"].map((r) => `<button class="${race === r ? "on" : ""}" data-v="${r}">${cap(r)}</button>`).join("")}</div></label>
      <p class="small muted">Everyone starts on the same hidden MMR, bots included. Your five placement games are worth 300 to 500 MMR each, so your results alone decide where you land. Bots start from that same line and unlock their skill only by playing.</p>
      <p class="small muted">Each league is a set MMR line, the same for everyone. Grandmaster is the top 50 players on the ladder at any time, even if some of them are not at the Masters line yet. MMR comes only from results against the rest of the ladder, so the same league takes more skill as everyone improves.</p>
      <p class="small muted">The ladder runs in acts and episodes. An act is a calendar month and ends in a soft reset: every MMR moves a quarter of the way back to the start, then five small placement games. Every third act opens a new episode, a hard reset with everyone back on the starting MMR.</p>
      <label class="field">Which server do you usually play on?<div class="seg" id="oregion">${Object.entries(RNAME).map(([k, n]) => `<button class="${region === k ? "on" : ""}" data-v="${k}">${n}</button>`).join("")}</div></label>
      <div class="row wrap"><button class="btn red" id="ogo">${shared ? "Join" : "Start"}</button>${shared ? `<button class="btn ghost" id="oback">Back to my private ladder</button>` : ""}</div>`;
    if ($("#oback")) $("#oback").onclick = async () => { try { await api("mode", { online: false }); } catch (e) { toast(e.message); } location.reload(); };
    $("#orace").onclick = (e) => { if (e.target.dataset.v) { race = e.target.dataset.v; draw(); } };
    $("#oregion").onclick = (e) => { if (e.target.dataset.v) { region = e.target.dataset.v; draw(); } };
    $("#ogo").onclick = async () => { try { S.state = await api("onboard", { name: $("#oname").value || "Player", race, league, region }); S.race = race; $("#modal").classList.remove("show"); render(); } catch (e) { toast(e.message); } };
  };
  $("#modal").classList.add("show"); draw();
}

setInterval(() => { if (!S.flow && document.visibilityState === "visible") refreshState().catch(() => {}); }, 30000);
setInterval(() => { fetch("/api/ping").catch(() => {}); }, 5000);
render();

/* ---------------------------------------------------------------- learn */
const LEARN_TABS = [["start", "Start here"], ["path", "League path"], ["builds", "Build orders"], ["answers", "Answers"], ["climb", "Climb guide"]];
const VS_NAME = { t: "Terran", z: "Zerg", p: "Protoss", any: "anyone" };
function inlineMd(s) { return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>"); }
function md(text) {
  const out = []; let list = null, sub = null, ol = null;
  const close = () => { if (sub) { list.push(`<ul>${sub.join("")}</ul>`); sub = null; } if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; } if (ol) { out.push(`<ol>${ol.join("")}</ol>`); ol = null; } };
  for (const raw of String(text || "").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    let m;
    if ((m = line.match(/^  - (.*)/)) && list) { (sub = sub || []).push(`<li>${inlineMd(m[1])}</li>`); continue; }
    if ((m = line.match(/^- (.*)/))) { if (sub) { list.push(`<ul>${sub.join("")}</ul>`); sub = null; } if (ol) close(); (list = list || []).push(`<li>${inlineMd(m[1])}</li>`); continue; }
    if ((m = line.match(/^\d+\. (.*)/))) { if (list) close(); (ol = ol || []).push(`<li>${inlineMd(m[1])}</li>`); continue; }
    close();
    if (line.trim()) out.push(`<p>${inlineMd(line)}</p>`);
  }
  close();
  return `<div class="prose">${out.join("")}</div>`;
}
const LEAGUE_ORDER = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"];

async function pageLearn(arg) {
  if (!S.learnC) S.learnC = await api("learn");
  const C = S.learnC; const me = await api("learn_me");
  S.learn = S.learn || { race: me.race, build: null, vs: "any" };
  const tab = LEARN_TABS.some(([k]) => k === arg) ? arg : "start";
  const race = S.learn.race; const R = C.races[race]; const rl = race[0];
  const raceSeg = `<div class="seg">${["terran", "zerg", "protoss"].map((r) => `<button class="${r === race ? "on" : ""}" data-lrace="${r}">${cap(r)}</button>`).join("")}</div>`;
  const tabs = `<div class="tabs">${LEARN_TABS.map(([k, l]) => `<button class="${k === tab ? "on" : ""}" onclick="go('learn/${k}')">${l}</button>`).join("")}</div>`;
  let body = "";
  const myLeague = me.league || "bronze";
  if (tab === "start") {
    body = `<div class="panel mb"><h2>${esc(R.name)}: the plan</h2>${md(R.style)}</div>
      <div class="grid g2e">${C.basics.concat(R.basics).map((b) => `<div class="panel"><h2>${esc(b.title)}</h2>${md(b.text)}</div>`).join("")}</div>
      <div class="panel mt"><h2>What changed since the videos</h2>${md(C.patch.note)}${md(C.patch.changes[race].map((x) => "- " + x).join("\n"))}</div>`;
  } else if (tab === "path") {
    body = R.stages.map((st) => {
      const here = st.leagues.includes(myLeague);
      const builds = st.builds.map((b) => `<button class="btn ghost" onclick="learnBuild('${b}')">${esc(C.builds[b].name)}</button>`).join("");
      const ans = st.answers.map((a) => `<span class="badge">${esc(C.answers[a].title)}</span>`).join(" ");
      return `<div class="panel mb ${here ? "red" : ""}"><div class="row spread"><h2 style="margin:0">${esc(st.title)}</h2>${here ? `<span class="badge red">You are here</span>` : ""}</div>
        <div class="row gap6 mt8 mb">${st.leagues.map((l) => `<span class="lg-${l} small"><b>${LNAME[l]}</b></span>`).join(" ")}</div>
        ${md(st.focus.map((f) => "- " + f).join("\n"))}
        ${builds ? `<h3 class="mt">Builds for this stage</h3><div class="row wrap gap6">${builds}</div>` : ""}
        ${ans ? `<h3 class="mt">Answers to learn here</h3><div class="row wrap gap6">${ans}</div>` : ""}</div>`;
    }).join("");
  } else if (tab === "builds") {
    const ids = Object.keys(C.builds).filter((k) => C.builds[k].race === race);
    if (!ids.includes(S.learn.build)) S.learn.build = ids.find((k) => Object.values(me.picks).includes(k)) || ids[0];
    const b = C.builds[S.learn.build]; const bid = S.learn.build;
    const list = R.stages.map((st) => { const own = ids.filter((k) => C.builds[k].stage === st.id); return own.length ? `<h3 class="mt">${esc(st.title.split(":")[0])}</h3>` + own.map((k) => {
      const used = Object.entries(me.picks).filter(([, v]) => v === k).map(([mu]) => mu.toUpperCase());
      return `<a class="blist ${k === bid ? "on" : ""}" onclick="learnBuild('${k}')"><b>${esc(C.builds[k].name)}</b>${used.length ? `<span class="badge red">${used.join(", ")}</span>` : ""}</a>`; }).join("") : ""; }).join("");
    const steps = b.steps.map((s) => `<tr><td class="num when">${esc(s[0])}</td><td><b>${inlineMd(s[1])}</b>${s[2] ? `<div class="small muted">${s[2].map(inlineMd).join("<span class='dim'> then </span>")}</div>` : ""}</td></tr>`).join("");
    const picks = b.vs.map((v) => { const mu = rl + "v" + v; const on = me.picks[mu] === bid;
      return `<button class="btn ${on ? "red" : ""}" data-pick="${mu}" data-on="${on ? 1 : 0}">${on ? "Practising" : "Practise"} vs ${VS_NAME[v]}</button>`; }).join("");
    const h = me.history[bid];
    const hist = !h ? `<p class="muted small">Pick a matchup above and play. Every game in that matchup gets graded against this build on its score screen, and your best times show up here.</p>`
      : `<div class="tiles mb">${tileL(h.games, "games graded")}${tileL(Math.round((100 * h.on_time) / Math.max(1, h.total)) + "%", "steps on time")}${Object.entries(h.best).map(([k, v]) => tileL(fmtDur(v), "best: " + k)).join("")}</div>
        <table><tbody>${h.last.map((g) => `<tr class="click" onclick="go('match/${g.id}')"><td class="${g.outcome}">${g.outcome === "win" ? "Win" : "Loss"}</td><td class="num">${g.on_time} of ${g.total} on time</td><td class="num muted">${g.benches.map(([l, t]) => `${esc(l)} ${t == null ? "not reached" : fmtDur(t)}`).join(", ")}</td><td class="r muted small">${ago(g.ts)}</td></tr>`).join("")}</tbody></table>`;
    const bench = (b.bench || []).map((x) => `<div class="small"><b>${esc(x.label)}</b>${x.ref ? ` by ${fmtDur(x.ref)}` : ""}${x.note ? `<span class="muted">. ${esc(x.note)}</span>` : ""}</div>`).join("");
    body = `<div class="grid learnb"><div class="panel blistp">${list}</div><div>
      <div class="panel mb"><div class="row spread wrap"><h2 style="margin:0">${esc(b.name)}</h2><span class="muted small">${esc(b.source || "")}</span></div>
        <p class="muted">${inlineMd(b.summary)}</p><div class="row wrap gap6">${picks}</div></div>
      <div class="panel mb"><h2>Build order</h2><table class="steps"><tbody>${steps}</tbody></table>
        ${b.attack ? `<h3 class="mt">When to attack</h3><p>${inlineMd(b.attack)}</p>` : ""}${b.scout ? `<h3 class="mt">Scouting</h3><p>${inlineMd(b.scout)}</p>` : ""}
        ${b.notes ? `<h3 class="mt">Notes</h3>${md(b.notes.map((n) => "- " + n).join("\n"))}` : ""}${bench ? `<h3 class="mt">Benchmarks</h3>${bench}` : ""}</div>
      <div class="panel"><h2>Your games with this build</h2>${hist}</div></div></div>`;
  } else if (tab === "answers") {
    const vs = S.learn.vs;
    const ids = Object.keys(C.answers).filter((k) => C.answers[k].race === race && (vs === "any" || C.answers[k].vs === vs || C.answers[k].vs === "any"));
    const seg = `<div class="seg mb">${["any", "t", "z", "p"].map((v) => `<button class="${v === vs ? "on" : ""}" data-lvs="${v}">${v === "any" ? "All" : "vs " + VS_NAME[v]}</button>`).join("")}</div>`;
    body = seg + `<div class="grid g2e">${ids.map((k) => { const a = C.answers[k];
      const vsr = a.vs === "any" ? "" : { t: "terran", z: "zerg", p: "protoss" }[a.vs];
      return `<div class="panel"><div class="row spread"><h2 style="margin:0">${esc(a.title)}</h2><span class="badge">${a.vs === "any" ? "any matchup" : rl.toUpperCase() + "v" + a.vs.toUpperCase()}</span></div>
        <p class="muted mt8"><b>How you spot it:</b> ${inlineMd(a.tell)}</p>${md(a.do.map((d) => "- " + d).join("\n"))}
        ${a.style ? `<button class="btn ghost mt8" onclick="learnPractice('${a.style}','${vsr}')">Practise against ${esc(C.practice[a.style].split(":")[0].toLowerCase())}</button>` : ""}</div>`; }).join("")}</div>`;
  } else {
    const mine = me.mine || {}; const ref = me.ref[race] || [];
    const n = (v) => (v == null ? "–" : Math.round(v).toLocaleString("en-US"));
    const refT = `<table><thead><tr><th></th><th class="r">Workers at 6:00</th><th class="r">Supply at 8:00</th><th class="r">Unspent at 6:00</th></tr></thead><tbody>
      <tr class="me"><td><b>You</b> <span class="muted small">(your last ${mine.games || 0} games, any race)</span></td><td class="r num"><b>${n(mine.wrk6)}</b></td><td class="r num"><b>${n(mine.sup8)}</b></td><td class="r num"><b>${n(mine.unspent)}</b><span class="dim small"> avg</span></td></tr>
      ${ref.map((r) => `<tr><td><span class="lg-${r.league}">${esc(r.label)}</span>${r.same_race ? "" : ` <span class="dim small">all races</span>`}</td><td class="r num">${n(r.wrk6)}</td><td class="r num">${n(r.sup8)}</td><td class="r num">${n(r.unsp6)}</td></tr>`).join("")}</tbody></table>`;
    body = `<div class="panel mb"><h2>Your numbers next to real ${esc(R.name)} players</h2><p class="muted small">Medians from real ranked games at each league. These are the regular NA/EU leagues. KuroLadder's MMR comes only from results on its own ladder, so early in an episode a league here is easier to reach than the table suggests, and later on it can be harder. Where there weren't enough ${esc(R.name)} games to trust, the row uses every race together. Workers at 6:00 and supply at 8:00 are where most climbing comes from.</p>${refT}</div>`
      + C.climb.map((c) => { const here = c.league === myLeague || (myLeague === "grandmaster" && c.league === "masters");
        return `<div class="panel mb ${here ? "red" : ""}"><div class="row spread"><h2 style="margin:0"><span class="lg-${c.league}">${LNAME[c.league]}</span> <span class="dim">to</span> <span class="lg-${c.to}">${LNAME[c.to]}</span></h2>${here ? `<span class="badge red">You are here</span>` : ""}</div>
        <p class="muted mt8">${inlineMd(c.why)}</p>${md(c.fix.map((f) => "- " + f).join("\n"))}
        <div class="row wrap gap6 mt8"><span class="small muted">Practise against:</span>${c.practice.map((p) => `<button class="btn ghost" onclick="learnPractice('${p}','')">${esc(C.practice[p].split(":")[0])}</button>`).join("")}</div></div>`; }).join("");
  }
  const credit = `<div class="credit small muted">${esc(C.credit.text)} ${C.credit.links.slice(0, 3).map(([t, u]) => `<a class="link" href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>`).join(", ")}.</div>`;
  $("#page").innerHTML = `<div class="row spread wrap"><div><h1>Learn</h1><p class="sub">Build orders, answers and a league-by-league plan, based on PiG's Bronze to GM series. Patch ${esc(C.patch.name)}.</p></div>${raceSeg}</div>
    ${tabs}${body}${credit}`;
  document.querySelectorAll("[data-lrace]").forEach((b) => (b.onclick = () => { S.learn.race = b.dataset.lrace; S.learn.build = null; pageLearn(tab); }));
  document.querySelectorAll("[data-lvs]").forEach((b) => (b.onclick = () => { S.learn.vs = b.dataset.lvs; pageLearn(tab); }));
  document.querySelectorAll("[data-pick]").forEach((b) => (b.onclick = async () => {
    try { await api("learn_pick", { matchup: b.dataset.pick, build: b.dataset.on === "1" ? "" : S.learn.build }); pageLearn(tab); } catch (e) { toast(e.message); } }));
}
const tileL = (v, k) => `<div class="tile"><div class="v num">${esc(v)}</div><div class="k">${esc(k)}</div></div>`;
function learnBuild(id) { S.learn = S.learn || {}; S.learn.race = S.learnC.builds[id].race; S.learn.build = id; if (S.route === "learn/builds") pageLearn("builds"); else go("learn/builds"); }
function learnPractice(style, race) {
  const p = S.state && S.state.player; S.mode = "unranked";
  S.custom = { mmr: Math.round((p && (p.mmr || p.hidden_mmr)) || 2700), race: race || "", style, map: "" };
  toast("Unranked is set up with that opponent type. Press Find match when you're ready.");
  go("play");
}

function buildCheckPanel(m, chk) {
  const C = S.learnC; const s = m.score || {};
  const mu = (m.my_race || "?")[0] + "v" + (m.opp_race || "?")[0];
  const opts = C ? Object.entries(C.builds).filter(([, b]) => b.race === m.my_race && b.vs.includes((m.opp_race || "?")[0])) : [];
  if (!chk && !opts.length) return "";
  const sel = opts.length ? `<select id="bcsel"><option value="">Grade against a build…</option>${opts.map(([k, b]) => `<option value="${k}" ${chk && chk.id === k ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select>` : "";
  if (!chk) return `<div class="panel mb"><div class="row spread wrap"><h2 style="margin:0">Build check</h2>${sel}</div><p class="muted small mt8">Pick a build to see how this game's opening compared. To grade every ${mu.toUpperCase()} game automatically, choose a build on the Learn tab.</p></div>`;
  if (!chk.ok) return `<div class="panel mb"><div class="row spread wrap"><h2 style="margin:0">Build check</h2>${sel}</div><p class="muted">${esc(chk.error)}</p></div>`;
  const word = { ok: "on time", late: "late", early: "early", missing: "not built" };
  const items = chk.items.map((i) => {
    const target = i.target != null ? `at ${i.target}` : i.target_t != null ? `by ${fmtDur(i.target_t)}` : "";
    const got = i.status === "missing" ? "" : `${fmtDur(i.t)}, ${i.supply} supply`;
    const diff = i.diff != null && i.status !== "ok" ? (i.target != null ? ` (${signed(i.diff)} supply)` : ` (${signed(Math.round(i.diff))}s)`) : "";
    return `<div class="bc ${i.status}${i.order === false ? " ooo" : ""}"><b>${esc(i.label)}</b><span class="muted small">${target}</span><span class="num small">${got}</span><span class="st">${word[i.status]}${diff}${i.order === false ? ", out of order" : ""}</span></div>`; }).join("");
  const benches = chk.benches.map((b) => tileL(b.t == null ? "not reached" : fmtDur(b.t), b.label + (b.ref ? ` (target ${fmtDur(b.ref)})` : ""))).join("");
  return `<div class="panel mb"><div class="row spread wrap"><h2 style="margin:0">Build check: ${esc(chk.name)}</h2>${sel}</div>
    <p class="muted small mt8">${chk.on_time} of ${chk.total} steps on time and in order. ${chk.early_blocks ? `Supply blocked ${chk.early_blocks} time${chk.early_blocks > 1 ? "s" : ""} before 7:00 (${chk.early_block_s}s).` : "No supply blocks before 7:00."} Timing uses the supply when each building was placed, within 2 either side.</p>
    ${benches ? `<div class="tiles fill mb">${benches}</div>` : ""}<div class="bcl">${items}</div>
    <p class="small mt8"><a class="link" onclick="learnBuild('${chk.id}')">Open this build order</a></p></div>`;
}


/* ---------------------------------------------------------------- Dota 2 (solo ladder) */
const MEDAL_COLOR = { herald: "#8a7f6a", guardian: "#7fa37a", crusader: "#5fa3a8", archon: "#6e8fd8", legend: "#b48cff", ancient: "#e0a44a", divine: "#ffd36a", immortal: "#ff4264", uncalibrated: "#6c637b" };
const medalChip = (key, label) => `<span class="badge" style="border-color:${MEDAL_COLOR[key] || "#6c637b"};color:${MEDAL_COLOR[key] || "#aaa"}">${esc(label)}</span>`;
function dotaSide(list, title, mine) {
  return `<div class="panel"><h2>${title}</h2><table><tbody>${list.map((b) => `<tr><td><b>${esc(b.name)}</b> <span class="dim small">bot</span><div class="small muted">${esc(b.habit)}</div></td>
    <td>${medalChip(b.medal_key, b.medal)}</td><td class="small">${esc(b.role_name)}</td><td><b>${esc(b.hero_name)}</b></td></tr>`).join("")}
    ${mine ? `<tr><td><b>You</b></td><td></td><td class="small">${esc(mine)}</td><td class="muted small">your pick</td></tr>` : ""}</tbody></table></div>`;
}
function dotaChecklist(c) {
  return `<div class="panel red cut"><h2>Make the lobby in Dota</h2><ol class="small" style="line-height:1.9;margin:0;padding-left:20px">
    <li><b>Play Dota</b> (bottom right), then <b>Custom Lobbies</b>, then <b>+ Create</b>.</li>
    <li>Game name: anything. Game mode: <b>All Pick</b>. <b>Server Location: Local Host</b> (this one matters most).</li>
    <li>Set a password, and leave <b>Enable Cheats off</b>.</li>
    <li>Open <b>Advanced lobby settings</b> and tick <b>Fill empty slots with bots</b>.</li>
    <li>Radiant and Dire difficulty: <b>${esc(c.difficulty)}</b>. Radiant bots and Dire bots: <b>Local Dev Script</b>.</li>
    <li><b>Create lobby</b>, take a slot on <b>The Radiant</b>, press <b>Start game</b>, and pick your hero.</li></ol>
    <div class="small muted mt8">The app finds the game by itself. If the bots don't have the names above, the lobby settings are wrong and the game won't count.</div></div>`;
}
async function pageDota() {
  clearTimeout(pageDota.t);
  const v = await api("dota"); const p = v.profile; const c = v.current;
  if (!v.dota.found) { $("#page").innerHTML = `<div class="panel"><h2>Dota 2 isn't installed</h2><p class="muted">Install Dota 2 through Steam (it's free), launch it once, then come back here.</p></div>`; return; }
  if (v.dota.reader && v.dota.reader.startsWith("missing")) { $("#page").innerHTML = `<div class="panel"><h2>The replay reader didn't load</h2><p class="muted">Results can't be read without it, so Dota games are off for now. Details: ${esc(v.dota.reader)}</p></div>`; return; }
  if (!p.onboarded) {
    $("#page").innerHTML = `<div class="panel red cut" style="max-width:620px"><h2>Set up your Dota 2 ladder</h2>
      <p class="muted">A separate ladder from StarCraft II: medals from Herald to Immortal, ${5} placement games, and named bot teammates and opponents. Everything stays on this PC.</p>
      <label class="field">Name<input id="dname" maxlength="24" value="${esc((S.state && S.state.player.name) || "")}"></label>
      <div class="field">How much Dota have you played?<div class="seg mt8" id="dstart">${v.start_options.map(([k, t]) => `<button data-k="${k}">${esc(t)}</button>`).join("")}</div></div></div>`;
    $("#dstart").onclick = async (e) => { const k = e.target.dataset.k; if (!k) return; try { await api("dota_onboard", { name: $("#dname").value, start: k }); pageDota(); } catch (err) { toast(err.message); } };
    return;
  }
  const rank = p.ranked ? `<div class="row gap6" style="align-items:baseline"><div style="font-size:30px;font-weight:800;color:${MEDAL_COLOR[p.medal]}">${esc(p.medal_name)}</div><div class="muted num">${p.mmr} MMR</div></div>`
    : `<div style="font-size:26px;font-weight:800">Uncalibrated</div><div class="muted">${p.placements_total - p.placements_left} of ${p.placements_total} placement games played</div>`;
  const record = `<div class="tiles mt"><div class="tile"><div class="v num">${p.wins}–${p.losses}</div><div class="k">record</div></div><div class="tile"><div class="v num">${pct(p.wins, p.losses)}</div><div class="k">win rate</div></div>
    <div class="tile"><div class="v num ${p.streak > 0 ? "win" : p.streak < 0 ? "loss" : ""}">${p.streak > 0 ? "W" + p.streak : p.streak < 0 ? "L" + -p.streak : "–"}</div><div class="k">streak</div></div><div class="tile"><div class="v num">${p.peak || "–"}</div><div class="k">peak</div></div></div>`;
  const roles = Object.entries(v.roles).map(([k, n]) => `<button class="${+k === p.role ? "on" : ""}" data-r="${k}">${k}. ${esc(n)}</button>`).join("");
  let body = "";
  if (!c) body = `<div class="panel"><div class="row gap6 wrap"><span class="muted small">Your role</span><div class="seg" id="droles">${roles}</div></div>
      <div class="row mt" style="margin-top:22px"><button class="btn red big" id="dfind">Find match</button><div class="small muted">You get 4 named bot teammates and play 5 named bots.<br>${p.ranked ? "Ranked: your medal moves with every game." : "Placement game."}</div></div></div>`;
  else if (c.phase === "found") body = `<div class="panel"><div class="row spread wrap"><h2 style="margin:0">${c.cup ? `Cup ${esc(c.cup.round_name.toLowerCase())} against ${esc(c.cup.opp)}` : c.tmatch ? `${c.tmatch.league ? esc(c.tmatch.league) + ": " : "Team match: "}${esc(c.tmatch.team)} against ${esc(c.tmatch.opp_name)}` : "Match found" + (c.placement ? " (placement)" : "")}</h2><span class="muted small">Opponents around ${esc(c.avg_enemy)}</span></div>
      <div class="row mt"><button class="btn red big" id="dgo">Start Dota and load the bots</button><button class="btn ghost" id="dcancel">Cancel</button></div>
      <div class="small muted mt8">This puts KuroLadder's bot script and this lineup into your Dota folder, then opens Dota. Steam may ask once whether to allow the launch options: click OK.</div></div>
      <div class="grid g2 mt">${dotaSide(c.team, "Your team (Radiant)", c.my_role_name)}${dotaSide(c.enemy, "Opponents (Dire)")}</div>`;
  else if (c.phase === "launching" || c.phase === "playing") {
    const lv = c.live || {}; const me = lv.me || {};
    const st = c.phase === "playing" ? `<b class="win">Game found.</b> ${lv.clock != null ? "Game clock " + fmtDur(Math.max(0, lv.clock)) + "." : ""} ${me.kills != null ? `You: ${me.kills}/${me.deaths}/${me.assists}, ${me.last_hits} last hits.` : ""}`
      : `Waiting for your game to start. ${lv.seen ? "Dota is talking to the app." : "Dota isn't sending live stats yet: if Dota was already open, close it and press Start again."}`;
    body = `<div class="banner violet"><span>${st}</span><button class="btn ghost" id="dcancel">${c.phase === "playing" ? "Game running" : "Cancel"}</button></div>${dotaChecklist(c)}
      <div class="grid g2 mt">${dotaSide(c.team, "Your team (Radiant)", c.my_role_name)}${dotaSide(c.enemy, "Opponents (Dire)")}</div>`;
    pageDota.t = setTimeout(() => { if (S.route === "dota") pageDota(); }, 3000);
  } else if (c.phase === "done" || c.phase === "void") body = `<div class="banner ${c.phase === "void" ? "" : "violet"}"><span>${c.phase === "void" ? "That game didn't count: " + esc(c.reason) : "Game over. Your score screen is ready."}</span>
      ${c.result_id ? `<button class="btn red" onclick="go('dmatch/${c.result_id}')">Score screen</button>` : ""}<button class="btn" id="ddismiss">OK</button></div>`;
  const recent = v.recent.length ? `<table><tbody>${v.recent.map((m) => `<tr class="link" onclick="go('dmatch/${m.id}')"><td class="${m.outcome}"><b>${m.outcome === "win" ? "Win" : m.outcome === "loss" ? "Loss" : "No result"}</b></td>
      <td>${esc(m.hero_name || "?")}</td><td class="small muted">${esc(m.role_name)}</td><td class="num ${m.delta >= 0 ? "win" : "loss"}">${m.outcome === "void" ? "" : m.placement ? "placement" : signed(m.delta)}</td><td class="small muted">${fmtDur(m.duration || 0)}, ${ago(m.ts)}</td></tr>`).join("")}</tbody></table>`
    : `<div class="empty">No Dota games yet.</div>`;
  $("#page").innerHTML = `<div class="grid g2"><div class="panel red cut"><div class="small muted">Dota 2 · ${esc(p.name)}</div>${rank}${record}</div>
      <div class="panel"><h2>Your last games</h2>${recent}</div></div><div class="mt">${body}</div>`;
  const on = (id, f) => { if ($(id)) $(id).onclick = async () => { try { await f(); pageDota(); } catch (err) { toast(err.message); } }; };
  if ($("#droles")) $("#droles").onclick = async (e) => { const r = e.target.dataset.r; if (!r) return; try { await api("dota_role", { role: +r }); pageDota(); } catch (err) { toast(err.message); } };
  on("#dfind", () => api("dota_find", {})); on("#dgo", () => api("dota_launch", {})); on("#dcancel", () => api("dota_cancel", {})); on("#ddismiss", () => api("dota_dismiss", {}));
}
async function pageDotaMatch(id) {
  const m = await api("dota_match?id=" + (+id));
  const word = m.outcome === "win" ? "VICTORY" : m.outcome === "loss" ? "DEFEAT" : "NO RESULT";
  const rating = m.outcome === "void" ? `<div class="muted">${esc(m.reason)}</div>` : m.tmatch ? `<div><div class="delta">${m.tmatch.league ? esc(m.tmatch.league) : "Team match"}</div><div class="muted">${esc(m.tmatch.team)} against ${esc(m.tmatch.opp_name)}. Team games move your team's rating, not your MMR.</div></div>` : m.cup ? `<div><div class="delta">Cup ${esc(m.cup.round_name.toLowerCase())}</div><div class="muted">against ${esc(m.cup.opp)}. Cup games don't move MMR.</div></div>` : m.placement ? `<div><div class="delta">Placement game</div><div class="muted">MMR stays hidden until placements are done</div></div>`
    : `<div><div class="delta num ${m.delta >= 0 ? "win" : "loss"}">${signed(m.delta)} MMR</div><div class="muted num">${Math.round(m.mmr_before)} to ${Math.round(m.mmr_after)}, ${esc(m.medal_after)}</div></div>`;
  const row = (x) => `<tr class="${x.me ? "t" : ""}"><td class="nm">${x.bot_id ? `<a href="#/dbot/${x.bot_id}"><b>${esc(x.player)}</b></a>` : `<b>${esc(x.player)}</b>`}${x.medal ? ` <span class="small muted">${esc(x.medal)}</span>` : ""}</td><td>${esc(x.hero_name)}</td>
    <td class="num">${x.k}/${x.d}/${x.a}</td><td class="num">${fmtNum(x.lh)}</td><td class="num">${x.lh10 == null ? "–" : x.lh10}</td><td class="num">${fmtNum(x.dn)}</td>
    <td class="num">${fmtNum(x.nw)}</td><td class="num">${fmtNum(x.gpm)}</td><td class="num">${fmtNum(x.xpm)}</td><td class="num">${fmtNum(x.hero_damage)}</td><td class="num">${fmtNum(x.wards)}</td></tr>`;
  const head = `<thead><tr><th>Player</th><th>Hero</th><th>K/D/A</th><th>Last hits</th><th>LH @10</th><th>Denies</th><th>Net worth</th><th>GPM</th><th>XPM</th><th>Hero dmg</th><th>Wards</th></tr></thead>`;
  const side = (t) => m.players.filter((x) => x.team === t).map(row).join("");
  $("#page").innerHTML = `<div class="result"><div class="word ${m.outcome}">${word}</div>${rating}
      <div style="margin-left:auto" class="right"><div><b>${esc(m.hero_name || "?")}</b> <span class="muted">${esc(m.role_name)}</span></div><div class="muted small">${fmtDur(m.duration || 0)}, ${dateStr(m.ts)}, bots on ${esc(m.difficulty || "?")}</div></div></div>
    <div class="row mb"><button class="btn red" onclick="go('${m.cup ? "dcups" : m.tmatch ? "dteams" : "dota"}')">${m.cup ? "Back to the cup" : m.tmatch ? "Back to your team" : "Next match"}</button></div>
    <div class="panel mb" style="overflow-x:auto"><h2>Radiant (your team)</h2><table class="score">${head}<tbody>${side("radiant")}</tbody></table></div>
    <div class="panel" style="overflow-x:auto"><h2>Dire</h2><table class="score">${head}<tbody>${side("dire")}</tbody></table></div>`;
}

/* ---------------------------------------------------------------- Dota 2: ladder, matches, stats, profile */
const medalText = (r) => `<span style="color:${MEDAL_COLOR[r.medal_key] || "var(--mute)"};font-weight:700">${esc(r.medal)}</span>`;
const streakTd = (n) => `<td class="r num ${n > 0 ? "win" : n < 0 ? "loss" : "muted"}">${n > 0 ? "W" + n : n < 0 ? "L" + -n : "–"}</td>`;
const DL = { medal: "", q: "", page: 0, region: "" };
async function dotaReady() {
  const v = await api("dota");
  if (!v.profile.onboarded) { $("#page").innerHTML = `<div class="panel"><h2>Set up your Dota 2 ladder first</h2><p class="muted">Pick a name and how much Dota you have played.</p><button class="btn red" onclick="go('dota')">Set up</button></div>`; return null; }
  return v;
}
async function pageDotaLadder() {
  const d = await api(`dota_ladder?medal=${encodeURIComponent(DL.medal)}&q=${encodeURIComponent(DL.q)}&page=${DL.page}&region=${DL.region}`);
  DL.page = d.page;
  const tabs = [["", "Everyone", d.ranked]].concat(d.medals.slice().reverse().map((m) => [m.key, m.name, m.count])).concat([["uncalibrated", "Placements", d.uncalibrated]])
    .map(([k, n, c]) => `<button class="${DL.medal === k ? "on" : ""}" data-l="${k}">${n}<small>${c}</small></button>`).join("");
  const rows = d.rows.map((r) => `<tr class="click ${r.me ? "me" : ""}" onclick="go('${r.me ? "dprofile" : "dbot/" + r.id}')"><td class="num">${r.rank || "–"}</td>
      <td><span class="on-dot ${r.in_game ? "game" : r.online ? "on" : ""}" title="${r.in_game ? "In a game" : r.online ? "Online" : "Offline"}"></span>${esc(r.name)}${r.me ? ' <span class="badge red">you</span>' : ""}</td>
      <td>${regionTag(r.region)}</td><td class="small muted">${esc(r.role_name)}</td><td>${r.ranked ? medalText(r) : `<span class="lg-unranked">Placements ${r.wins + r.losses}/5</span>`}</td><td class="r num"><b>${r.mmr == null ? "–" : r.mmr}</b></td><td class="r num">${r.wins}–${r.losses}</td><td class="r num muted">${pct(r.wins, r.losses)}</td>${streakTd(r.streak)}</tr>`).join("");
  const pages = Math.max(1, Math.ceil(d.total / d.per));
  $("#page").innerHTML = `<h1>Dota 2 ladder</h1><p class="sub">${d.ranked} ranked, ${d.uncalibrated} still in placements. ${d.online} online, ${d.playing} in a game. This ladder opened ${ago(d.opened)}: everyone started unranked at the same MMR, and medals spread out as games are played. One ladder for every region. Bot games here are worked out from each bot's hidden skill; only your own games run in Dota.</p>
    <div class="row spread wrap mb"><div class="tabs" id="dtabs" style="margin:0">${tabs}</div><div class="row gap6"><div class="seg" id="dregs">${[["", "All"], ["NA", "NA"], ["EU", "EU"], ["CN", "CN"], ["KR", "KR"]].map(([k, n]) => `<button class="${DL.region === k ? "on" : ""}" data-r="${k}">${n}</button>`).join("")}</div><input type="text" id="dq" placeholder="Search a name" value="${esc(DL.q)}" style="width:190px"><button class="btn" id="dfindme">Find me</button></div></div>
    <div class="panel" style="padding:6px 8px">${rows ? `<table><thead><tr><th>Rank</th><th>Player</th><th>Server</th><th>Role</th><th>Medal</th><th class="r">MMR</th><th class="r">Record</th><th class="r">Win rate</th><th class="r">Streak</th></tr></thead><tbody>${rows}</tbody></table>` : `<div class="empty">${DL.q ? "Nobody matches that search." : "Nobody here yet."}</div>`}</div>
    <div class="pager"><button class="btn" id="dprev" ${d.page <= 0 ? "disabled" : ""}>Previous</button><span class="muted num">Page ${d.page + 1} of ${pages}</span><button class="btn" id="dnext" ${d.page >= pages - 1 ? "disabled" : ""}>Next</button></div>`;
  $("#dtabs").onclick = (e) => { const b = e.target.closest("button"); if (b) { DL.medal = b.dataset.l; DL.page = 0; pageDotaLadder(); } };
  $("#dregs").onclick = (e) => { const b = e.target.closest("button"); if (b) { DL.region = b.dataset.r; DL.page = 0; pageDotaLadder(); } };
  $("#dq").onchange = (e) => { DL.q = e.target.value.trim(); DL.page = 0; pageDotaLadder(); };
  $("#dprev").onclick = () => { DL.page--; pageDotaLadder(); }; $("#dnext").onclick = () => { DL.page++; pageDotaLadder(); };
  $("#dfindme").onclick = () => { DL.medal = ""; DL.q = ""; DL.page = -1; pageDotaLadder(); };
}
const dotaMatchRows = (list) => list.map((m) => `<tr class="click" onclick="go('dmatch/${m.id}')"><td class="${m.outcome}"><b>${m.outcome === "win" ? "Win" : m.outcome === "loss" ? "Loss" : "No result"}</b></td>
    <td>${esc(m.hero_name || "?")}</td><td class="small muted">${esc(m.role_name)}</td><td class="r num ${m.delta >= 0 ? "win" : "loss"}">${m.outcome === "void" ? "" : m.cup ? "cup" : m.tmatch ? "team" : m.placement ? "placement" : signed(m.delta)}</td>
    <td class="r num">${m.outcome === "void" || m.placement || m.cup || m.tmatch ? "" : Math.round(m.mmr_after)}</td><td class="r small muted">${fmtDur(m.duration || 0)}</td><td class="r small muted">${ago(m.ts)}</td></tr>`).join("");
async function pageDotaMatches() {
  if (!(await dotaReady())) return;
  const d = await api("dota_matches?limit=200");
  $("#page").innerHTML = `<h1>Dota 2 matches</h1><p class="sub">Every Dota game you played through KuroLadder. Click one for its score screen.</p>
    <div class="panel" style="padding:6px 8px">${d.matches.length ? `<table><thead><tr><th>Result</th><th>Hero</th><th>Role</th><th class="r">MMR change</th><th class="r">MMR</th><th class="r">Length</th><th class="r">When</th></tr></thead><tbody>${dotaMatchRows(d.matches)}</tbody></table>` : `<div class="empty">No Dota games yet.</div>`}</div>`;
}
const dotaSplit = (title, col, list) => `<div class="panel"><h2>${title}</h2>${list.length ? `<table><thead><tr><th>${col}</th><th class="r">Games</th><th class="r">Record</th><th class="r">Win rate</th><th class="r">Average K/D/A</th></tr></thead><tbody>${list.map((t) => `<tr><td><b>${esc(t.name)}</b></td><td class="r num">${t.games}</td><td class="r num">${t.wins}–${t.games - t.wins}</td><td class="r num">${pct(t.wins, t.games - t.wins)}</td>
    <td class="r num">${(t.k / t.games).toFixed(1)} / ${(t.d / t.games).toFixed(1)} / ${(t.a / t.games).toFixed(1)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">Play a game first.</div>`}</div>`;
async function pageDotaStats() {
  if (!(await dotaReady())) return;
  const s = await api("dota_stats"); const a = s.avg;
  const tile = (v, k) => `<div class="tile"><div class="v num">${v}</div><div class="k">${k}</div></div>`;
  $("#page").innerHTML = `<h1>Dota 2 stats</h1><p class="sub">Your own numbers, read from the replays of the games you played here.</p>
    <div class="tiles mb">${tile(s.games, "games")}${tile(pct(s.wins, s.losses), "win rate")}${tile(s.games ? `${a.k} / ${a.d} / ${a.a}` : "–", "average K/D/A")}${tile(s.games ? a.gpm : "–", "gold per minute")}${tile(a.lh10 == null ? "–" : a.lh10, "last hits at 10:00")}${tile(s.games ? fmtDur(a.dur) : "–", "average game")}</div>
    <div class="grid g2">${dotaSplit("By hero", "Hero", s.heroes)}${dotaSplit("By role", "Role", s.roles)}</div><div id="dcompare" class="mt"></div>`;
  try { const L = await api("dota_learn"); if ($("#dcompare")) $("#dcompare").innerHTML = dotaCompare(L); } catch (e) { /* no reference */ }
}
const dotaCompare = (L) => `<div class="panel" style="overflow-x:auto"><h2>How you compare <span class="small muted">position ${L.role}, medians from real ranked games</span></h2>
    <table><thead><tr><th></th><th class="r">You</th>${L.compare[0].medals.map((m) => `<th class="r">${m.name}</th>`).join("")}</tr></thead><tbody>
    ${L.compare.map((r) => `<tr><td><b>${r.label}</b>${r.like ? ` <span class="small muted">closest to ${r.like}</span>` : ""}</td><td class="r num"><b>${r.you == null ? "–" : r.you}</b></td>${r.medals.map((m) => `<td class="r num muted">${m.v == null ? "–" : m.v}</td>`).join("")}</tr>`).join("")}</tbody></table>
    <div class="small muted mt8">${esc(L.source)}. Games read per medal: ${Object.entries(L.sample).map(([k, n]) => k + " " + n).join(", ")}.</div></div>`;
async function pageDotaLearn() {
  if (!(await dotaReady())) return;
  const L = await api("dota_learn");
  const bench = (key) => { const r = L.compare.find((x) => x.key === key); return r ? `<div class="small muted mt8">Real medians, position ${L.role}: ${r.medals.map((m) => `${m.name} <b>${m.v}</b>`).join(" · ")}${r.you != null ? ` · you <b style="color:var(--red2)">${r.you}</b>` : ""}</div>` : ""; };
  $("#page").innerHTML = `<h1>Learn Dota 2</h1><p class="sub">A short course for someone new, with real numbers from ranked games at every medal.</p>
    ${L.focus ? `<div class="banner violet"><span><b>Work on this next:</b> ${esc(L.focus.text)}</span><button class="btn" onclick="document.getElementById('les-${L.focus.lesson}').scrollIntoView({behavior:'smooth'})">Show me</button></div>` : L.games ? "" : `<div class="banner"><span>Play a game and this page starts comparing your numbers with each medal.</span></div>`}
    ${L.lessons.map((l, i) => `<div class="panel mt" id="les-${l.id}"><h2>${i + 1}. ${esc(l.title)}</h2>${l.text.map((t) => `<p>${esc(t)}</p>`).join("")}${l.metric ? bench(l.metric) : ""}</div>`).join("")}
    <div class="mt">${dotaCompare(L)}</div>`;
}
async function pageDotaProfile() {
  const v = await dotaReady(); if (!v) return;
  const p = v.profile; const s = await api("dota_stats");
  const tile = (x, k) => `<div class="tile"><div class="v num">${x}</div><div class="k">${k}</div></div>`;
  const head = p.ranked ? `<div class="row gap6" style="align-items:baseline"><div style="font-size:30px;font-weight:800;color:${MEDAL_COLOR[p.medal]}">${esc(p.medal_name)}</div><div class="muted num">${p.mmr} MMR</div></div>`
    : `<div style="font-size:26px;font-weight:800">Uncalibrated</div><div class="muted">${p.placements_total - p.placements_left} of ${p.placements_total} placement games played</div>`;
  $("#page").innerHTML = `<div class="panel red cut mb"><div class="small muted">Dota 2 profile</div><h1 style="margin:2px 0 6px">${esc(p.name)}</h1>${head}
      <div class="tiles mt">${tile(p.rank ? "#" + p.rank : "–", p.rank ? "of " + p.ranked_players + " ranked" : "rank")}${tile(`${p.wins}–${p.losses}`, "record")}${tile(pct(p.wins, p.losses), "win rate")}${tile(p.peak || "–", "peak MMR")}${tile(esc(p.role_name), "role")}</div></div>
    <div class="grid g2">${dotaSplit("Your heroes", "Hero", s.heroes)}<div class="panel"><h2>Last games</h2>${v.recent.length ? `<table><tbody>${dotaMatchRows(v.recent)}</tbody></table>` : `<div class="empty">No Dota games yet.</div>`}</div></div>`;
}
async function pageDotaBot(id) {
  const b = await api("dota_bot?id=" + (+id));
  const tile = (x, k) => `<div class="tile"><div class="v num">${x}</div><div class="k">${k}</div></div>`;
  const recent = b.recent.length ? `<table><thead><tr><th>Result</th><th>Hero</th><th class="r">MMR change</th><th class="r">Length</th><th class="r">When</th></tr></thead><tbody>${b.recent.map((g) => `<tr><td class="${g.won ? "win" : "loss"}"><b>${g.won ? "Win" : "Loss"}</b></td><td>${esc(g.hero_name)}</td>
      <td class="r num ${g.delta >= 0 ? "win" : "loss"}">${g.delta == null ? "placement" : signed(g.delta)}</td><td class="r small muted">${g.dur ? fmtDur(g.dur) : ""}</td><td class="r small muted">${ago(g.ts)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">No games yet.</div>`;
  const you = b.with_you.length ? `<table><tbody>${b.with_you.map((m) => `<tr class="click" onclick="go('dmatch/${m.id}')"><td>${m.side === "team" ? "On your team" : "Against you"}</td><td class="${m.outcome}"><b>${m.outcome === "win" ? "You won" : m.outcome === "loss" ? "You lost" : "No result"}</b></td><td class="r small muted">${ago(m.ts)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">You haven't played with or against ${esc(b.name)} yet.</div>`;
  $("#page").innerHTML = `<div class="panel red cut mb"><div class="small muted">Dota 2 · ${esc(b.role_name)} · ${b.in_game ? "in a game" : b.online ? "online" : "offline"}</div><h1 style="margin:2px 0 6px">${esc(b.name)}</h1>
      <div class="row gap6" style="align-items:baseline"><div style="font-size:26px;font-weight:800;color:${MEDAL_COLOR[b.medal_key] || "var(--text)"}">${esc(b.medal)}</div>${b.mmr == null ? "" : `<div class="muted num">${b.mmr} MMR</div>`}</div>
      <div class="tiles mt">${tile(b.rank ? "#" + b.rank : "–", "rank")}${tile(`${b.wins}–${b.losses}`, "record")}${tile(pct(b.wins, b.losses), "win rate")}${tile(b.peak || "–", "peak MMR")}</div>
      <div class="small muted mt8">Plays ${b.heroes.map((h) => esc(h.hero_name)).join(", ")}. Known for: ${esc(b.habit)}.</div>
      <div class="row mt">${b.friend === "friend" ? `<button class="btn red" onclick="go('dchat/w:${b.id}')">Whisper</button><button class="btn" id="binvite">Invite to party</button><button class="btn ghost" id="bremove">Remove friend</button>`
        : b.friend === "outgoing" ? `<span class="muted">Friend request sent</span>` : `<button class="btn red" id="badd">${b.friend === "incoming" ? "Accept friend request" : "Add friend"}</button>`}</div></div>
    <div class="grid g2"><div class="panel"><h2>Last ladder games</h2>${recent}</div><div class="panel"><h2>Games with you</h2>${you}</div></div>`;
  const act = (sel, what, msg) => { if ($(sel)) $(sel).onclick = async () => { try { await api("dota_social", { what, id: b.id }); if (msg) toast(msg); pageDotaBot(id); } catch (e) { toast(e.message); } }; };
  act("#badd", "request", "Friend request sent."); act("#bremove", "remove"); act("#binvite", "invite", "Invite sent. Their answer shows up in chat.");
}

/* ---------------------------------------------------------------- chat, friends, party: one set of pages for both games.
   Everyone in them is a bot from that game's ladder; it is all kept on this PC. */
const SOC = {
  dota: { api: "dota_social", chat: "dchat", friends: "dfriends", prof: "dbot/", title: "Dota 2", party: true, unread: 0, requests: 0, channel: "general", last: 0 },
  sc2: { api: "sc2_social", chat: "chat", friends: "bfriends", prof: "profile/", title: "StarCraft II", party: false, unread: 0, requests: 0, channel: "general", last: 0 },
};
const DS = SOC.dota; let socTimer = null;
async function socialPoll() {
  for (const G of Object.values(SOC)) { try { const v = await api(G.api); G.unread = v.unread - v.incoming.length; G.requests = v.incoming.length; } catch (e) { /* that game is not set up */ } }
  drawRail();
}
setInterval(() => { if (!["dchat", "dfriends", "chat", "bfriends"].includes((S.route || "").split("/")[0])) socialPoll(); }, 20000); setTimeout(socialPoll, 4000);
const stateDot = (st) => `<span class="on-dot ${st === "game" ? "game" : st === "offline" ? "" : "on"}" title="${st === "game" ? "In a game" : st === "party" ? "In your party" : st === "online" ? "Online" : "Offline"}"></span>`;
const socMedal = (G, f) => (G === SOC.dota ? (f.ranked ? medalText(f) : `<span class="lg-unranked">Placements ${f.wins + f.losses}/5</span>`) : `<span class="${f.ranked ? "" : "lg-unranked"}">${esc(f.medal)}</span>`);
async function pageChat(G, arg) {
  clearInterval(socTimer);
  if (G === SOC.dota && !(await dotaReady())) return;
  if (arg) G.channel = decodeURIComponent(arg);
  if (G.channel === "party" && !G.party) G.channel = "general";
  const v = await api(G.api + "?channel=" + encodeURIComponent(G.channel));
  const line = (m) => `<div class="cl ${m.sender === 0 ? "mine" : ""}"><span class="ct">${new Date(m.ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span> ${m.sender === 0 ? `<b class="cn me">${esc(m.name)}</b>` : `<a class="cn" href="#/${G.prof}${m.sender}">${esc(m.name)}</a>`}: ${esc(m.text)}</div>`;
  const th = v.threads.find((t) => t.channel === G.channel);
  const friend = G.channel.startsWith("w:") ? v.friends.find((f) => "w:" + f.id === G.channel) : null;
  const title = G.channel === "general" ? `General <span class="small muted">${v.online} online</span>` : G.channel === "party" ? `Party <span class="small muted">${v.party.length ? v.party.map((p) => esc(p.name)).join(", ") : "nobody yet"}</span>`
    : `${friend ? stateDot(friend.state) : ""}${esc((th || friend || {}).name || "Whisper")}`;
  const chan = (k, label, n) => `<a class="chan ${G.channel === k ? "on" : ""}" href="#/${G.chat}/${encodeURIComponent(k)}">${label}${n ? `<span class="tag">${n}</span>` : ""}</a>`;
  const whisperable = v.friends.filter((f) => !v.threads.some((t) => t.id === f.id));
  $("#page").innerHTML = `<div class="row spread"><h1>${G.title} chat</h1><button class="btn" onclick="go('${G.friends}')">${G === SOC.sc2 ? "Bot friends" : "Friends"}${v.incoming.length ? ` <span class="badge red">${v.incoming.length}</span>` : ""}</button></div>
    <p class="sub">Everyone here is a bot from your ${G.title} ladder. What they say is scripted from their mood and record, and it all stays on this PC${G === SOC.sc2 ? ": your real friends on the shared ladder don't see it" : ""}.</p>
    <div class="chat"><div class="chans">${chan("general", "General")}${G.party ? chan("party", "Party" + (v.party.length ? " (" + v.party.length + ")" : "")) : ""}
      <div class="navh" style="padding-left:12px">Whispers</div>${v.threads.map((t) => chan(t.channel, stateDot(t.state) + esc(t.name), t.unread)).join("") || ""}${whisperable.map((f) => chan("w:" + f.id, stateDot(f.state) + esc(f.name))).join("")}
      ${v.threads.length + whisperable.length ? "" : `<div class="small muted" style="padding:6px 12px">Add a friend to whisper them.</div>`}</div>
      <div class="cmain"><div class="chead">${title}</div><div class="clog" id="clog">${v.messages.map(line).join("") || `<div class="empty">Nothing here yet.</div>`}</div>
      <form class="cform" id="cform"><input type="text" id="cin" maxlength="300" autocomplete="off" placeholder="${G.channel === "party" && !v.party.length ? "Invite a friend to your party first" : "Say something"}"><button class="btn red">Send</button></form></div></div>`;
  const log = $("#clog"); log.scrollTop = log.scrollHeight;
  G.last = v.messages.length ? v.messages[v.messages.length - 1].id : 0;
  api(G.api, { what: "seen", channel: G.channel }).then(socialPoll).catch(() => {});
  const more = async () => {
    if ((S.route || "").split("/")[0] !== G.chat) return clearInterval(socTimer);
    const n = await api(`${G.api}?channel=${encodeURIComponent(G.channel)}&after=${G.last}`);
    if (!n.messages.length || !$("#clog")) return;
    const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    if (!G.last) log.innerHTML = "";
    log.insertAdjacentHTML("beforeend", n.messages.map(line).join("")); G.last = n.messages[n.messages.length - 1].id;
    if (stick) log.scrollTop = log.scrollHeight;
    api(G.api, { what: "seen", channel: G.channel }).catch(() => {});
  };
  socTimer = setInterval(() => more().catch(() => {}), 2500);
  $("#cform").onsubmit = async (e) => { e.preventDefault(); const t = $("#cin").value.trim(); if (!t) return; $("#cin").value = ""; try { await api(G.api, { what: "say", channel: G.channel, text: t }); await more(); } catch (err) { toast(err.message); } };
  $("#cin").focus();
}
async function pageBotFriends(G) {
  clearInterval(socTimer);
  if (G === SOC.dota && !(await dotaReady())) return;
  const v = await api(G.api); G.requests = v.incoming.length; drawRail();
  const who = (f) => `<a href="#/${G.prof}${f.id}"><b>${esc(f.name)}</b></a> <span class="small muted">${esc(f.role_name)}</span>`;
  const btn = (what, id, label, cls) => `<button class="btn ${cls || ""}" data-w="${what}" data-id="${id}">${label}</button>`;
  const inc = v.incoming.map((f) => `<tr><td>${stateDot(f.state)}${who(f)}</td><td>${socMedal(G, f)}</td><td class="muted">"${esc(f.note || "add me")}"</td><td class="r">${btn("accept", f.id, "Accept", "red")} ${btn("decline", f.id, "Decline", "ghost")}</td></tr>`).join("");
  const party = v.party.map((f) => `<tr><td>${stateDot("party")}${who(f)}</td><td>${socMedal(G, f)}</td><td class="r">${btn("kick", f.id, "Remove", "ghost")}</td></tr>`).join("");
  const fr = v.friends.map((f) => `<tr><td>${stateDot(f.state)}${who(f)}</td><td>${regionTag(f.region)}</td><td>${socMedal(G, f)}</td>
      <td class="small muted">${f.state === "game" ? "In a game" + (G.party ? ", about " + f.mins + " min left" : "") : f.state === "party" ? "In your party" : f.state === "online" ? "Online" : "Offline"}</td>
      <td class="r"><button class="btn" onclick="go('${G.chat}/w:${f.id}')">Whisper</button> ${G.party && f.state === "online" ? btn("invite", f.id, "Invite", "red") : ""} ${btn("remove", f.id, "Remove", "ghost")}</td></tr>`).join("");
  $("#page").innerHTML = `<div class="row spread"><h1>${G.title} ${G === SOC.sc2 ? "bot friends" : "friends"}</h1><button class="btn" onclick="go('${G.chat}')">Chat</button></div>
    <p class="sub">Add anyone from the ladder (open their profile and press Add friend). People you play sometimes add you.${G.party ? " A party of friends is on your team in your next game." : " These are the ladder's bots; your real friends are on the Friends page."}</p>
    ${inc ? `<div class="panel mb"><h2>Friend requests</h2><table><tbody>${inc}</tbody></table></div>` : ""}
    ${G.party ? `<div class="panel mb"><div class="row spread"><h2 style="margin:0">Your party <span class="small muted">${v.party.length} of ${v.max_party}</span></h2>${v.party.length ? `<span><button class="btn" onclick="go('${G.chat}/party')">Party chat</button> ${btn("leave", 0, "Disband", "ghost")}</span>` : ""}</div>
      ${party ? `<table class="mt8"><tbody>${party}</tbody></table>` : `<div class="empty">Invite an online friend. They take a seat on your team when you find a match.</div>`}</div>` : ""}
    <div class="panel"><h2>Friends <span class="small muted">${v.friends.filter((f) => f.state !== "offline").length} of ${v.friends.length} online</span></h2>${fr ? `<table><tbody>${fr}</tbody></table>` : `<div class="empty">No friends yet. Find someone on the ladder or say hi in <a href="#/${G.chat}/general">general chat</a>.</div>`}
      ${v.outgoing.length ? `<div class="small muted mt8">Waiting for an answer from: ${v.outgoing.map((f) => esc(f.name)).join(", ")}</div>` : ""}</div>`;
  $("#page").onclick = async (e) => { const b = e.target.closest("button[data-w]"); if (!b) return; try { await api(G.api, { what: b.dataset.w, id: +b.dataset.id }); if (b.dataset.w === "invite") toast("Invite sent. Their answer shows up in chat."); pageBotFriends(G); } catch (err) { toast(err.message); } };
  socTimer = setInterval(() => { if (S.route === G.friends && !document.querySelector("button:hover")) pageBotFriends(G); else if (S.route !== G.friends) clearInterval(socTimer); }, 15000);
}
const pageDotaChat = (arg) => pageChat(SOC.dota, arg), pageDotaFriends = () => pageBotFriends(SOC.dota);
const pageSc2Chat = (arg) => pageChat(SOC.sc2, arg), pageSc2BotFriends = () => pageBotFriends(SOC.sc2);
// a bot's StarCraft II profile gets the friend buttons too
async function sc2FriendBar(id) {
  if (!(+id > 0)) return;
  try {
    const st = await api("sc2_social?bot=" + (+id)); if (!st.bot || !$("#page") || S.route.split("/")[0] !== "profile") return;
    const bar = document.createElement("div"); bar.className = "row mb"; bar.id = "sfbar";
    bar.innerHTML = st.friend === "friend" ? `<button class="btn red" onclick="go('chat/w:${+id}')">Whisper</button><button class="btn ghost" id="sfremove">Remove friend</button>`
      : st.friend === "outgoing" ? `<span class="muted">Friend request sent</span>` : `<button class="btn red" id="sfadd">${st.friend === "incoming" ? "Accept friend request" : "Add friend"}</button>`;
    if ($("#sfbar")) $("#sfbar").remove();
    $("#page").prepend(bar);
    const act = (sel, what, msg) => { if ($(sel)) $(sel).onclick = async () => { try { await api("sc2_social", { what, id: +id }); if (msg) toast(msg); sc2FriendBar(id); } catch (e) { toast(e.message); } }; };
    act("#sfadd", "request", "Friend request sent."); act("#sfremove", "remove");
  } catch (e) { /* no chat on this ladder yet */ }
}

/* ---------------------------------------------------------------- Dota 2 cups */
async function pageDotaCups() {
  if (!(await dotaReady())) return;
  const v = await api("dota_cup"); const c = v.cup;
  const act = (what, then) => async () => { try { await api("dota_cup", { what }); then ? go(then) : pageDotaCups(); } catch (e) { toast(e.message); } };
  let body;
  if (!c) body = `<div class="panel red cut"><h2>Enter a cup</h2><p class="muted">Eight teams, single elimination, one game per round. Your team is you${v.party ? `, the ${v.party} in your party,` : ""} and ladder players near your level to fill the five. Your matches are real games in Dota; the others are decided from the teams' skill. Cup games don't move MMR.</p>
      <div class="row"><button class="btn red big" id="center">Enter</button>${v.party ? "" : `<span class="small muted">Want friends on your team? Invite them to your party first.</span>`}</div></div>`;
  else {
    const T = c.teams, nm = (i, w) => `<div class="bt ${T[i].mine ? "mine" : ""} ${w === i ? "won" : w != null ? "lost" : ""}">${esc(T[i].name)}</div>`;
    const cols = c.rounds.map((r) => `<div class="bcol"><div class="small muted mb">${r.name}</div>${r.matches.map((m) => `<div class="bm">${nm(m.a, m.winner)}${nm(m.b, m.winner)}</div>`).join("")}</div>`).join("");
    const mine = T.find((t) => t.mine);
    const status = c.done ? `<div class="banner ${c.place === "Champion" ? "violet" : ""}"><span>${c.place === "Champion" ? "You won the cup." : "You went out: " + c.place + "."} ${c.champion && c.place !== "Champion" ? esc(c.champion) + " took it." : ""}</span><button class="btn red" id="cleave">Done</button></div>`
      : `<div class="banner violet"><span>${v.waiting ? `Your ${c.rounds[c.round].name.toLowerCase()} is ready.` : "Waiting for the round."}</span>${v.waiting ? `<button class="btn red" id="cplay">Play it</button>` : ""}<button class="btn ghost" id="cquit">Leave the cup</button></div>`;
    body = `${status}<div class="panel mt"><div class="dbracket">${cols}</div></div>
      <div class="panel mt"><h2>${esc(mine.name)}</h2><div class="small muted">You, ${mine.players.map((p) => `<a href="#/dbot/${p.id}">${esc(p.name)}</a> (${esc(p.medal)})`).join(", ")}</div></div>`;
  }
  const hist = v.history.length ? `<table><tbody>${v.history.map((h) => `<tr><td><b class="${h.place === "Champion" ? "win" : ""}">${h.place}</b></td><td class="r small muted">${ago(h.ts)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">No cups played yet.</div>`;
  $("#page").innerHTML = `<h1>Dota 2 tournaments</h1><p class="sub">${v.trophies ? v.trophies + " cup" + (v.trophies === 1 ? "" : "s") + " won. " : ""}A cup can be entered any time.</p>${body}<div class="panel mt" style="max-width:520px"><h2>Your cups</h2>${hist}</div>`;
  if ($("#center")) $("#center").onclick = act("enter"); if ($("#cplay")) $("#cplay").onclick = act("play", "dota"); if ($("#cleave")) $("#cleave").onclick = act("leave");
  if ($("#cquit")) $("#cquit").onclick = () => { if (confirm("Leave the cup? That counts as going out in this round.")) act("leave")(); };
}

/* ---------------------------------------------------------------- Dota 2 teams and organizations */
const teamRoster = (t) => t.players.map((p) => `<tr><td class="small muted">${esc(p.role)}</td><td>${p.me ? `<b style="color:var(--red2)">${esc(p.name)}</b> <span class="badge red">you</span>` : `<a href="#/dbot/${p.id}"><b>${esc(p.name)}</b></a>`}</td><td class="r small muted">${esc(p.medal)}</td></tr>`).join("");
const teamRecent = (t) => (t.recent && t.recent.length ? `<table><tbody>${t.recent.map((r) => `<tr><td class="${r.won ? "win" : "loss"}"><b>${r.won ? "Win" : "Loss"}</b></td><td>vs ${esc(r.opp)}</td><td class="small muted">${r.league ? "league" : "team match"}${r.mine ? ", you played" : ""}</td><td class="r small muted">${ago(r.ts)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">No matches yet.</div>`);
async function pageDotaTeams() {
  if (!(await dotaReady())) return;
  const v = await api("dota_teams"); const m = v.mine;
  const act = (what, extra, then) => async () => { try { await api("dota_teams", Object.assign({ what }, extra || {})); then ? go(then) : pageDotaTeams(); } catch (e) { toast(e.message); } };
  const offers = v.offers.map((o) => `<div class="banner violet"><span><b>${o.tier === "T1" ? "Call-up" : "Trial offer"}:</b> ${esc(o.text)}</span><button class="btn red" data-join="${o.id}">Accept</button><button class="btn ghost" data-decline="${o.id}">Decline</button></div>`).join("");
  const league = (tier, title) => `<div class="panel"><h2>${title}</h2><table><thead><tr><th>#</th><th>Team</th><th class="r">Played</th><th class="r">Points</th><th class="r">Rating</th></tr></thead><tbody>${v.leagues[tier].map((t, i) => `<tr class="click ${t.mine ? "me" : ""}" onclick="go('dteam/${t.id}')"><td class="num">${i + 1}</td><td><b>${esc(t.name)}</b> <span class="small muted">${esc(t.tag)}</span></td><td class="r num">${t.played}</td><td class="r num"><b>${t.pts}</b></td><td class="r num muted">${t.rating}</td></tr>`).join("")}</tbody></table></div>`;
  let mine;
  if (m) {
    const fx = (v.fixtures || []).map((f) => `<tr><td>${esc(f.league)}</td><td>vs <a href="#/dteam/${f.opp_id}"><b>${esc(f.opp)}</b></a></td><td class="r">${f.done ? `<span class="muted">played</span>` : `<button class="btn red" data-fx="${f.i}">Play</button>`}</td></tr>`).join("");
    mine = `<div class="grid g2"><div class="panel red cut"><div class="small muted">${esc(m.tier_name)}${m.org ? " · " + esc(m.org) : ""}</div><h1 style="margin:2px 0 6px">${esc(m.name)} <span class="small muted">${esc(m.tag)}</span></h1>
        <div class="tiles"><div class="tile"><div class="v num">${m.rating}</div><div class="k">team rating</div></div><div class="tile"><div class="v num">${m.wins}–${m.losses}</div><div class="k">record</div></div><div class="tile"><div class="v num">${m.my_wins}–${m.my_games - m.my_wins}</div><div class="k">with you</div></div>${m.tier === "open" ? "" : `<div class="tile"><div class="v num">${m.pts}</div><div class="k">league points</div></div>`}</div>
        <table class="mt"><tbody>${teamRoster(m)}</tbody></table>
        <div class="row mt"><button class="btn red big" id="tplay">Team queue</button><button class="btn ghost" id="tleave">Leave the team</button></div>
        ${m.seat_ok ? "" : `<div class="small loss mt8">Your role on the Play page doesn't match your seat here. Change it back to play team games.</div>`}
        <div class="small muted mt8">Team queue: the same four teammates against another ${m.tier === "open" ? "open" : "league"} team. It moves your team's rating, not your MMR.</div></div>
      <div><div class="panel mb"><h2>This week${m.tier === "open" ? "" : " in the " + esc(m.tier_name)}</h2>${fx ? `<table><tbody>${fx}</tbody></table><div class="small muted mt8">A league match you don't play before Monday is played by your stand-in.</div>` : `<div class="empty">${m.tier === "open" ? "Open teams have no league. Use team queue." : "Your league matches start next Monday."}</div>`}</div>
        <div class="panel"><h2>Recent matches</h2>${teamRecent(m)}</div></div></div>`;
  } else mine = `<div class="panel"><h2>Find a team</h2><p class="muted">Open teams near your level. Join one and team queue gives you the same four teammates every game. Pro teams can't be joined: they scout the ladder and send an offer when you're high enough on it.</p>
      <table><thead><tr><th>Team</th><th>Players</th><th class="r">Average MMR</th><th class="r">Rating</th><th></th></tr></thead><tbody>${v.open.map((t) => `<tr><td><a href="#/dteam/${t.id}"><b>${esc(t.name)}</b></a> <span class="small muted">${esc(t.tag)}</span></td><td class="small muted">${t.players.map((p) => esc(p.name)).join(", ")}</td><td class="r num">${t.avg}</td><td class="r num muted">${t.rating}</td><td class="r"><button class="btn red" data-join="${t.id}">Join</button></td></tr>`).join("")}</tbody></table></div>`;
  $("#page").innerHTML = `<h1>Dota 2 teams</h1><p class="sub">Season ${v.season}, week ${v.week} of ${v.weeks}. Twelve organizations run a Pro League roster and a Challengers League academy. ${v.champions.length ? "Last champions: " + v.champions.slice(-1).map((c) => esc(c.T1 || "?") + " (Pro), " + esc(c.T2 || "?") + " (Challengers)").join("") + "." : ""}</p>
    ${offers}${mine}<div class="grid g2 mt">${league("T1", "Pro League")}${league("T2", "Challengers League")}</div>`;
  $("#page").onclick = (e) => { const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.join) act("join", { id: +b.dataset.join })(); else if (b.dataset.decline) act("decline", { id: +b.dataset.decline })(); else if (b.dataset.fx) act("play", { fixture: +b.dataset.fx }, "dota")(); };
  if ($("#tplay")) $("#tplay").onclick = (e) => { e.stopPropagation(); act("play", {}, "dota")(); };
  if ($("#tleave")) $("#tleave").onclick = (e) => { e.stopPropagation(); if (confirm("Leave " + m.name + "?")) act("leave")(); };
}
async function pageDotaTeam(id) {
  const t = (await api("dota_teams?id=" + (+id))).team;
  $("#page").innerHTML = `<div class="row mb"><button class="btn" onclick="go('dteams')">All teams</button></div><div class="grid g2"><div class="panel red cut"><div class="small muted">${esc(t.tier_name)}${t.org ? " · " + esc(t.org) : ""}</div><h1 style="margin:2px 0 6px">${esc(t.name)} <span class="small muted">${esc(t.tag)}</span></h1>
      <div class="tiles"><div class="tile"><div class="v num">${t.rating}</div><div class="k">team rating</div></div><div class="tile"><div class="v num">${t.wins}–${t.losses}</div><div class="k">record</div></div>${t.tier === "open" ? "" : `<div class="tile"><div class="v num">${t.pts}</div><div class="k">league points</div></div>`}</div>
      <table class="mt"><tbody>${teamRoster(t)}</tbody></table></div><div class="panel"><h2>Recent matches</h2>${teamRecent(t)}</div></div>`;
}

/* ---------------------------------------------------------------- StarCraft II organizations */
async function pageSc2Orgs() {
  const v = await api("sc2_orgs");
  const act = (what) => async () => { try { await api("sc2_orgs", { what }); pageSc2Orgs(); } catch (e) { toast(e.message); } };
  const who = (w) => (w.me ? `<b style="color:var(--red2)">${esc(w.name)}</b> <span class="badge red">you</span>` : `<a href="#/profile/${w.id}"><b>${esc(w.name)}</b></a> <span class="small muted">${esc(w.league)}</span>`);
  const offer = v.offer ? `<div class="banner violet"><span><b>${v.offer.tier === "t1" ? "Call-up" : "Trial offer"}:</b> ${esc(v.offer.text)}</span><button class="btn red" id="oyes">Accept</button><button class="btn ghost" id="ono">Decline</button></div>` : "";
  const mine = v.me ? `<div class="panel red cut mb"><div class="small muted">Your contract</div><h1 style="margin:2px 0 6px">${esc(v.me.org)} <span class="small muted">${esc(v.me.tag)}</span></h1>
      <div class="muted">${v.me.tier === "t1" ? "Main roster, Pro League" : "Academy, Challengers"} since ${dateStr(v.me.since)}.</div><div class="row mt"><button class="btn ghost" id="oleave">Leave the org</button></div></div>`
    : `<div class="panel mb"><h2>No contract</h2><p class="muted" style="margin:0">${v.tier === "t2" ? "Challengers is open to you, so the academies are watching. An offer comes to your inbox and shows up here." : v.tier === "t1" ? "You're a pro. A main roster will call." : "Orgs scout the Challengers circuit. Reach Diamond in an act to open Challengers and an academy will get in touch."}</p></div>`;
  $("#page").innerHTML = `<h1>Organizations</h1><p class="sub">Eight orgs sign the circuit's players: two pros on the main roster, two Challengers in the academy. ${v.circuit_started ? "" : "The pro circuit hasn't started yet, so for now they hold the top of the ladder. "}A contract is a tag and a team; it never changes a rating.</p>
    ${offer}${mine}<div class="grid g2">${v.orgs.map((o) => `<div class="panel"><h2>${esc(o.name)} <span class="small muted">${esc(o.tag)}</span></h2>
      <div class="small muted">Main roster</div><div class="mb">${o.main.map(who).join("<br>") || `<span class="muted">open seats</span>`}</div>
      <div class="small muted">Academy</div><div>${o.academy.map(who).join("<br>") || `<span class="muted">open seats</span>`}</div></div>`).join("")}</div>`;
  if ($("#oyes")) $("#oyes").onclick = act("accept"); if ($("#ono")) $("#ono").onclick = act("decline");
  if ($("#oleave")) $("#oleave").onclick = () => { if (confirm("Leave " + v.me.org + "?")) act("leave")(); };
}
