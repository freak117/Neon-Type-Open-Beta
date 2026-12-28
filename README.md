# Neon Type 0.1.0 · Open Beta

[English](README.md) | [Русский](README_RU.md)

**[Illustrated beginner guide (PDF, Russian)](docs/Neon-Type-0.1.0-Guide-RU.pdf)** — real screenshots, numbered controls and a step-by-step workflow.

**Windows desktop editor for manga and manhwa localization**

I started Neon Type because I wanted to spend less time moving between different programs while translating a chapter. The idea is to keep cleaning, typesetting and translation edits in one place, without taking the final decision away from the editor.

This is an early beta. You can import pages, mark text regions, edit translations and font styles, clean simple areas or use optional local models, review the result and export PNG pages or a ZIP. The residual-text checker only highlights possible leftovers; it never erases them for you. Complex artwork, colored lettering and unusual speech bubbles still need a human eye.

- Choose **NeonType_Setup_0.1.0.exe** if you'd like to install the program.
- Choose **NeonType_Portable_0.1.0.zip** if you'd rather unpack it and run `NeonType.exe` without installation.
- Neither distribution includes neural network weights. Use the model manager to select what you need, or connect an existing compatible `Data` folder. You can skip model setup and use the manual tools.

If you try the beta, I'd especially like to know which parts of your actual workflow take too many clicks, where cleaning fails and what would make the editor easier to use day to day. Please only share sample pages you have permission to share.

## A look at the workflow

[Original, clean and typeset comparison](examples/workflow.png)

A real page from David Revoy’s webcomic *Pepper&Carrot*, episode 34 (CC BY 4.0). Six selected bubbles in the comparison were cleaned and typeset using Neon Type 0.1.0; regions and Russian translations were supplied manually. Faint traces may remain on close inspection. This is a simple-bubble demonstration, not automatic cleaning over complex artwork. [Artwork credits and license](examples/ATTRIBUTION.md).

![Neon Type editor in Open Beta 0.1.0](examples/editor.png)

The editor keeps the source page, text regions and translation side by side. Drafts remain drafts until approved for export.

![SUUSH — 0.1.0 cleaning comparison](examples/private-evaluation/suush-feature.png)

Private publisher-preview evaluation only; [source, conditions and redistribution caution](examples/GALLERY.md). More examples: [gallery](examples/GALLERY.md) · [settings guide](examples/SETTINGS_GUIDE.md).

### Two adjacent dark balloons

![Two separate regions with RT-DETR](examples/kr06-pair/comparison.png)

Neon Type 0.1.0 detects two distinct Korean text regions on a full page, without manually drawing the boxes. RT-DETR + RapidOCR + Comic Text Detector; both remain pending review. [Example, settings and artwork credits](examples/kr06-pair/README.md).

### Handwritten text on parchment

![Parchment lettering: original, cleaned, Russian typeset](examples/pepper-carrot-parchment/workflow.png)

Five regions selected by hand; Smart Cleaner / Anime-LaMa and classic mask / Anime-LaMa (3 px). Russian lettering added separately in Segoe Print. Export verified after reopening; texture may be slightly smoothed inside the masks. [Settings, original, screenshots and credits](examples/pepper-carrot-parchment/README.md).

## What we've tested

[Selected cleaner research and real comparison images](examples/LAB_RESULTS.md): a color-background and residual-text review, an earlier GPU regression, and a controlled color-on-similar-luminance experiment. The results include misses and false alerts as well as successes. Experimental findings are not claims about the released version.

**What I think works well so far**

- A local, editable workflow from imported pages to PNG/ZIP, with no cloud service required for the manual tools.
- Separate text regions, mask controls and editable styles, so a difficult area can be corrected without redoing the whole page.
- Explicit approval and visual comparison. The residual checker treats its output as a suggestion, not permission to erase.
- The model manager lets you choose which optional models to install rather than downloading a large set of weights with the program.

**Where I'd like to take the project**

- Make the cleaner more reliable on colored lettering, textured art and thin lines.
- Improve bubble detection, Russian line breaking and reusable font and style presets.
- Reduce repetitive actions in the chapter workflow, while leaving a clear way to fix unusual cases.
- Test real exported pages with people who actually clean and typeset manga or manhwa.

I'll keep working on it as time and energy allow. This is a direction, not a feature schedule.

[Build instructions](BUILD.md) · [Release notes](RELEASE_NOTES.md)

[Download v0.1.0](https://github.com/freak117/Neon-Type-Open-Beta/releases/tag/v0.1.0-r2)

## Source layout

- `app/` — editor, cleaning, models and runtime resources.
- `tests/` — regression tests and built-in self-checks.
- `packaging/` — Windows build and installer recipes.
- `tools/` — optional benchmarks, historical tools and release utilities.
- `examples/` — screenshots, sample artwork and selected research.

See [build instructions](BUILD.md) for running the project and its checks. The release tag retains the exact original 0.1.0 source; the current branch has reorganized source, with the same application behavior tested in a separate build.

**License:** A project-wide open-source license has not yet been selected. Third-party notices are retained in `app/adaptive_vendor/NOTICE.txt`.
