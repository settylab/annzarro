# Icon sources

Per-size sources for `icon_generator.py`, taken from the AnnZarro logo asset pack (chosen 2026-12-09).

- `annzarro-icon*.svg`: the masters. Size rule: 16 to 20 px use `-16`, 24 to 48 px use `-small`, 64 px and up use the
  master. `-opaque` fills the crack white (macOS and Windows tiles); `-square-opaque` is full bleed (Apple touch icon).
- `icon-{16,20,24,32,48,64,128,256,512,1024}.png`: transparent renders, each from the form its size calls for.
- `icon-opaque-{16,24,32,48,64,128,256,512,1024}.png`: the same with the crack filled, for the macOS `.icns` only. Only
  its 64 px and larger sizes are used: macOS 26 puts icons with see-through parts, and our small drawings, on its own
  light tile, so the `.icns` has no 16 or 32 px entry. The Windows `.ico` uses the transparent files.
- `icon-square-opaque-180.png`: the Apple touch icon (`static/apple-touch-icon.png`).

Regenerate the app icons with `annzarro desktop icons --icon annzarro/desktop/icon-src/icon-1024.png --all`; the
per-size files beside the source are picked up automatically. `static/favicon.ico` and `static/favicon.png` are the
pack's own `favicon.ico` and `icon-32.png`.

`AnnZarro.icon` is the Icon Composer source of the macOS icon catalogue (`../electron/icons/Assets.car`): the crack-filled
master with square corners (macOS cuts the corners itself), one layer, glass off, no shadow. Its layer is a copy of
`annzarro-icon-opaque.svg` with `rx="0"` and a 1024 px size; keep them in step. Rebuild the catalogue and re-record its
hash as described in `../electron/icons/README.md`.
