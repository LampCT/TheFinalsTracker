# Edge cases and the rules behind them

Review of watch.py as it stands. "Now" = what the code does today, "Gap" = where it would break, "Fix" = the rule that handles it.

## Rules (the general approach)
1. **Landmarks over coordinates.** Find things by what is next to them (the "Combat Score" label, the tab names, the player's name), not by fixed pixels. After a read, check the label beside the number; if the layout is not what we expect, say so in the box instead of storing a wrong number.
2. **A screen is open until it is shown to be gone.** While it is open, keep trying (slowly), keep the best consistent read, and never give up because a timer ran out. Only leaving the screen (menu, loading, a new podium) ends a match.
3. **Missing is not zero.** An unread value stays empty. (Done.)
4. **Sources are ranked and disagreement is recorded.** Team page, then scoreboard, then personal performance. (Done; differences go in the note.)
5. **One summary screen, one match.** Saved once, then ignored until the screen leaves.
6. **Save what we have and say what is missing.** A partial match is better than none, with the gaps listed in its note.
7. **Unknown wording degrades, it does not refuse.** Unknown mode/map: keep the raw text. Unknown result: save as "other" with the placement if there is one, instead of "Not saved".
8. **Fail loud.** The box shows "couldn't read, still trying" or "layout looks different", never a silent wrong value.

## Cases
| Case | Now | Gap | Fix (rule) |
|---|---|---|---|
| Stay on a tab and chat / Steam or Discord overlay / game toast covers the numbers | A read is tried up to 4 times (6 for the team page) over about 2 s, then the page is marked skipped for good | Close the chat 10 s later and it is still skipped | 2: no permanent skip while the screen is open; retry every ~3 s, "still trying" in the box |
| Stay on the summary a long time | Saves as soon as all 4 pages are read, else when you leave | Fine. If you never open a page it waits until you leave | 5, 6 |
| Skip the team page in under a second | Match still saves from the scoreboard and personal performance (no revives or objectives) | None | 6 |
| Skip everything straight to the menu | Nothing saved | A match with no summary screen is lost | Limit: no summary, no data. Overwolf events could cover it but need Overwolf |
| Play Again straight from the summary | Screen is gone, saves after ~6 s | A new podium arriving sooner than 6 s would be merged | 5: a new team-page podium while a match is open ends the old one |
| Modes with 3 players or 3-4 teams (Cashout, Power Shift) | Team cards use positions for 5 cards, my card assumed in the middle | Wrong card or neighbour's numbers | 1: find the card columns from the "Combat Score" labels, match my name to the nearest label |
| Scoreboard with more than 2 teams | Reads the top row first, falls back to the whole table by name | The top row may not be me, and the fast read could pick another player if the name matching is loose | 1: always verify the row's name; widen only on a mismatch |
| Different stats on Personal Performance in other modes | Reads fixed positions for kills, K/D, damage, support, assists | A different stat in the same spot passes the range check | 1: require the label beside the number (fuzzy: "DAM", "SUPP", "ASS") |
| Result is not win/loss (placement in Cashout, "2ND" on the podium) | Not saved, box says "Not saved" | We lose the match | 7: result "other", store the placement |
| New mode or map name | Raw OCR text kept when nothing known is close | A garbled name is stored | 7: add to MODES / MAPS; the raw text shows in the note |
| Different resolution, UI scale or window mode | Pixel boxes scale with the width, 16:9 only | A different HUD scale or aspect ratio shifts everything silently | 1, 8: check the tab names at their expected place on first read, warn when they are not there |
| Player renamed | `--player` is a fixed string | Card/row not found, nothing read | Pass the new name; the box says "couldn't find your name" |
| Same name part as another player (e.g. "POST") | Matches any word containing a name part | Could pick the wrong card | 1: prefer the highest similarity of the full name |
| Screens disagree (team 20 vs scoreboard 19) | Team page kept, disagreement in the note | None | 4 |
| Game minimised or another window on top | Captures what is visible | Reads a browser or desktop | Nothing matches, so nothing saves |
| Two monitors | `--screen N` | The wrong one gives nothing | Box and log say which screen |
| Back-to-back matches | New session after the screen leaves | See Play Again | 5 |
| Crash or Ctrl+C mid-summary | Ctrl+C saves what was read | A crash loses it | 6 |

## Suggested order
1. Rule 2 (no permanent skip, "still trying"), the new-podium reset, and "other" result with placement.
2. Rule 1 for the team cards and the label check on Personal Performance, since other modes change those.
3. The layout self-check and the missing-fields note.
