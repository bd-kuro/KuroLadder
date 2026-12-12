"""The Dota ladder's chat, friends and party: the lines Dota players say, and where the people come from."""

import time

from ..social import SocialBase

GENERAL = {
    "lfg": ["LF1M {role} for ranked, be chill", "need a pos {pos} who can actually play pos {pos}", "any {role} want to queue? {medal} here",
            "duo? i play {role}, mostly {hero}", "LFP. I ward. I stack. I do not flame. Much.", "looking for a carry who farms faster than my grandma",
            "3 stack needs 2, no mic no problem, no brain is a problem"],
    "win": ["{hero} is free MMR right now, don't tell anyone", "EZ +{delta}. {hero} diff.", "finally out of the trench. for today.",
            "that's {streak} in a row. I am him.", "carried a 0-9 mid and still won. put that on my tombstone", "calibration went great, thanks for asking",
            "gg wp to the enemy {hero}, that was a real game", "won a 62 minute game with one rax left. my hands are shaking"],
    "loss": ["how is my mid {deaths} deaths at 10 minutes. HOW.", "-{delta} because someone wanted to jungle from level 1", "this game is dead (queueing again)",
             "lost to a {hero} who never left the fountain area of MY base", "team had 0 wards all game. zero. I checked the replay.",
             "that's {streak} losses. taking a walk. brb in 4 minutes.", "who balanced this patch. show yourself.", "my carry bought two battlefuries. two.",
             "report system does nothing, change my mind", "I'm not tilted. you're tilted."],
    "banter": ["is it true everyone started at the same MMR? who's on top right now", "anyone else's placements a coin flip", "new ladder who dis",
               "{region} servers are fine, {other} players are just built different (worse)", "reminder to buy a TP scroll. yes you.",
               "roshan at 4 minutes with a full team wipe, classic", "what's the best hero to climb with rn", "does anyone actually read the patch notes",
               "pos 5 players are the only reason any of you have MMR", "queue times are fast tonight", "how many games till your medal shows? I'm at {games}",
               "is {hero} bugged or am I just bad", "smoke at 12 min wins games. nobody listens.", "I have 300 hours in demo mode and it shows (it doesn't)",
               "mute all at minute zero, climb 500 MMR. trust.", "who's the {top} guy at rank 1? does he sleep"],
    "tilted": ["I swear every support in this bracket is allergic to wards", "uninstalling. (after one more)", "why do I do this to myself",
               "if you pick {hero} into me again I'm coming to your house", "four cores and a dream"],
}
REPLY = [
    (r"\b(hi|hello|hey|yo|sup|whats up|what's up)\b", ["yo", "sup {me}", "hey", "o/", "sup", "evening"]),
    (r"\b(lf|lfg|lfp|party|duo|stack|anyone (want|wanna)|queue|q up)\b", ["what role?", "inv me after this game", "i'm down, add me", "what medal", "I can pos {pos}", "only if you buy wards"]),
    (r"\b(gg|won|win|climb|rank(ed)? up|placed)\b", ["gz", "nice", "grats", "W", "boosted (jk)", "what hero"]),
    (r"\b(lost|lose|losing|tilt|trash|throw|feeder|feed)\b", ["unlucky", "we've all been there", "next one", "mute and move on", "sounds like a you problem lol", "F"]),
    (r"\b(noob|bad|dogwater|garbage|ez|easy)\b", ["says the {medal_me}", "1v1 mid then", "big talk", "lol ok", "post your winrate"]),
    (r"\b(best|good|strong|op|broken|meta)\b.*\?|what (hero|should)", ["{hero} if you can last hit", "just spam one hero", "anything with a stun", "{hero}. not even close.", "whatever you have fun on, MMR is fake"]),
    (r"\?", ["depends", "yes", "no", "ask again after my game", "nobody knows", "probably"]),
]
REPLY_DEFAULT = ["lol", "real", "true", "who asked", "based", "ok", "facts", "lmao", "this", "nah"]
WHISPER_PLAY = r"\b(play|game|q|queue|party|duo|inv|invite|stack|join)\b"
WHISPER = {
    "play_yes": ["sure, inv me", "yeah send the invite", "down. inv", "ok one sec, invite me"],
    "play_busy": ["in a game rn, give me about {mins} min", "mid game, {mins} min", "can't, about {mins} min left on this one"],
    "play_off": ["not on right now, later", "afk, try me in a bit"],
    "greet": ["hey", "yo {me}", "sup", "what's up"],
    "default": ["lol", "haha fair", "true", "yeah", "you queueing tonight?", "how are placements going", "same honestly", "nice"],
    "open": ["up for a game?", "you on? need a {role_me}", "gg earlier", "saw you on the ladder, nice", "queue with me later, I'm tired of randoms",
             "that last one of mine was a disaster, don't look at my history"],
}
REQUEST_NOTE = ["gg, add me", "good game, you actually played your role", "wp, queue again sometime?", "you were the only one who bought wards", "nice {hero}, add me",
                "that was a fun one. friends?", "respect, even though you beat us"]
PARTY = {
    "join": ["here", "ready", "let's go", "o/", "ok I'm in, don't feed"], "busy": ["in a game, about {mins} min", "{mins} more min on this game, inv after"],
    "no": ["not tonight, sorry", "can't right now"], "win": ["gg wp", "EZ", "good stuff, again?", "nice {hero}", "we're cooking", "one more"],
    "loss": ["gg, unlucky", "my bad on that last fight", "we go again", "that draft was doomed", "next one's ours"],
    "found": ["ready", "gl hf", "don't die before the horn", "I call bounty runes"], "leave": ["gotta go, gg", "last one for me, cya", "off for the night"],
}
ROLE_NAMES = {1: "carry", 2: "mid", 3: "offlane", 4: "soft support", 5: "hard support"}



class Social(SocialBase):
    GENERAL, REPLY, REPLY_DEFAULT, WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY = GENERAL, REPLY, REPLY_DEFAULT, WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY

    def __init__(self, ladder):
        self.L = ladder
        super().__init__(ladder.db)

    bots = property(lambda self: self.L.sim.bots)
    online_ids = property(lambda self: self.L.sim.sessions)
    busy_ids = property(lambda self: self.L.sim.busy)

    def kv(self, k, default=None):
        return self.L.kv(k, default)

    def set_kv(self, k, v):
        self.L.set_kv(k, v)

    def is_ranked(self, b):
        return self.L.sim.is_ranked(b)

    def row(self, b):
        return self.L._row(b)

    def top_name(self):
        top = self.L.sim.standings()[:1]
        return top[0]["name"] if top else "top"

    def me(self):
        from .ladder import medal_label
        p = self.L.player() or {}
        return dict(name=p.get("name") or "you", role=ROLE_NAMES.get(p.get("role", 2)),
                    label=medal_label(p.get("mmr", 0)) if p and not p.get("placements_left") else "uncalibrated guy")

    def fields(self, b):
        from .ladder import hero_name, medal_label
        return dict(role=ROLE_NAMES.get(b.get("role"), "core"), pos=b.get("role", 1), region=b.get("region", "NA"),
                    hero=hero_name(self.rng.choice(b["pool"])) if b.get("pool") else "Pudge",
                    medal=medal_label(b.get("mmr", 0)) if b and self.is_ranked(b) else "uncalibrated",
                    other=self.rng.choice([r for r in ("NA", "EU", "CN", "KR") if r != b.get("region")]))

    def mins_left(self, bid):
        for g in self.L.sim.live:
            if bid in g["r"] or bid in g["d"]:
                return max(1, int((g["end"] - time.time()) / 60) + 1)
        return 0

    def keep_online(self, bid):
        sim = self.L.sim
        sim.sessions[bid] = max(sim.sessions.get(bid, 0), time.time() + 3 * 3600)
        sim.ready.pop(bid, None)
