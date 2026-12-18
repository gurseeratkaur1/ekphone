# Design review (AI-slop check)

An independent agent reviewed every screen at 375 px and 1280 px and flagged anything that looked generic, cluttered or "AI-made". This file records what it found and what changed. Screens after the fixes are in [SCREENS.md](SCREENS.md).

**Scores before fixes:** Visual 7 · Clarity 6 · Mobile 6 · Not-AI 7.5 (out of 10)

## Findings and actions

| # | Finding | Action |
|---|---------|--------|
| 1 | Coordinator grid overflowed and squashed on narrow screens | Fixed: grid has a fixed minimum width, scrolls sideways, sticky name column |
| 2 | Variant cards were number soup with no verdict | Fixed: each card ends with a plain verdict ("Same result as Optimized", "1 lesson more below fair share") |
| 3 | Unclear which variant was selected or proposed | Fixed: filled "Proposed" pill, 2 px navy border plus tint on the selected card |
| 4 | Run ID, duration and checker text cluttered the page | Fixed: moved into a "Run details" disclosure |
| 5 | Extra intro card and click before comparing | Fixed: comparison runs as soon as every response is in |
| 6 | Fairness shown as loose numbers | Fixed: one table (Last 4 days / Today / After today) with "N lessons short" or "Fair share met" and a row tint |
| 7 | Clashes and missed lessons only listed below the grid | Fixed: "also Meera" and "Riya missed" shown in the grid cells |
| 8 | Moved lessons hard to trace | Fixed: dashed "→ 15:30" where it was, "from 09:00" on the moved block |
| 9, 20 | Time header too faint and small | Fixed: 13 px, darker ink |
| 10 | Translucent approval bar on mobile, too much text | Fixed: solid bar; on phones only the full-width button |
| 11 | Free and busy tiles looked alike | Fixed: busy is dark with a no-entry icon, free is plain white |
| 12 | "Busy all day" was a hidden toggle | Fixed: outlined button with an undo label |
| 13 | Tap targets under 44 px | Fixed: Join and "Ask for missed work" are 44 px |
| 14 | Give each child a colour | Declined: colour is kept for the phone token and status. Names and initials are always shown |
| 15 | "Has the phone" pill on every row was noise | Fixed: only shown where two lessons clash |
| 16 | Bottom sheet hidden behind the phone's home bar | Fixed: safe-area padding |
| 17 | Parent waiting screen didn't refresh | Fixed: checks every 30 s plus a "Check now" button |
| 18 | Toasts repeated what the screen already showed | Fixed: removed duplicate toasts, the rest clear on navigation |
| 19 | Slashed zeros and typewriter digits | Fixed: plain IBM Plex digits inside Atkinson Hyperlegible text |
| 21 | Icon buttons without labels | Fixed: aria-labels added |
| 22 | Demo-day picker labels unclear | Fixed: "Mon 19 Jan", "(next closure day)" |
| 23 | Responses page copy vague | Fixed: "Fairness looks back at …" and an "Everyone has answered" banner |
| 24 | Empty request footers on teacher cards | Fixed: footer only shows when there are requests |
| 25 | Parent lesson list boxed in a card | Fixed: plain divided list |

## Still open

- The mock backend is still bundled in the real build. Remove it from that build once the API is live.
- Hindi copy is not written yet. Layouts leave room for longer strings.
- Not tested on a real low-end Android phone yet, only in browser emulation.
