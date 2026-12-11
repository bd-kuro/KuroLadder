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
  - League lines are Korea's: Silver 2080, Gold 2600, Platinum 2960, Diamond 3400, Masters 4680.
  - Bot games are simulated in real time. A bot game lasts as long as a real one, and the ladder keeps
    moving while the app is closed (it catches up from the clock when you open it again).
  - Acts and episodes. An act is a calendar month and ends in a soft reset: every MMR moves a quarter
    of the way back to the start and the five placement games are worth a third as much (100 to 167).
    Every third act opens a new episode: a hard reset, everyone back on the starting MMR, full-size
    placements (300 to 500).
  - Grandmaster is the top 50 players at 5300 MMR or more.
  - The first day of an act is busy: bots play far more than usual to get their rank back.
  - Bots have a hidden skill rating that decides how they play; MMR is only the visible number. Skill
    is unlocked by playing (most bots need an act or two to get near their ceiling, a few prodigies
    are much faster), slips after three days without a game, and drops on a long losing streak.
    Resets never touch it.
  - Tournaments: Kuro Cup (8 players), Kuro Major (16), and Pro Cups for Grandmasters.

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
