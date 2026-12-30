# Finals Tracker: design brief (short route, 2026-12-29)

**Product.** Saves THE FINALS match stats from the after-match screens (screen reading only, never touches the game) and shows them on a local history page.

**Problem.** A player between matches needs to see at a glance whether they are winning lately and how they are playing, because the game has no match history.

**User and context.** One player on a Windows PC, glancing between matches. The newest result must stand out.

## Hero screen: match history page
Content in priority order:
1. Latest match: result, map, mode, K/D/A, damage, combat
2. Am I winning lately: recent form, streak, win rate
3. My play: K/D, elims, damage, combat, compared with my own average; K/D trend
4. Match list, filters (time, mode, map, result), CSV export
5. Ranked only when present: RS change, placement

Primary action: none to press; the page is read. It refreshes by itself.

**States.** No matches yet; unread values are blank, never 0; long map and mode names; ties and "other" results.

**Second screen.** In-game status box, 360x118, bottom-left, follows the chosen style.

## Constraints
- Plain HTML, CSS and JS opened from `file://`. No web fonts, no libraries, no network. Windows fonts only (Bahnschrift, Segoe UI).
- Feel: THE FINALS game-show broadcast, modern, simple. Red about #D31F3C, slanted panels, sharp corners.
- Never: cluttered, slow, heavy (the game is running).
- Accessibility: WCAG AA contrast, win/loss never shown by colour alone.
- Not now: lobby or opponent stats, accounts, overlays beyond the status box.

## Assumptions (not yet signed off)
- Desktop width first; phone width only needs to not break.
- Dark only.
