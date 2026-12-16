# Brand assets

The current Phase 0 brief selects the supplied artwork. General chat described an earlier “Revisit Arc” direction with different colors and typography. Keep that distinction visible until final design approval.

## Sources and exports

All three PNGs are preserved byte-for-byte in `src/assets/brand/originals/`. Coordinates below use top-left pixel origins.

| Input                                  | Use                                                                                                                                                                               |
| -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `primary-concept.png` (2172 × 724)     | Image 1. Extracted the horizontal lockup at (659, 214), 1456 × 320. Removed faint alpha noise and reduced to 910 × 200 for `logo-light.png`.                                      |
| `alternative-concept.png` (2172 × 724) | Image 2. Archived intact. Its sample navy lettering (#010D35) has approximately 1.00:1 contrast against #0B1020, unsuitable for the dark canvas.                                  |
| `standalone-icon.png` (1254 × 1254)    | Image 3. Extracted a 1080 × 1080 square at (86, 89), cleaned near-white noise and masked the ragged outer corners. Exported `logo-mark.png` at 1024 × 1024 and all browser icons. |

`logo-dark.png` is a provisional 910 × 200 recolor of the Image 1 crop using near-white and periwinkle. It preserves the original silhouette and transparency. The decorative `src/assets/steps.svg` is a separate illustration for the temporary screen. All logos remain raster images.

## Browser files

`public/icons/` contains PNG favicons at 16, 32, 192 and 512 pixels. The 16-pixel export uses a tighter 908-pixel source square and light sharpening for readability. The A and arc remain recognizable at tab size, with less separation between individual steps. The ICO contains PNG frames at 16, 32 and 48 pixels. The 180-pixel Apple touch icon uses the square opaque crop. No manifest or service worker is required.

## Usage

Import `BrandLogo` from `src/components/shared/BrandLogo.tsx`. Use `appearance="dark"` for the full logo on dark surfaces. Use `variant="mark"` for the same white tile on either surface. Set one dimension and leave the other automatic, for example `className="w-36 h-auto"`. The default alternative text is “AxiomArc”. Pass `alt=""` only if equivalent adjacent text already labels the brand.
