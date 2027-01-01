# Using Spot64

Play a game, see where it turned and practise a better move. You can also solve puzzles or study openings without playing a game first.

- [Install and start](#install-and-start)
- [Today](#today)
- [Your progress](#your-progress)
- [Play](#play)
- [Review](#review)
- [Train](#train)
- [Puzzles](#puzzles)
- [Library](#library)
- [Settings](#settings)
- [Keyboard, touch and screen readers](#keyboard-touch-and-screen-readers)
- [Your data](#your-data)

## Install and start

Download Spot64 from [GitHub Releases](https://github.com/spot64-chess/spot64/releases/latest), not from a test build. You do not need to install a chess engine separately. To run Spot64 from source or with Docker, follow [Get started](getting-started.md).

### Install on your OS

Before you bypass a warning, [verify the download and follow the steps for your system](getting-started.md#open-an-unsigned-installer-safely).

- **Mac with Apple silicon:** Open the `.dmg` and drag Spot64 into **Applications**. Eject the installer and open Spot64 from **Applications**. The app uses an ad-hoc signature, not an Apple Developer ID, and Apple has not notarised it. Allow the verified app once in **System Settings → Privacy & Security → Open Anyway**. Never turn Gatekeeper off for your whole Mac.
- **Windows x64:** Run the `-setup.exe` file and open Spot64 from the Start menu. You do not need administrator rights. The installer is unsigned. If SmartScreen stops the installer you verified, choose **More info → Run anyway**. Smart App Control offers no exception for one app.
- **Linux x64, AppImage:** Run `chmod +x /path/to/Spot64.AppImage`, then `/path/to/Spot64.AppImage`, using the path to your download. If your system does not support FUSE, use the Debian package instead.
- **Linux x64, Debian or Ubuntu:** Run `sudo apt install /path/to/spot64.deb`, using the full path to your download. You need administrator rights to install it. Then open Spot64 from your application menu.

### Open Spot64

You start on **Play**, without giving a name. Later visits open **Today**, unless your link opens another screen. If your saved player does not open, choose **Try again** or **Start as a new player**.

Find **Today**, **Play**, **Review**, **Train**, **Puzzles** and **Settings** on the left or along the bottom. Choose **Expand sidebar** for names or **Collapse sidebar** for icons. Close an overlay with Escape, a click outside or a navigation choice. Wide windows remember your choice. If a screen fails, choose **Reload screen**.

The desktop window opens in the centre the first time. After that, it opens at its last size and place. If you unplug a display, it fits on one that is still connected. A second launch brings the same window forward.

Use **Spot64 → Settings…** (⌘,) on a Mac or **File → Settings** on Windows and Linux. **View** changes the zoom or opens full screen. **Help** opens this guide or feedback. Close the window to quit, or choose **Quit Spot64** under **Spot64** on a Mac or **File** on Windows and Linux.

## Today

Choose **Play your first game** if you have no games yet. Otherwise, choose **Continue** for your unfinished game or **Review** for your latest saved game. The small board opens the same game.

Choose **Practise** when a move from one of your games is ready to retry. Choose **Solve** when there is a puzzle to start or finish. Choose **See more** under **Your progress** for your results.

## Your progress

On **Today**, choose **Your progress → See more**. See your puzzle rating and bot results. Compare **Accuracy in your games** by **Phase**, **Colour** or **Opening**. A missing figure does not mean zero. Open **How this works** for what counts.

<a id="transfer-measurement"></a>

These results do not prove that practice improves your play over the board. To see whether practice carries over to positions you have never seen, take the [two tests in Train](#test-what-changed). They replace an older test. Spot64 keeps the answers you gave in that one.

### Daily goal

Under **More progress → Daily goal**, see today's solves, your streak and **Day history**. Choose **Edit goal** and set **Puzzles and lessons to solve each day**. Choose **Save goal** to change tomorrow's goal.

Solve without hints to count towards the goal. For a lesson, only your first try counts. The same position counts once each day. A missed day breaks your streak when the day ends. This streak is different from **Streak** in Puzzles. Reaching your goal does not add to a rating.

### Your skills and what you know

Open **More progress → Your skills** for mistake rates per 100 of your moves. You see a likely range and how many moves and games count. Older or practised ideas can appear without a rate. Choose a link under **Where … showed up** to open the move in Review.

<a id="what-you-know"></a>

Open **What you know** for results by chess idea. See mistakes in your games, first tries at your lessons and first tries at new puzzles separately. Parts of an idea can have their own lines. Some puzzles cover two ideas at once. You see how many there are, but they give neither idea a figure. Open **Good moves** to see the moves in Review. **Ideas to practise** lists ideas without results of their own yet.

### Patterns and practice

Choose **Practise** beside **Your most frequent mistake** for a retry or a related theme. If neither is ready, the Daily puzzle may be unrelated. Open **Recurring pattern** to replay the moves. **See the cost of these moves** counts winning chances lost in scored moves, not every mistake.

**Before and after practice** compares online games around your first practice. Import games with their original dates. Use **See the games counted** and **Refresh** to check the totals. A lower rate does not prove that practice caused it.

Choose **Track my progress on** the named mistake to keep following it. **Practice progress** shows the tries and games that count. If a game blocks the count, choose **Resume or resign this game** or **Review the game awaiting analysis**. **Practice goal reached** means the mistake does not appear in the five games counted.

## Play

### Choose a level, colour and clock

Choose a **Bot level**, a colour under **Play as** and a **Time control**. Choose **Start game**. If you have no saved level or suggestion, you start at level 1. Spot64 remembers your choices and does not change your level. The level tells you how hard the bot plays, not your rating.

Choose **Untimed**, **1+0**, **3+2**, **5+0** or **10+5**. The numbers give starting minutes and seconds added per move. Only the side to move uses time. If you run out of time, you lose unless your opponent lacks mating material. In that case you draw. If you see zero first, wait for the result. Your clock keeps running when you leave, quit, lose your connection or ask for help.

### Make a move

Drag a piece, tap two squares or [type a move](#keyboard-touch-and-screen-readers). Choose a piece when your pawn promotes.

While the bot thinks, drag a piece to prepare your next move. It plays only if legal after the reply. Choose **Cancel premove**, press Escape on the board or right-click to cancel. You cannot prepare moves offline, while sending moves or while viewing a hint or coach question.

### Hints during play

Choose **Hint** for a square and a question. Ask again for an idea and a piece. The third hint can show three moves with arrows and reasons. Choose **Show line** to see the moves without playing them. Use **Return to game position** or **Close hints** to carry on. A hint needs a connection and counts even if you close it or take back a move.

### Take back or resign

Choose **Take back** to undo your last move and the bot's reply. You cannot take back moves with a clock or with **Coach questions** on. Choose **Resign**, then **Resign game** to end the game. Choose **Keep playing** if you change your mind.

### Tools

Open **Tools** beside the board. On a wide window it covers the moves without hiding the clocks or game actions. On a phone it opens over the game.

- Under **Check my moves**, choose up to three moves, then **Check moves**. You can play one of the checked moves.
- Turn on **Blunder guard** to check each move first. At a warning, choose **Cancel** for a different move or **Play anyway** to keep yours.
- **Position meters** compare both sides without suggesting a move. The arrows show changes in the live position, even when you look back. Clear **Show position meters** to hide them. They count as help only if you turn on **Count the meters as a hint**.
- **Coach questions** applies to your next game. Before the first game, find it under **More options**. Spot64 may pause after a clear mistake and ask you to find a better move.

Hints and checks can rule out good-move credit and bot results, even after cancelling or reloading. Move checks need a connection. If the board changes or the check expires, ask again.

![Play with Tools open, showing the Position meters and their options beside the board.](../assets/play-health-meters.png)

### Return to a game or start another

Return to **Play** to resume. Untimed offline moves can go through when you reconnect. If you cannot resume, choose **Open saved position**, then **Let the bot move** if it owes a reply. Do not replay a move Spot64 already accepted.

If older moves cannot go through, choose **Discard older moves…**. Confirm with **Discard older moves** to lose only those unsent moves from this game. Choose **Keep moves** to cancel.

After the game, choose **Review this game**, **Play again** with the same choices or **Change game settings**. Resigning an untimed game before the first move leaves no review.

## Review

### Find your games

**Review** opens **Your games**. Choose a game or narrow the list with **Find**, **Result**, **Lessons** or **Variant**, when available. Choose **Clear** to see all games.

### Import games

Open **Review → Import games**. Under **Import your game**, paste the moves in **PGN game text** or choose a PGN file. Pick **Your side**, then choose **Import PGN**. If you already have the game, choose **Open the saved game**.

Under **Import public online games**, choose **Lichess** or **Chess.com**. Enter the public **Username** and a whole **Number of games** from 1 to 50. Choose **Import online games**. You see how many games you added, already had or skipped because they were not standard chess. Choose **Review** beside a game to open it. Read [what the sites receive](#what-leaves-your-computer) before you import.

Choose **Analyse game** if needed. Replay or leave while Spot64 checks your moves. **Your mistakes** lists mistakes to practise as they become available.

<a id="move-by-move-game-review"></a>

### Read a review

Choose a move or graph point to see the position. The graph shows White's winning chances. A gap means no score. **Autoplay** uses **Replay speed**: **1×**, **2×** or **Auto**. **Auto** slows down and stops at important moves. A square marks an only move.

A star marks a retry. Select a plus to read about a good move. `?!`, `?` and `??` mark an inaccuracy, a mistake and a blunder. **Accuracy** counts only your checked moves. If your side is unknown, you see neither accuracy nor mistakes.

**Exact: winning → drawn** means your move lets the opponent draw. Exact results do not change accuracy or grades. You may see **Send this move’s positions to look up the result online**. Read [what this sends](#what-leaves-your-computer) before choosing it. **Exact (online)** shows the result. If the lookup fails, you can try again.

### Work on your mistakes

In **Your mistakes**, compare your move with the better move marked by the arrows. Choose **Play the line** or **See why**. For **Allowed checkmate**, the line shows how your opponent can mate.

<a id="when-a-mistake-says-provisional"></a>

A mistake or pattern can say **(provisional)** if the engine has not passed Spot64's check for that mistake. You can still practise it. See [which engines Spot64 checks](engines.md#which-engines-diagnoses-are-measured).

Choose **Retry** to play the position before your mistake. It counts as helped. **Train** asks again without showing the better move. Use **Hint**, **Show answer** or **Note what you planned** if needed. **Close retry** or **Finish retry** returns to the game.

### Review tools and win practice

Open **Review tools** (⋯) for the position you are looking at:

- **Explain my move** compares **You played** with **Better move**, if there is one. Open **Show moves on the board** to choose moves to replay. Choose **Before your move** for the starting position or **Return to game** to go back. With **Settings → Board → Experimental coach** on, you also see what a new coach says about the move.
- **Check missing moves** fills scores in an older review.
- **Play from here** opens a new game at this position. **Copy position (FEN)** copies the position. **Download game (PGN)** saves the moves.
- **Practise this win** starts practice from a checked winning position without changing the game. Choose a **Bot level** and **Start practice**. Reopen it at the same position for your result or **Continue win practice**.
- **Position health** compares both sides. **Show details** tells you what affects each meter. The meters can disagree with the score above them.
- **Delete game** removes the game for good. See [Delete games](#delete-games) before you confirm.

### Analysis board and variants

Choose **Analyse a position** to play either side. For another starting position, use **Analysis tools → Load position**, then **Load FEN**. A failed load leaves your board unchanged.

Select a suggested move to see the line up to it. Positive scores favour White. Negative scores favour Black. **M** means mate. Choose **Explain lines** for reasons. Select a line label to mark the moves and again to clear them. A new position clears the explanation.

Play a different move from an earlier position to add a variation. Under **Annotate**, add symbols or comments. **Promote** makes a variation the main line. **Delete** removes a move and its continuation. **Show win graph** plots scored positions. **Download game (PGN)** saves your variations too. See [when your analysis is cleared](#what-stays-on-your-computer).

Open **Position health** in **Analysis tools**, then choose **Show factors** to compare each side. You can turn it off for Review and Analysis in [Board settings](#board-appearance).

![Position health with factors expanded: White and Black have separate meters for king safety, material and other factors.](../assets/position-health.png)

Choose **Analysis tools → Choose variant** to open a board with different rules. You keep your moves on the **Standard** board. The other boards start again when you reopen them. In Crazyhouse, choose a piece under **Pieces in hand**, then choose where to drop it. In Three-check, look for **Checks to win**. Use **Legal moves** for choices, including drops. Suggested moves need an engine that supports the variant. You can still play through the moves without one. Imported variant games appear in **Your games**.

### Watch an example

Choose **Show on the board** to see the position a sentence describes. **Play example** shows the moves without changing your game. Use **Pause**, **Previous move**, **Next move**, **Continue** or **Replay** when available. At a key move, Spot64 can pause and name the marked pieces or squares. On a phone, the board scrolls into view. The controls stay at the bottom.

## Train

<a id="train-from-diagnosed-positions"></a>

### Your lessons

Open **Train → Your lessons** to find a better move from one of your games. **From your game** shows what you played and lets you **Open the game**. No lessons yet? Play or review a game.

Play a good move. A lesson on stopping mate asks you to prevent it, not delay it. Any move that keeps the best exact result counts when endgame tables check your answer. Choose **Try again** after a wrong move. **Hint** and **Skip** do not spend a try. **Last try.** warns you before your final attempt.

Compare your move with a better one using **Play the line** or **See why**. Choose **Show your try** to see your answer. **Return to position** leaves it unchanged. Choose **Next** or **Practise again** at the end. For your mistake counts, see [Your skills and what you know](#your-skills-and-what-you-know).

### Safe or blunder

Choose the better of two moves without moving a piece. You see the game and move number, but not which move you played. One answer ends the drill. You then see **Your game move** and **The good move**. The drill draws from the same tries as your other lessons.

### Test what changed

Before your first lesson, **Train** asks if you want to play some new positions first. Choose **Start the test** or **Skip the test**. You get it once, so skipping is final. The test has up to five parts, and a part takes about eight minutes. Find a good move in each position. You have one try, and Spot64 doesn't say whether it was right. You can leave and go on later. **Your lessons** and **Safe or blunder** wait until you finish or stop the test. Practise nothing else in between: an idea you practise during the test drops out of it.

About three weeks later, Spot64 can ask to **rest** some ideas you trained. Their lessons pause until the date shown, and your other lessons go on. **Your mistakes** in Puzzles leaves them out too. Open **Resting ideas** beside a lesson to see them or to choose **End the rest**. Then **Train** offers the second test, with new positions.

After the second test, **Your progress** shows both side by side under **Your two tests**. Spot64 names a change only when chance alone hardly explains it. One player's test is small, so it will often say that there isn't enough data. Choose **Go through the positions** to see every answer. The [method and its limits](evaluation/transfer-probes.md) are public.

<a id="study-the-foundations"></a>

### Foundations

Open **Foundations** from **Train** or **Library**. Start with any unit. Spot64 can suggest one for a recurring mistake. Wait for Spot64 to check the positions on first open or after an update.

Read the introduction and play the example. Choose **Start checkpoint**. Your first move counts and there are no hints. After each move, see the accepted answers and any reply. **Resume checkpoint** takes you to the next unanswered position.

If you do not pass, practise and try again from the date shown. A retry uses unseen positions. You can still practise when you run out of checkpoint positions.

**Save the path file** saves the lessons and positions, not your progress. The file includes the checkpoints and their answers. Do not read those answers before taking a checkpoint. You cannot add this file to **Community lesson packs**.

## Puzzles

**Puzzles** opens today's board or your unfinished puzzle. Your first move or request for help starts the attempt. If the library is empty, choose **Get puzzles** or, in a browser, **Get the desktop app**. See [Puzzle library](#puzzle-library) to add your own file.

The board marks your opponent's last move. Play the whole solution, including the right promotion piece. A different legal checkmate counts too. Your opponent replies after each correct move. Choose **Try again** or **Hint** to clear a wrong move.

**Hint** reveals a clue without using a try. Clues stay for that turn, even after a reload. The last hint can offer **Show solution line**. **Explain this move** shows a reply and counts as help in rated puzzles.

Choose **Review solution**, **Next puzzle** or **Practise again** after a miss. **Show solution** ends the attempt and opens the line. **Give up** under **How this works** ends it without the line. Either can cost rating or end a streak. Finish or give up before changing modes. Puzzle moves need a connection. If a move fails to go through, choose **Retry** before playing again.

### Daily

**Daily** mixes puzzles to revisit with new positions. Only new Daily puzzles count towards your puzzle rating. Solving without help raises it. A hinted solve, a failed attempt or giving up lowers it. **Puzzle solved** shows your result and any rating change. Puzzles you miss or solve with help can come back for review.

Lichess supplies the puzzles under CC0. Spot64 checks that their moves are legal. It does not check that each move is best. Your puzzle rating is not a chess or FIDE rating.

### Themes

Choose **Themes**, pick a **Theme** and choose **Start theme**. These puzzles do not change your rating or your review list. A puzzle you meet here cannot count as new in Daily later.

### Your mistakes

Choose **Your mistakes**, then **Retry move** beside the move you want to practise. If there are no mistakes ready, choose **Review a game**.

### Streak

Choose **Streak → Start streak**. Solve each puzzle without a hint to add to your streak. A hint, a miss that ends the attempt or giving up breaks it. You can make a wrong move and still solve before your tries run out. There is no clock. You see your current and best streak. If you see **Streak over**, choose **Start a new streak**. Daily and Themes do not change this streak.

## Library

Open **Train → Library** for another way to study.

### Opening Explorer

Choose **Opening Explorer**, then an opening. Play your own moves for both sides and try the tasks under **Missions**. The board tells you if you meet the task. These tasks do not change your progress. Choose **Back to the start of the line** to replay the opening. If you lose the connection, reconnect and choose **Try again**.

### Your repertoires

Under **Add a repertoire**, paste or choose a PGN file. Choose **Add repertoire** to save your lines and variations. Open a repertoire and choose **Practise this position** or **Practise next due**. A move outside your repertoire counts as a miss. That position comes back sooner. The list shows how many positions you have practised and how many are due. The last position of a line has nothing to practise, so it does not count.

Choose **Compare with your games** to see where imported games leave your lines. Choose **Practise before Nf3**, for example, to practise the preceding position.

### Famous games

Open **Famous games** and choose a game. Guess what the player moves next. Choose **Show hint** or **Next hint** for help. **Show the move** reveals what they played. Compare it with your move, then choose **Next question**. **Play on from here** starts a game against the bot from this position.

### Community lesson packs

Open **Community lesson packs → Add a lesson pack file**. Open the pack to see its author, source, licence and contents. Choose **Read** beside a page or **Open** beside a lesson. **Back to lesson packs** returns to the list. Choose **Save pack file** to keep the file separately. Your player archive does not include pack files. See the [lesson pack guide](lesson-packs.md).

## Settings

<a id="board-appearance"></a>

### Board

Use **Colour scheme** to choose **System**, **Light** or **Dark**. Choose the current **Piece set** or **Board palette** to see pictures of the choices. Your choice applies straight away. Without a saved choice, you see Classic Staunton on Walnut and maple.

Use **Pieces in notation** for **Figurines** or **Letters** and **Notation size** for text size. **Move list layout** offers **Notation** or a side-by-side **Score sheet**. Use **Move sounds** for live moves and **Slide pieces** for motion. **Position health panel** controls the meters in Review and Analysis, not in Play.

<a id="experimental-coach"></a>

**Experimental coach** is off until you turn it on. **Explain my move** then also shows a lesson from a new coach. The first sentence says what happened. Then it says how that works, what the better move does about it, and one thing to check next time. If your move let your opponent do something, the board shows that first: numbered arrows for their moves, and a mark on what they go for. Otherwise it shows the better move. **Show on the board** plays the moves. Some lessons answer the question you may have next, such as "Can't I just take back?" or, when the better move seems to lose a piece, "Doesn't that lose my knight?": select it to see the answer. Up to two other good moves come last. If your king was in check or the piece you moved was under attack, the lesson says that first. The lesson tells moves in words, such as "Move your pawn from f5 to f4". **Tone of the coach** makes it **Serious**, **Cheerful**, **For a child** or **Dramatic**: the words change and the chess stays the same. It looks at the position longer than the review did, so the lesson can take a few seconds. The same move gets the same lesson each time, unless you gave the engine more than one thread. The coach calls a small slip a good move. In a game that was nearly won or lost already, it says so instead of looking for a reason. It gives a reason only if every good move shares it, and can say how the better move helps, so for more than half of the mistakes it finds none and shows only the better move. A reason can still be wrong, so compare it with the lines below it.

### Downloads

#### Puzzle library

In the desktop app, choose **Puzzle library → Download puzzles**. The Lichess download is about 310 MB. Return for progress or to **Cancel** before Spot64 saves the puzzles. **Reconnect to import progress** checks the same import without restarting it.

Use **Import a puzzle file → Choose a file…** for a compressed `.csv.zst` file. Spot64 never deletes it. A browser copy shows how many puzzles are installed. The person who runs it can [add more](getting-started.md#your-first-session).

#### Endgame tables

You get exact results for up to four pieces. In the desktop app, **Review** and the Analysis board offer the rest when you reach a five-piece ending. Choose **Download**, or **Not now** to stop seeing the offer. You can also choose **Download five-piece tables** here. After **Cancel**, choose it again to get the rest. Settings shows how much remains.

**Remove five-piece tables** frees space after you confirm. The included tables stay. Drills that need the five-piece tables pause until you download them again. A reset or player deletion does not remove the download. See [how to add tables to a browser copy](endgame-tables.md#install-and-remove-the-five-piece-set).

#### Updates

A dot by **Settings** tells you there is an update. Open **Updates** and choose **Update** to download it. You can **Cancel**, or leave and come back. Choose **Try again** if it fails. Choose **Restart to update** when it is ready. Spot64 never downloads an update or restarts by itself.

**Automatically check for updates** starts on. To check now, choose **Check for updates…** in the **Spot64** menu on a Mac or in the **File** menu on Windows and Linux. The updates row has the same button when no update is waiting.

**Get Preview builds** starts off. Preview brings changes sooner. Spot64 tests Stable releases on every platform. Changing this choice checks for an update. Turning Preview off keeps your version until a newer Stable release arrives. Keep your own [backup](#back-up) as well as Spot64's.

Browser and Docker copies do not update themselves. Linux `.deb`, read-only installations and Mac apps running from a temporary location never check for updates, so their two update boxes are off. Use **Download Spot64** when the updates row offers it. On a Mac, move Spot64 to a writable **Applications** folder and reopen it. See [what GitHub receives](#what-leaves-your-computer) when Spot64 checks or downloads.

<a id="optional-local-explanation-wording"></a>

#### Local explanations

Built-in wording needs no language model. If you want different wording, choose **Configure**, then **Look for a language model on this computer**. This looks for Ollama without sending chess facts, downloading a model or connecting to a cloud provider.

<a id="the-recommended-narrator-model"></a>

You install a model separately. [Get started](getting-started.md#optional-extras) leads to the recommended model and how to install it. Spot64 does not include the model files. The recommended model uses the [Apache-2.0 licence](https://ai.google.dev/gemma/docs/gemma_4_license).

Choose a **Language model** and **Explanation voice**. Tick the agreement and choose **Use this language model**. To switch voices, look again and confirm. The voice changes wording, not chess facts. Slow, missing or rejected wording uses the built-in version. Settings shows how often the wording passes.

[Check what the model receives](#what-leaves-your-computer) before agreeing. **Use built-in wording** stops new requests, but cannot recall ones already sent. Saved wording does not change. Reset keeps your choice, player deletion removes it, and archives do not transfer it. Whoever runs a shared copy can choose the wording instead.

### You

Open **Your name → Edit name** to set or clear your **Display name**, then choose **Save**. Your games and progress stay with the same player. Use a separate browser profile if you want a separate player. Find [save, restore and reset](#save-and-restore-your-record) here too.

#### Share with a coach

Under **Share with a coach**, choose **Open sharing**. Enter the **Coach code** and choose **Share**. You both need to use the same copy of Spot64 for this. Your coach sees your skills, recurring mistakes, ratings and progress. They cannot open or replay games, practise for you or change your record. Under **Coaches you share with**, choose **Stop sharing** and confirm to end access straight away.

To coach someone, open **Your students → Open students**. Give them **Your coach code**. Open a student's record or choose **Read the notes**. **Back to all students** returns to the list.

**Download for your coach** saves a ZIP without uploading it or checking moves again. On desktop, choose a new filename. It cannot overwrite a file. The ZIP includes the summary and positions from **Before and after practice**, not your archive. It omits original names, online links, game details and keys. Anyone you send it to sees the positions, training times and mistake counts. Save it only where you intend to share it. Use a chess viewer that opens games from a set position.

Deleting your data ends sharing both ways. Restoring your archive brings back your coaches, not your students. Students must enter your code again. Your old archive cannot undo a student's **Stop sharing**.

### About

Open **Version** for your installed version and release notes. In a browser, **Desktop app** links to the download. Open **Licences → Read licences and board standards** for artwork credits, board standards and software licences. Open **Desktop log → Show log file** if you need the desktop log. It stays on your computer unless you share it.

Open **Send feedback → Write feedback** to draft a GitHub issue. Choose a **Type** and enter a **Summary** and optional details. Read **Issue preview** before choosing **Open GitHub issue**. Untick **Include the version line** to leave out device details. See [what this sends](#what-leaves-your-computer).

## Keyboard, touch and screen readers

- Choose **Skip to content**. Use Tab and Shift+Tab to move, and Enter or Space to press a button. Focus follows you to the new screen.
- Open **Board help → Read board position** for pieces and squares. Read whose turn it is, check or the result, and **Legal moves**. The text follows the board without giving away a hidden answer. **Flip board** changes the view, not the position.
- Choose **Type a move**. In **Move to play**, enter `e4`, `Nf3`, `O-O` or `e2e4`. Use English capitals K, Q, R, B and N for pieces. Use `Nbd2` when two knights can go there. Add the promotion piece as in `e8=Q` or `e7e8q`. Press Enter or **Make move**. Illegal or unclear moves do not spend a try.
- In the promotion picker, the queen has focus first. Use the arrow keys to choose, or Escape to cancel. In **Famous games**, use the separate field for your guess.
- Use Left or Right, Home or End, the step buttons, slider or wheel to replay. Fields, menus and dialogs keep their own keys. The next live move brings you back to the game.
- In Review, press Enter or Space on the graph. Use arrow keys in **Your mistakes**. Press Escape to leave a retry or hint. Hints, replies and board marks also have words.
- Tap two squares instead of dragging. Right-drag for an arrow or right-click for a circle. Your drawings stay on your device. Click the board to clear them without clearing Spot64's marks.

Text and controls wrap on narrow screens. The board fits the space available. Your device's reduced motion setting stops decorative movement. You can still step through moves.

Spot64 aims for WCAG 2.2 AA but does not claim certification. The hands-on macOS Safari and VoiceOver check is still pending. Keyboard and simulated touch checks do not prove that every screen reader, iPhone or browser works.

<a id="data-and-privacy"></a>

## Your data

### What stays on your computer

Your desktop games, reviews, lessons and progress stay on your computer. Data from the older desktop app does not move across. Keep your player key by using the same app or browser profile and address. Clearing stored data can lose the key.

The desktop app keeps your data in one folder:

- **Mac:** `~/Library/Application Support/org.spot64.desktop`
- **Windows:** `%APPDATA%\org.spot64.desktop`
- **Linux:** `~/.local/share/org.spot64.desktop`

Analysis board variations and comments stay only in your open tab or window. Leaving the screen or reloading keeps them. Closing the window or [resetting learning](#reset-learning-progress) clears them. Save the moves first to keep them.

### What leaves your computer

- **Endgame result:** Spot64 sends two positions only when you choose **Send this move’s positions to look up the result online**. Lichess's endgame service receives the positions and ordinary connection details, such as your IP address. It gets no game, player key or progress. Spot64 does not save the online answer.
- **Download puzzles** or **Get puzzles:** Spot64 contacts Lichess only when you ask for the download. Lichess sees ordinary connection details but not your games, key or progress. **Download five-piece tables** contacts Lichess's endgame service only when you ask for the files.
- **Import online games:** Your chosen site sees your public username only when you submit this form. It receives requests for up to your chosen number of public games and ordinary connection details. It gets no Spot64 key, local games or progress. Opening Import, typing or picking a site does not contact it. You cannot import private games this way. Spot64 does not keep games in sync or sign in to those sites. A desktop copy may fail on a network that requires a proxy or custom certificates.
- **Updates:** A desktop copy that can update itself contacts GitHub Releases and its download hosts. With automatic checks on, it checks ten seconds after launch and every 24 hours while open. With them off, it contacts GitHub only when you check, download or change channels. **Get Preview builds** switches the source of updates. GitHub sees ordinary connection details, not your games or saved record. Spot64 verifies the update's signature before installing it.
- **Local explanations:** Looking for a model sends no chess facts. Turning it on lets the local service receive checked sentences and chess facts from new explanations. Ollama runs separately and may keep or forward what it receives. Your wording counts are not sent anywhere. See [Local explanations](#local-explanations) before you agree.
- **Feedback:** Spot64 sends nothing while you draft. **Open GitHub issue** sends the text in the link to GitHub. The optional version line gives your operating system family and whether you use desktop or browser. On desktop it also gives your Spot64 version. No games, player data, logs or keys are attached. You need a GitHub account to post. Nothing is public until you submit it there.
- **Coach sharing:** **Share** gives your coach access within the same copy of Spot64. **Download for your coach** only saves the file. Sending it to someone is a separate choice. See [what the coach can see](#share-with-a-coach).

### Save and restore your record

Open **Settings → You**. Choose **Save a copy…** or **Restore a copy…**. Keep the files private. Saving and restoring do not send them elsewhere.

- Choose **Save player archive** for your games, reviews, lessons, schedules and progress. Use **Restore a copy… → Restore a player archive…** if Spot64 no longer has that player. If Spot64 still has the player, restoring changes nothing. After a restore, choose **Continue and reload**. The archive does not include lesson pack files. Save those separately from **Community lesson packs**.
- Choose **Save training record** for your reviews and schedules without your games. Choose **Restore a training record…** to add missing training to the same player's older copy. You see what was added, updated or already there. A review never counts twice. Keep the games and lessons the training came from; Spot64 refuses the file without them.

Restore your player archive with the app or browser that saved it. That copy keeps the key that proves the archive is yours. If Spot64 has another player's key, it asks you before switching to that player. Save your own archive first so you can switch back. An unfinished timed game keeps its original deadline after restore. Time away from the app still counts.

Use a Spot64 version at least as new as the one that saved the file. Do not edit the file. If Spot64 refuses a file, it tells you why and changes nothing. Spot64 restores a player archive of up to 256 MiB and a training record of up to 64 MiB. A larger archive still saves in full, with a warning. Make a [full backup](#back-up) then.

### Delete games

Open a game and choose **Review tools → Delete game**. To delete several, tick their boxes in **Your games** and choose **Delete selected games…**. Choose **Permanently delete** to delete all selected games together or **Cancel** to keep them. You cannot undo this.

You lose their reviews, lessons and game-specific practice results. Your figures no longer count those games. If a game is unfinished, its clock stops and you cannot resume it. Unrelated games, libraries and puzzle content stay. Files you already saved, such as exports, coach packets and backups, do not change.

### Reset learning progress

In **Settings → You → Start over**, choose **Review reset**, then **Reset learning progress…**. You lose puzzle and lesson results, ratings, streaks, skills, achievements, review schedules, test answers and practice in progress. **Train** can then offer you the [first test](#test-what-changed) again. Your account, libraries, settings and goals stay. **Also delete all saved games and analyses** removes finished and unfinished games. It starts unticked.

Read the confirmation and type **RESET PROGRESS**. Choose **Permanently reset learning progress** to keep games. If you ticked the box, the button says **Permanently reset learning progress and delete all games**. You cannot undo this. Choose **Continue and reload** and reopen other Spot64 windows. Rechecking or finishing a game you kept does not bring back old progress.

Settings can reset your progress, but does not offer full player deletion.

### Back up

Before an upgrade or rollback, save a player archive and a full copy of the saved data. Quit Spot64 before copying. Store the copy outside the live folder, with the matching Spot64 version. Test recovery on a separate copy first.

The desktop app stops if it cannot make a required backup. If the new app cannot start, keep your backups and reinstall a trusted earlier version. Restore its matching backup. It does not contain later games, practice or settings changes. You find the three newest backups in the `backups` folder of the [data folder](#what-stays-on-your-computer).

For how Spot64 checks moves and counts results, see [How Spot64 works](how-it-works.md).
