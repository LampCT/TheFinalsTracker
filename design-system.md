# Finals Tracker design system (locked 2026-12-29)
The values live in the `:root` block of `web/style.css`; change them there.

- **Colour roles:** `--bg` page, `--card` panel, `--line` rules and empty tracks, `--fg` text, `--dim` labels, `--red` brand accent only (title plate, header and banner rule, hover), `--win` / `--loss` / `--other` results, `--blue` this match's value.
- **Type:** `--display` (Bahnschrift condensed, uppercase) for titles, figures and labels; Segoe UI for text and table cells. Tabular numbers.
- **Shape:** `--slant` parallelograms for plates, figures and badges; square corners; no shadows.
- **Rules:** results always carry a word or letter, not colour alone. Unread values are blank or "–", never 0.
- **Components:** figure, result banner, value-against-average meter, K/D day chart, table with result badges.
- **Mock-ups:** https://claude.ai/artifact/WkzWDXUe4JyQwU2XJbUxna
