# Design

A ruled, chart-table instrument on the shared light theme. Warm off-white page, white panels, one deep green accent, a white header bar with a hairline rule, serif page titles; hairlines and tables rather than cards; tabular figures. Tokens come from `frontend/css/theme.css`; `frontend/css/app.css` maps the app's names onto them.

## Colour

| Role | Token | Value | Use |
|---|---|---|---|
| Page | `--ground` (`--color-page`) | #f6f6f3 | page, table heads, sea on the map |
| Panel | `--panel` (`--color-surface`) | #ffffff | header, forms, tables, assumptions, land on the map |
| Ink | `--ink` (`--color-text`) | #16181d | text |
| Ink 2 / 3 | `--ink-2`, `--ink-3` (`--color-text-2`) | #5b616e | secondary text, axis and caption text |
| Rule | `--rule`, `--rule-strong` | #e3e4e8, #c9ccd3 | hairlines; control borders |
| Accent | `--accent` (`--color-accent`) | #0a6c5a | primary action, links, active tab underline, focus ring |
| Loss | `--loss` (`--color-negative`) | #b42318 | negative output change |
| Gain | `--gain` (`--color-positive`) | #1a7f37 | positive change in shock results only (not trade volumes) |
| Estimated | `--est`, `--est-soft` | #6b4500, #fbf1d9 | estimated treatment |
| Trade | `--trade` (`--chart-5`) | #5b6b7d | trade-flow bubbles and arcs (slate; volumes, not losses) |

Loss intensity on the map and in the key is a single-hue red ramp, light to dark: `--loss-1` #f7d6d1, `--loss-2` #eea79e, `--loss-3` #e07466, `--loss-4` #cc4435, `--loss-5` #b42318 (the negative colour). Ranking bars use `--loss-4`. Land is white with hairline borders; economies with no value sit in the lightest step.

Colour never carries meaning alone: losses carry a minus sign, estimates carry hatching, italics and a dotted underline.

## Typography

Source Serif 4 (weight 500) for the app name and page and section titles, sentence case; Source Sans 3 for everything else; both self-hosted from `frontend/css/fonts/`. Tabular, lining numerals everywhere (`font-variant-numeric`). Scale: 0.6875, 0.75, 0.8125, 0.875, 0.9375 (body), 1.125 to 1.25, 1.5 to 1.75 rem; headline figures 1.625 to 2.75 rem at weight 600. Page title 1.75 rem. Labels 0.8125 rem / 600.

## Data labels (the honesty system)

- `historical`: solid dark-outlined chip with a filled square; plain figure.
- `cached`: outlined neutral (secondary ink) chip with an open square; plain figure. Chip colour roles: neutral for historical and cached, accent for live (none in this app), amber for estimated, negative for failed or error states (none shown as chips).
- `estimated`: dashed chip on a pale warning tint with a hatched square; the figure is italic with a diagonal hatch behind it and a dotted underline in the warning brown. The hatch is lighter on running text (so the figure stays at 4.5:1 or better) and stronger on large figures.

## Layout

Max width 1560 px. Model view: 360 px builder column (sticky) and a fluid stage. Result: figures, uncertainty band and loss split on the left; assumptions beside them; five tabs below (Map, Economies, Sectors, Economy and sector, Trade flows). Below 1040 px the builder stacks above the stage; below 860 px the nav wraps; below 640 px it becomes one horizontally scrolling row with the current page centred; below 640 px controls grow to 44 px.

## Components

Segmented control (selected option in the green tint), combobox, checklist, sortable ruled table (sticky first column, 6 px by 12 px cells), tabs with a 2 px accent underline, chips, a map with bubbles and arcs (country codes drawn in one label layer above every bubble, with a page-coloured halo; preset regions Europe, East Asia and North America plus zoom buttons; the wheel is left to the page), a top-10 ranking list, a sources dialog, toasts. One border radius (4 px), 1 px borders, no smooth gradients (the loss key and the estimate hatching use hard stops). No shadows except the dialog, the combobox list, the map tooltip and toasts.

## Motion

Only: skeleton pulse while a run is in flight, toast fade, and a 250 ms map zoom. All disabled under `prefers-reduced-motion`.
