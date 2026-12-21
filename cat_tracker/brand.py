"""The product's public name and promise, in ONE place. Renaming the product is one edit here (plus `name` and
`fullName` in desktop-src/config.json, `name`/`description` in plugin.yaml, the README title and `label` in
dashboard/manifest.json, which a test keeps in step). The plugin id (`chat-to-action-tracker`) is a stable identifier.
Full name first; CAT is the nickname (and the sidebar button); the cat is the mascot."""

NAME = 'Chat-to-Action Tracker'
SHORT = 'CAT'
MASCOT = '🐱'
FULL_NAME = f'{NAME} ({SHORT})'
SUBTITLE = 'Catch what matters in chat. Follow it to done.'      # the tagline
TITLE = f'{MASCOT} {FULL_NAME} — {SUBTITLE}'

README_FIRST_TEN = 'First 10 minutes'      # README section the empty-board messages point to
REDRAW_HINT = f'Redraw: press {SHORT} in the sidebar.'
