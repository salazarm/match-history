---

name: match-history-design
description: Design and review Match History UI changes. Use for app screens, settings, dialogs, tooltips, charts, and other renderer interactions.
---

# Match History design

- Read the component and adjoining screen before designing. Use the shipped app as the reference for visual changes.
- Reuse the shell and controls in `frontend/src/app/app.css`. Use `--panel` and `--border` for surfaces, `--gold` for actions and focus, and `--cream` for primary text. Keep the existing Beaufort headings and Spiegel body type. Reserve red and blue for team identity in match views.
- Match the neighboring screen's density, spacing, and borders. Use shared button, checkbox, and input styles. Prefer a compact status row for background work and a themed dialog for a choice that needs attention.
- Keep navigation in the shared shell. Use accessible names, visible keyboard focus, and native dialog focus management. Put action labels next to the settings they change. Preserve scroll and focus when background data changes.
- Run `pnpm check`. Open the built view and inspect it at the normal desktop size and at a narrower size. Exercise keyboard navigation, long labels, and the relevant loading or error state before shipping.
