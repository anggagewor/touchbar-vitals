# touchbar-vitals

A small Vitals-style Touch Bar for Intel T2 MacBooks running Linux. It sits on top of [tiny-dfr](https://github.com/AsahiLinux/tiny-dfr): by default the bar shows live CPU, RAM, disk and battery, a clock, and Screenshot and Lock buttons. Holding **Fn** shows F1–F12.

![Touch Bar preview](docs/preview.png)

*A rendered mock-up of the default layout (made with the same SVGs the daemon generates), not a photo of the panel.*

It is a single stdlib Python script that runs as a systemd **user** service. There is no root daemon and no third-party Python package, and tiny-dfr itself is not modified.

## Tested setup

| Component | Version |
|---|---|
| Hardware | MacBookPro15,4 (Intel, Apple T2, Touch Bar `05ac:8302`) |
| OS | Ubuntu 26.04.1 LTS with the [t2linux](https://wiki.t2linux.org/) Ubuntu repo |
| Kernel | `7.3.8-1-t2-resolute` (`appletbdrm` / `hid-appletb-kbd`) |
| Desktop | GNOME Shell 50.1 |
| tiny-dfr | `0.3.8-1-resolute` (links librsvg, cairo, pango, fontconfig) |
| librsvg | 2.61.3 |
| Python | 3.14 (stdlib only; anything ≥ 3.8 should work, and the tests need ≥ 3.11 for `tomllib`) |
| Icons | Material Symbols Rounded, embedded in the script (no icon theme needed) |

Other T2 models and distros should work if tiny-dfr runs on them. The panel size (2170×60) and the 16 px button gap are hard-coded for the 13"/15" T2 Touch Bar.

## How it works

1. **tiny-dfr merges two configs.** It reads `/usr/share/tiny-dfr/config.toml` (the template) and overlays `/etc/tiny-dfr/config.toml`. The daemon writes only the keys it changes: `MediaLayerDefault = true` (vitals by default, F-keys on Fn), `ShowButtonOutlines`, `MediaLayerKeys` and `PrimaryLayerKeys`.
2. **tiny-dfr reloads on write.** It watches the config with inotify and rebuilds the layout when the file is closed after a write. The daemon samples every 5 s and rewrites the file **only when the rendered text changes**, so most ticks cause no reload.
3. **A fixed box grid.** The bar is split into `GRID` equal boxes (25 by default, so esc is half the width of a widget). tiny-dfr always draws its own **esc** in box 0, one box wide (not configurable), and every widget claims N boxes through tiny-dfr's `Stretch`. Unused boxes become a blank spacer on the right, so positions stay stable.
4. **Backgrounds are SVGs.** tiny-dfr's button outline is one global switch, and it paints every Text/Icon button white. The daemon therefore turns outlines off and draws any widget that has a background colour as an SVG covering its whole box: rounded rect, label, and optional embedded icon. tiny-dfr renders SVGs through librsvg and keeps their colours. Widgets without a background fall back to tiny-dfr's own buttons (`Text`, `Battery`, `Time`, themed `Icon`).
5. **SVG files are content-addressed.** Generated SVGs go to `/etc/tiny-dfr/gen/<sha1>.svg`, so a changed tile always gets a new file name and tiny-dfr never shows a stale cached icon. Files the current config no longer references are deleted after each write.
6. **The data sources** are `/proc/stat` (CPU busy % between samples, counting iowait as idle), `/proc/meminfo` (`1 − MemAvailable/MemTotal`), `statvfs("/")`, `/sys/class/power_supply/*battery*/{capacity,status}`, and the local time.
7. **Actions are key presses.** tiny-dfr buttons can only send keys. Screenshot sends `Print`, which opens GNOME's screenshot UI, and Lock sends `Super+L`. Both are GNOME's default shortcuts, so no custom keybinding is needed.

## Requirements

- A T2 MacBook with a working Touch Bar driver and `tiny-dfr` running (`systemctl status tiny-dfr`)
- Python 3

## Install

```bash
git clone git@github.com:anggagewor/touchbar-vitals.git
cd touchbar-vitals

# One-time, needs sudo: let your user own tiny-dfr's /etc config
sudo install -d -m 0755 -o "$USER" -g "$USER" /etc/tiny-dfr
sudo install -m 0644 -o "$USER" -g "$USER" /dev/null /etc/tiny-dfr/config.toml
sudo systemctl restart tiny-dfr

# One-time, needs sudo: read-only access to the Touch Bar digitizer (only that device),
# so rewrites wait while a finger is on the bar. Without it the daemon still runs, ungated.
sed "s/@USER@/$USER/" 70-touchbar-vitals.rules | sudo tee /etc/udev/rules.d/70-touchbar-vitals.rules
sudo udevadm control --reload && sudo udevadm trigger --action=change --subsystem-match=input

# User service, no sudo
install -m 0755 touchbar-vitals ~/.local/bin/
install -Dm 0644 touchbar-vitals.service ~/.config/systemd/user/touchbar-vitals.service
systemctl --user daemon-reload
systemctl --user enable --now touchbar-vitals
```

### Uninstall

```bash
systemctl --user disable --now touchbar-vitals
rm ~/.local/bin/touchbar-vitals ~/.config/systemd/user/touchbar-vitals.service
sudo rm /etc/udev/rules.d/70-touchbar-vitals.rules
sudo rm -r /etc/tiny-dfr && sudo systemctl restart tiny-dfr   # back to tiny-dfr defaults
```

## Configuration

Edit the constants at the top of `touchbar-vitals`:

```python
GRID = 25          # boxes across the bar, esc included (always box 0, 1 box wide)
BG = "#333333"     # default widget background

LAYOUT = [
    # (widget, boxes, background or None[, align])
    ("cpu",   1, BG),          # 1 box: icon stacked over the value
    ("temp",  1, BG),
    ("ram",   1, BG),
    ("ssd",   1, BG),
    ("bat",   1, BG),
    ("gap",  12, None),         # blank space
    ("vol-",  1, None),
    ("mute",  1, None),
    ("vol+",  1, None),
    ("shot",  1, None),          # no background: tiny-dfr's own icon button
    ("lock",  1, None),
    ("clock", 2, BG, "right"),   # align: "left" | "center" (default) | "right"
]
```

| Widget | Shows | Tap |
|---|---|---|
| `cpu` | chip icon + `25%` (steps of 5, so the bar reloads less) | – |
| `temp` | thermometer icon + `56°C`: whole CPU (coretemp `Package id 0`), not per core | – |
| `ram` | memory icon + `61%` | – |
| `ssd` | drive icon + `15%` (root filesystem) | – |
| `bat` | level-following battery icon + `76%`: green while charging, blue on AC but held at the charge limit (`Not charging`), red below 10% | – |
| `clock` | `22:41` | – |
| `shot` | Screenshot-region icon (drawn, so it matches the vitals icons) | `Print` (GNOME screenshot UI) |
| `lock` | Lock icon | `Super+L` |
| `vol-` / `mute` / `vol+` | tiny-dfr's bundled volume icons | `VolumeDown` / `Mute` / `VolumeUp` |
| `gap` | nothing | – |

Rules:
- The boxes in `LAYOUT` plus 1 (for esc) must not exceed `GRID`. If they do, the daemon refuses to write and logs `LAYOUT needs N boxes but GRID is M`.
- A larger `GRID` gives finer boxes, but esc shrinks with them, since it is always one box. At 25, one box is about 71 px; a 1-box vitals tile stacks its icon over the value (17 px text, fits `100%`); at 2+ boxes the icon sits beside the value. Text-only tiles (clock) still need 2 boxes.
- Tile widths follow tiny-dfr's own layout: `unit = (2170 - 16 * (GRID - 1)) / GRID`, and an N-box button is `N * unit + (N - 1) * 16` px wide (it spans its inner gaps).
- `align` only affects widgets that have a background, because tiny-dfr centres its own buttons.

Apply a change:

```bash
install -m 0755 touchbar-vitals ~/.local/bin/ && systemctl --user restart touchbar-vitals
```

## Troubleshooting

```bash
journalctl --user -u touchbar-vitals -n 20 --no-pager   # layout errors, write errors
journalctl -u tiny-dfr -n 20 --no-pager                 # config parse errors
cat /etc/tiny-dfr/config.toml                           # what tiny-dfr is reading
```

- **`cannot write config`**: the one-time sudo step has not been run, or `/etc/tiny-dfr` is not owned by your user.
- **`cannot read Touch Bar digitizer`**: the udev rule is missing, so rewrites are not held during a press. Install it (see Install) and restart the service.
- **The bar did not change after setup**: restart tiny-dfr once (`sudo systemctl restart tiny-dfr`) so it starts watching the new file.
- **The panel froze after suspend**: this is a known `appletbdrm` issue and is unrelated to this daemon. Restart tiny-dfr.

## Known limitations

- **Reloads are held while the bar is touched.** tiny-dfr looks up the touched button by index when the finger lifts, so a rewrite mid-press could drop the press or crash it. The daemon checks the digitizer (BTN_TOUCH via `EVIOCGKEY`) and waits until the bar has been idle for 0.5 s; the leftover race is the few milliseconds between that check and the write. Rewrites also happen only when the text changes, with CPU in steps of 5% every 5 s.
- **esc has no background.** tiny-dfr draws esc itself, and outlines are off globally.
- The Fn layer (F1–F12) is redrawn as SVGs with the default background, so it keeps the boxed look.
- Values refresh every 5 s, and the clock refreshes once a minute.

## Development

```bash
python3 -m unittest -v
```

The tests cover CPU and memory parsing, grid sums and padding, pixel widths matching tiny-dfr, gaps, overflow, native versus SVG widgets, alignment, and SVG naming.

## References
- Vitals icons: [Material Symbols Rounded](https://fonts.google.com/icons) (Apache-2.0), path data embedded in `GLYPHS`; battery icons are tiny-dfr's bundled ones.

- [AsahiLinux/tiny-dfr](https://github.com/AsahiLinux/tiny-dfr): the Touch Bar daemon this builds on. The config format is documented in `/usr/share/tiny-dfr/config.toml`.
- [niraj-envision/touch-bar](https://github.com/niraj-envision/touch-bar): a context-aware Touch Bar for Omarchy/Hyprland. The idea of rewriting tiny-dfr's config with generated SVGs, and the reload-during-press caveat, come from there.
- [t2linux wiki](https://wiki.t2linux.org/): Linux on T2 Macs (kernel, drivers, tiny-dfr packaging).
- [input-linux `Key` names](https://docs.rs/input-linux/latest/input_linux/enum.Key.html): valid values for tiny-dfr `Action`.
- [chrono strftime](https://docs.rs/chrono/latest/chrono/format/strftime/index.html): format strings for tiny-dfr's `Time` button.

## License

[MIT](LICENSE) © 2026 Angga Purnama
