# Neon Type 0.1.0 — examples / примеры

[English](#english) | [Русский](#русский) · [Settings guide](SETTINGS_GUIDE.md) · [Настройки](SETTINGS_GUIDE_RU.md)

## English

### Licensed example: dialogue and typesetting

[Full source](source-real.png) · [Cleaned page](cleaned-preview.png) · [Typeset preview](translated-preview.png) · [Editor screenshot](editor.png)

![Actual original, clean, typeset preview](workflow.png)

*Pepper&Carrot*, episode 34, by David Revoy (CC BY 4.0), [full credits and changes](ATTRIBUTION.md). Actual 0.1.0 drafts, manually selected regions. [Residual review and experimental comparisons](LAB_RESULTS.md).

### Two adjacent dark balloons — detection

![Actual RT-DETR region detection](kr06-pair/comparison.png)

Two separate regions on the full Korean page, no manual boxes. RT-DETR + RapidOCR + Comic Text Detector. [Details, settings and CC BY 4.0 attribution](kr06-pair/README.md).

### Handwritten lettering on textured parchment

![Original, clean, Russian typeset](pepper-carrot-parchment/workflow.png)

Five manually selected regions; Smart Cleaner / Anime-LaMa, then classic mask / Anime-LaMa for the signatures. Russian lettering added separately. [Full walkthrough, measured results, screenshots and CC BY 4.0 attribution](pepper-carrot-parchment/README.md).

### Private evaluation: repeat of the December 25 benchmark

**The images below are small excerpts from official publisher previews, not openly licensed examples. Private evaluation only, no redistribution permission verified. Before making this repository public, obtain permission or make a clean public repository without these images in its history.** Do not reuse these excerpts in public announcements.

![SUUSH and BRRR original/archived/current](private-evaluation/sfx-retest.png)

Same original and old archived output (December 25), then actual 0.1.0 output (December 28). *La Manga Roja*: [publisher Maeva official preview, page 4](https://www.maeva.es/libros/lecturas/primeras-paginas_la-manga-roja.pdf). The 0.1.0 smart selection preserves more visible details in SUUSH than the prior output; no clean ground truth exists. BRRR is refused by all three tested standard modes.

![BRRR with supplied mask](private-evaluation/brrr-mask-retest.png)

BRRR was removed in the earlier **experimental color mask** test. With that exact archived mask as an external input, 0.1.0's Big-LaMa restoration (5,833 mask pixels, 5,821 changed) and Anime-LaMa (6,976 mask pixels, 6,975 changed) each reproduced the corresponding earlier output pixel-for-pixel, with zero changes outside the supplied mask. The automatic detector still misses the required color mask; this is a laboratory restoration test, not an automatic feature.

![Red caption, dense hatching, angled sign](private-evaluation/texture-retest.png)

*Purgatory Funeral Cakes*, Sanho: [official Dark Horse sampler](https://images.darkhorse.com/libraries/downloads/LIBCON25_SAMPLER_MANHWA_EDIT.pdf), pages 94, 77, 91 respectively. Results for one region at a time; the archived full-page output may also have cleaned nearby text. The 0.1.0 smart route refused the angled sign rather than silently overwriting the drawing. The hatching example has a remaining stroke. No art-quality ground truth was available.

**Retest conditions:** 0.1.0 source corresponding to the release, local RTX 4090, same original SHA-256 verified, no external API, manual fixed region, old recipe Smart (legacy) + hybrid mask + 4 px + force; current recipe Smart selection BETA + hybrid setting + 0 px + auto background + no force; optional Big-LaMa + CTD + 4 px for sounds. Each of the 12 runs made zero changes outside its selected box; 0 means refusal or unchanged output, not proof of good cleaning. [Machine-readable measurements](private-evaluation/retest-results.json). The supplied-mask comparison is separate.

## Русский

### Обычные диалоги и тайп

[Оригинал](source-real.png) · [Клин](cleaned-preview.png) · [Тайп](translated-preview.png) · [Скриншот редактора](editor.png)

Реальная страница *Pepper&Carrot*, эпизод 34, CC BY 4.0. [Авторство и лицензия](ATTRIBUTION.md). [Исследование остатков](LAB_RESULTS.md#русский).

### Два соседних чёрных облачка — детекция

[Сравнение: оригинал и две отдельные рамки](kr06-pair/comparison.png) · [Инструменты, результат и авторство CC BY 4.0](kr06-pair/README.md). RT-DETR + RapidOCR + Comic Text Detector; рамки не пересекаются, распознавание текста отдельно не подтверждено.

### Рукописный текст на фактурном пергаменте

[Оригинал, клин и русский тайп](pepper-carrot-parchment/workflow.png) · [Инструменты, результат, скриншоты и авторство CC BY 4.0](pepper-carrot-parchment/README.md). Пять участков выделены вручную, использованы Умный подбор / Anime-LaMa и классическая маска / Anime-LaMa; русский текст добавлен отдельно.

### Приватная лаборатория: повтор сравнения от 25 декабря

**Следующие изображения — небольшие фрагменты официальных издательских превью. Право на открытую перепубликацию не подтверждено. Только для приватной оценки; перед открытием репозитория получить разрешение или создать чистый публичный репозиторий без этих изображений в истории. Не использовать в публичном анонсе.**

[Сравнение SUUSH и BRRR](private-evaluation/sfx-retest.png) — *La Manga Roja*, [официальный пример Maeva, страница 4](https://www.maeva.es/libros/lecturas/primeras-paginas_la-manga-roja.pdf). Архив от 25 декабря и фактический повтор в 0.1.0 от 28 декабря. У SUUSH визуально лучше сохранены тонкие линии и рисунок; BRRR автоматически не стёрт, программа отказалась.

[BRRR: точный повтор с сохранённой маской](private-evaluation/brrr-mask-retest.png) — прежний результат был получен с экспериментальной цветовой маской. При подаче **той же маски извне** Big-LaMa и Anime-LaMa в текущей 0.1.0 повторяют предыдущий результат пиксель в пиксель. Маски 5 833 и 6 976 пикселей, изменения 5 821 и 6 975, за пределами масок — ноль. Это подтверждает восстановление при заданной маске, а не автоматическое обнаружение цветного звука.

[Градиент, штриховка и вывеска](private-evaluation/texture-retest.png) — *Purgatory Funeral Cakes*, Sanho, [официальный сэмплер Dark Horse](https://images.darkhorse.com/libraries/downloads/LIBCON25_SAMPLER_MANHWA_EDIT.pdf), страницы 94, 77 и 91. Новый подбор клина оставил штрих в сложном примере и отказался стирать наклонную вывеску. У старой обработки всей страницы могли быть удалены соседние реплики; новый тест обрабатывал одну рамку.

**Условия прогона:** точные исходники 0.1.0, RTX 4090, совпадение SHA-256 исходных изображений, без облачного API; фиксированные рамки вручную. Старый рецепт: «Умная очистка (прежняя)», гибридная маска, 4 px, принудительно. Новый: «Умный подбор клина · BETA», гибридная настройка, auto, 0 px, без принудительной очистки. У звуков дополнительно Big-LaMa + CTD + 4 px. 12 прогонов, ноль изменённых пикселей за рамками; нулевое изменение внутри рамки может означать отказ, не успех. Эталонного чистого рисунка нет. [Метрики и координаты](private-evaluation/retest-results.json).

[Шпаргалка проверенных настроек](SETTINGS_GUIDE_RU.md) · [Исследования клина](LAB_RESULTS.md#русский)
