# Parametric Helmet Liner (SolidCraft CAD)

A parametric 3D-printable inner helmet suspension/spacer liner designed with [SolidCraft](https://solidcraft.io/) (B-rep CAD via MCP) for adapting oversized toy or costume helmets to fit comfortably and securely.

## Design Goals

- **Parametric B-rep model** — adjust head circumference/oval, helmet inner dimensions, padding clearance, and spacer arm thickness without remodeling.
- **Suspension-style comfort ("hard-hat spider")** — lightweight oval headband + overhead straps + flexible outer spacer arms instead of a heavy solid block.
- **PLA-friendly (Ender 3 S1 Pro, 220 × 220 mm bed)** — prints cleanly in PLA with built-in clearance for adhesive foam/neoprene strips on the inner headband.
- **Privacy-first** — raw 3D scans and personal reference photos live strictly inside `scans/` (ignored by `.gitignore`) and are never committed.

## Repository Structure

```text
parametric-helmet-liner/
├── models/     # Parametric SolidCraft CAD source files
├── scripts/    # Python helpers to extract cross-section dimensions from local scans
├── exports/    # Ready-to-slice STL / 3MF files for 3D printing
└── scans/      # Local-only (gitignored) iPhone 3D scans & reference images
```

## Workflow

1. Scan the helmet exterior (with matte masking tape strips if glossy) and head using an iPhone 3D scanner (e.g. Scaniverse or Heges), plus verify scale with a tape measure / reference object.
2. Drop raw `.obj` / `.stl` scan files into `scans/` (gitignored).
3. Extract clean cross-section dimensions via `scripts/` and drive the parametric SolidCraft model.
4. Export printable `.stl` / `.3mf` into `exports/` and slice for PLA (or TPU).

## License

MIT — see [LICENSE](LICENSE).
