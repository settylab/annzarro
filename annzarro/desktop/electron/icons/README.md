# Application icons

Generated files; do not edit them. They come from the AnnZarro logo pack in `../../icon-src/` (see its README)
with `annzarro desktop icons --icon annzarro/desktop/icon-src/icon-1024.png --desktop-icons`, which uses the
size-specific forms for the small sizes instead of shrinking one image.

- `icon.png`: 512x512, transparent crack; the window icon (Windows, Linux) and the loading and error pages.
- `icon.icns`: macOS, built with `iconutil` from `icon.iconset/` (crack filled, so the Dock tile has no hole).
- `Assets.car`: the macOS icon catalogue, compiled from `../../icon-src/AnnZarro.icon` (Icon Composer, glass off, square
  corners). `package.json` (mac) copies it to `Contents/Resources/Assets.car` and sets `CFBundleIconName` to `AnnZarro`.
  macOS 26 draws an icon given only as `.icns` with a bevel and little kinks along the crack; from this catalogue it
  draws the artwork as it is, and no light tile at 16 and 32 px. Older macOS ignores it and uses `icon.icns`.
  It is a committed build product because CI has no Xcode 26. Rebuild it after editing the source (Xcode 26 needed):
  `xcrun actool annzarro/desktop/icon-src/AnnZarro.icon --compile <tmp> --platform macosx --minimum-deployment-target 12.0
  --app-icon AnnZarro --output-partial-info-plist <tmp>/p.plist --output-format human-readable-text`, copy `<tmp>/Assets.car`
  here (not the extra `AnnZarro.icns`), then `python -m annzarro.desktop.hash_icon_source --write` records the source hash
  in `Assets.car.source-sha256`; a test fails when the two disagree.
- `icon.ico`: Windows, 16 to 256 px, crack filled.
- `16x16.png` to `512x512.png`: the Linux set (`"icon": "icons"` in `package.json`), transparent.
