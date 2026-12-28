# Neon Type 0.1.0: which settings should I try?

[Русский](SETTINGS_GUIDE_RU.md) · [Real examples and research](LAB_RESULTS.md)

**Start with one region, not the chapter.** The **detector** draws the box; **OCR** reads what's inside; the **mask** selects pixels to erase; the **cleaner** fills those pixels. Changing OCR will not repair an incorrect mask. Compare **Original → Mask → Clean** before applying. Keep an untranslated sound effect protected unless you deliberately want to replace it.

## Finding and reading dialogue

These are **historical QA results** (0.9.2), not a new accuracy test of 0.1.0. “Exact” means the entire reference matched after normalization, ignoring whitespace but retaining case and punctuation. Model weights are optional.

| Situation | First choice | Why / when to switch |
| --- | --- | --- |
| Multiline Korean bubbles | **Whole dialogue · RT-DETR** for regions, **PaddleOCR-VL 1.8** for reading. | With the RT-DETR weight, the KR02 page yielded 9/9 reference dialogue regions. In a separate 33-region Korean subgroup the full pipeline paired 29 boxes: Paddle read 23/33 exactly, Hayai 17/33, Rapid 0/33. Review handwritten or tiny text; these numbers are not a handwriting benchmark. |
| English or Spanish dialogue | **RT-DETR + Paddle** for accuracy. **RapidOCR** is a lighter first attempt if speed matters. | English exact: Paddle 34/42, Rapid 31/42. Spanish: 39/47 vs 24/47. If the box merges lines from two bubbles, correct the box before retrying OCR. |
| Japanese manga | Choose **right-to-left dialogue** when that is the actual reading order. Try **Hayai OCR v2.7**; compare with **Paddle** on a questionable line. | In one 76-region Japanese subgroup, Hayai gave 61 exact, Paddle 60. This was not a comparison of reading-order modes. RT-DETR was not best on every page: in a separate *Black Jack* subgroup it paired 105/162 boxes, versus 120/162 with Rapid + CTD in the earlier comparator. Check missing or oversized boxes. |

## Cleaning a selected region

| Case | Try this in the editor | Evidence and limit |
| --- | --- | --- |
| Dark dialogue in a plain white bubble | **OpenCV · Classic mask · background auto**. Start at **0 px**, increase only if an outline survives. | **0.1.0 example:** seven regions selected manually on *Pepper&Carrot*, with **3 px** in the [demonstration](workflow.png). Faint traces may remain. The `white` and `black` options can fill the whole box; keep `auto` near outlines and artwork. |
| Smooth gradient, thin texture, or lettering across art | Try **Smart cleaner selection · BETA** (“Умный подбор клина · BETA”), **auto**, **0 px**, manual **two-pass off**. The selector chooses the mask and restoration route. | **Historical GPU QA:** on 44 controlled fragments it returned 39 drafts and refused 5. Smooth cases used a local gradient route; harder cases could use LaMa. On one fragment the narrower selection damaged fewer non-letter pixels but removed letters slightly less accurately. View at full resolution; a draft is not approval. |
| Colored or outlined SFX, adjacent strokes or a frame | First decide whether the SFX should stay. If replacing it, inspect **Mask**, especially the outline, dots and neighboring lines. If the mask misses them, **correct it locally** rather than expanding every letter. | **Lab only:** on two known SUUSH/BRRR crops, one CTD mask missed BRRR; a broader mask on SUUSH still missed a dot. The historical SUUSH sweep tried 11 cleaner/mask/expansion combinations; no score identified a universally best setting. No clean-art reference exists for those two crops. |
| Only a faint trace remains | Use **residual review** to inspect the proposed area. Do not treat the overlay as permission to erase. | **Development data:** the review overlay marked two visible text leftovers but also four regions judged clean, including a decorative border. If a candidate touches artwork, keep the previous result or retouch by hand. |

“Smart cleaning (legacy)” is not “Smart cleaner selection · BETA”. Do not copy the old hybrid-mask **4–12 px** SUUSH experiment into the adaptive selector: these are different workflows. For details see [the comparison and its limitations](LAB_RESULTS.md).

*Evidence trail:* December 26 independent detector/OCR QA (0.9.1–0.9.2); December 27 cleaner lab and 44-fragment GPU follow-up (0.9.3.4); December 28 EP34 residual review; 0.1.0 editor labels and [demonstration settings](ATTRIBUTION.md).

## December 28 retest on 0.1.0

SUUSH: Smart cleaning selection BETA, auto background, 0 px, no forced restoration, manually selected region — visually better preserved detail than the archive. BRRR: all three standard combinations refused; with the archived experimental color mask supplied externally, Big-LaMa and Anime-LaMa reproduced the prior pixels exactly. That mask is not an automatic app mode. [Comparisons and exact parameters](GALLERY.md).
