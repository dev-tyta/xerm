# xerm logo guide

**Idea:** three agent status bars cut by one slash. The Board is the product; the slash is xerm stepping in. Chosen from twelve concepts (see `board.html`).

## Files (`docs/logo/kit/`)
- `mark-color-dark.svg` / `mark-color-light.svg`: the mark with the accent slash, for dark or light backgrounds.
- `mark-black.svg`, `mark-white.svg`: one-colour marks.
- `mark-small.svg`, `icon-small.svg`: the small-size cut (thicker bars, wider slash) for 16 to 32 px.
- `icon.svg`: app icon, the mark on a dark rounded tile. PNGs 16 to 512 in `png/`, `favicon.ico`.
- `lockup-horizontal-*.svg`, `lockup-stacked-*.svg`: mark with the outlined wordmark (Inter SemiBold, OFL licence).
- `build.py` regenerates everything and writes `lib/xerm_ui/logo_art.py`.

## Colour
Dark: bars `#e7ecf2`, slash `#5aa9ff`, tile `#0f141a`. Light: bars `#0f141a`, slash `#1760d6`. One-colour versions drop the accent.

## Use
- Clear space: the height of one bar on every side. Minimum size: mark 16 px (use the small cut below 32 px), lockup 80 px wide.
- Always write the name lowercase: xerm.
- Do not recolour the slash, rotate the mark, add effects, stretch it, or put the full-colour mark on a busy background.

## Where it appears
Dock and launcher icon, window and task switcher, top bar, new tab and error pages, tab icons for xerm pages, desktop notifications, the panel applet.

## Known limits
At 16 px the stack can read as a menu icon; the accent slash is what separates it. Trademark clearance was not checked.
