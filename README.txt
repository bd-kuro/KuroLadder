KuroLadder 1.0
==============
A private StarCraft II ranked ladder against 1,000 bots that play, tilt and type like people.

START
  1. You need StarCraft II installed (the free Starter Edition is enough) and to have opened it once.
  2. Unzip this folder anywhere.
  3. Double-click  KuroLadder.bat
     The app opens in its own window. Pick a name, race and rough league, then press Find match.

Nothing else to install. Python and everything the bots need are inside the "runtime" folder.
The app works offline and never talks to the internet.

WHAT HAPPENS WHEN YOU PRESS FIND MATCH
  - The bot's copy of StarCraft II starts first as a small, muted window that stays behind everything.
  - Your game then starts in true fullscreen with your normal StarCraft II settings and hotkeys.
  - When the game ends, the app shows a score screen. Your StarCraft II window stays open so you can
    look around; it closes when you start the next game (or turn that off in Settings).
  - Every replay is saved with its date and result. Matches > "Open the replays folder".

THE LADDER
  - Episode 1, Act 1: everybody, bots included, starts unranked. Five placement games, each worth 300 to 500
    MMR, then your league is simply your MMR. Cross a line and you move up or down straight away.
  - After placements a game moves you at least 50 MMR when the opponent is within two ranks of you
    (25 when they are further away). Three or more wins or losses in a row make each game count for
    more: +15% a game, up to +60%.
  - Leagues are shares of the ladder, not fixed MMR numbers: Masters is the top 11% (the best 50 are
    Grandmaster), then Diamond 21%, Platinum 15%, Gold 15%, Silver 18%, Bronze 20%. The lines move
    with the ladder and are worked out again every hour. The ladder gets stronger as everyone
    improves, so the same league takes more skill later on.
  - Bot games are simulated in real time. A bot game lasts as long as a real one, and the ladder keeps
    moving while the app is closed (it catches up from the clock when you open it again).
  - Acts and episodes. An act is a calendar month and ends in a soft reset: every MMR moves a quarter
    of the way back to the start and the five placement games are worth a third as much (100 to 167).
    Every third act opens a new episode: a hard reset, everyone back on the starting MMR, full-size
    placements (300 to 500).
  - The first day of an act is busy: bots play far more than usual to get their rank back.
  - Bots have a hidden skill rating that decides how they play. Their MMR moves on results only, the
    same as yours. Skill is unlocked by playing (most bots need an act or two to get near their
    ceiling, a few prodigies are much faster), dips while a bot reworks something, slips after
    three days without a game, and drops on a long losing streak or a bad week. Resets never touch it.
  - Tournaments: the casual Kuro Cup (8 players, any time) and the pro circuit:
      Challengers (tier 2) opens once your best MMR this act reaches Diamond. Enter one Challengers
        Open a week; the top 4 in the Challengers standings at the act's end move up.
      Pro League (tier 1): 16 pros, bots at first. A bracket every Saturday at 20:00; the bottom 4
        at the act's end drop to Challengers. Pros wear a gold crest next to their name.
      Kuro World Cup: once an episode, in its last act's final 7 days, the 16 pros play for it.

PROFILE AND PROGRESS (shared ladder)
  - XP from every rated game: 100 for playing, 60 for a win, up to 60 for time played, 40 for a
    placement game, 100 for your first win of the day. One account level, and a level for each race.
  - 31 achievements. Some unlock a title you can wear under your name (pick it on your Profile page).
    Act titles ("E1 A2 Diamond 1"), tournament titles ("E1 A2 Challengers Champion", "E1 KWC Champion")
    and pro titles ("E1 A2 T1 Pro") can be worn too.
  - The best league you reach in each act is kept as that act's badge.
  - Trophies are drawn by tournament: Kuro Cup, Challengers, Pro League and Kuro World Cup each have
    their own shape, and the metal shows where you finished. They sit on the trophy shelf on your profile.
  - Profile picture: Profile > Add a picture. PNG, JPEG, WebP or GIF. Still pictures are cropped
    square and shrunk to 256 pixels; a GIF up to 1 MB is kept as it is, so it still moves.

NICE TO KNOW
  - Settings > App window: pick Brave, Chrome or Edge for the app window, and make a desktop
    shortcut with the KuroLadder icon (pin that shortcut, not the open window).
  - Settings > Discord channel: paste a channel webhook link and your ranked results post there.
  - Settings > Run a 45-second test game: checks fullscreen, hotkeys and sound. Records nothing.

WHERE YOUR STUFF IS
  Your ladder, replays and logs:   %LOCALAPPDATA%\KuroLadder
  (Settings has buttons that open those folders.) Unzipping a newer KuroLadder keeps your progress.
  To start over from nothing, close the app and delete that folder.

IF SOMETHING GOES WRONG
  - "StarCraft II was not found": Settings > type the folder StarCraft II is installed in.
  - The game does not start: Settings > Logs folder > match_runner.log has the reason.
  - The app window does not open: run "KuroLadder (show errors).bat" and read what it prints.
  - Windows may ask whether to run the .bat the first time. Choose "More info" > "Run anyway".

The fonts in the app are Dela Gothic One and Zen Kaku Gothic New (SIL Open Font License).
StarCraft II is a trademark of Blizzard Entertainment. This is a fan-made practice tool and is not
affiliated with or endorsed by Blizzard. The 20 maps are ladder maps from the SC2 AI Arena map packs;
switch maps on and off in Settings, or drop more .SC2Map files into the maps folder.
