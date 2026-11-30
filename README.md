# MastersList

A Glyphs 3 plugin that puts the font's masters in a floating panel, so you can
see and switch between them without the master dropdown, and see at a glance
which ones are interpolation-compatible with the layer you're drawing, and what
breaks when they aren't.


## What it does

- Lists every master in the current font with its axis coordinates (`wght 400, wdth 100`).
- Click a row to make that master the active one in the edit view.
- Shows, per master, whether the current glyph's layer is interpolation-compatible
  with the benchmark layer:
  - ⭐ the benchmark master (🔘 when none is set, i.e. the active master is used)
  - 🟢 compatible with the benchmark
  - 🔴 incompatible
  - — no layer, or no glyph open
- Double-click a row (or right-click > *Toggle Benchmark Master*) to pin that
  master as the benchmark everything else is compared against; double-click it
  again to go back to comparing against the active master.
- The **Diff** column says what breaks compatibility: `nodes` (path or node
  counts), `components`, `anchors`.
- With a benchmark master pinned, the ∠ field slants the benchmark layer by
  that angle (degrees, ±45) and draws it behind the glyph you're editing, so you
  can check an upright master against its italic.
- **← / →** step to the previous/next master in list order. The 🪜 field sets
  the step size, so `4` on a 4-weight × 3-width family jumps across widths.
- The popup groups the list by any axis, with a header row per axis value.

The panel follows the frontmost font and updates as you edit.

## Install

Requires Glyphs 3 and the `vanilla` module (Glyphs: *Window > Plugin Manager >
Modules > vanilla*).

Double-click `MasterList.glyphsPlugin`, or copy it into
`~/Library/Application Support/Glyphs 3/Plugins/`, then restart Glyphs.

Open it from **Window > Masters List**. The menu item toggles the panel.

## License

Copyright 2026 Sovichet Tep (@sovichet).

Apache 2.0 — see [LICENSE](LICENSE).
