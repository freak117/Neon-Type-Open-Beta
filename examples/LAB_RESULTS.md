# Cleaner research / Исследования клина

[English](#english) | [Русский](#русский)

## English

These are selected results from the development laboratory (December 27–28, 2026), before the Open Beta 0.1.0 packaging. They do not establish that the released application is better than another product.

### Real comic: residual review

![Original, first clean, suggested review marks](lab-residual-review.png)

The three columns show a real input, the first-pass clean, and a review overlay from the experimental residual detector. Artwork: *Pepper&Carrot*, episode 34, [CC BY 4.0, complete credits](ATTRIBUTION.md). The overlay does not remove any pixels.

- On 83 previously used development regions, three independent rule variants produced identical proposed masks. There was zero overlap with the protected-pixel or already-processed support masks.
- Two visible text misses were highlighted (p01-r005 and p07-r001); a protected mark remained untouched (p06-r009).
- Four false alerts on regions judged clean included a decorative bubble border (p08-r006). Automatic removal was **not** validated. This is why the feature is for review, not autonomous erasure.

### Controlled color test (synthetic benchmark, not comic artwork)

18 positive color-on-similar-luminance scenes and 18 paired clean controls; success required localizing at least half the residual glyph core. Actual CTD predictions were evaluated against known masks, including PNG and JPEG variants.

| Approach | Detected residuals | False alerts on clean pairs |
| --- | ---: | ---: |
| Luminance + CTD | 0/18 | 0/18 |
| RGB contrast only | 17/18 | 18/18 |
| RGB + normal CTD | 9/18 | 9/18 |
| Second contrast representation + CTD | 2/18 | 6/18 |

The second representation did not meet the pre-established acceptance criterion. No automatic cleaning change was accepted.

### Earlier GPU regression (0.9.3.3 vs 0.9.3.4)

On identical inputs, 43 of 44 fragment outputs matched pixel-for-pixel; one controlled fragment reduced changes outside known glyph pixels from 6,414 to 3,724, with slightly worse glyph error. On a 20-page chapter with 295 regions, 266 drafts were created; 60 were approved after chapter confirmation, 235 not approved. 50 SFX and 1,021,127 protected pixels were unchanged. The chapter had no clean-art reference, so approval is not proof of artistic quality. The private chapter is not redistributed here.

## Русский

Это выборка результатов лаборатории 27–28 декабря 2026 года, полученных до упаковки Open Beta 0.1.0. Они не доказывают превосходство приложения над конкурентами.

### Реальный комикс: проверка остатков

![Исходник, первый клин, подсветка для проверки](lab-residual-review.png)

Три колонки: исходный фрагмент, первый проход клина и экспериментальная подсветка для проверки. Иллюстрации: *Pepper&Carrot*, эпизод 34, [CC BY 4.0 и полное авторство](ATTRIBUTION.md). Подсветка ничего не стирает.

- На 83 ранее использованных лабораторных областях три варианта правила дали одинаковые предлагаемые маски. Пересечений с защитной маской и уже обработанными пикселями не было.
- Подсвечены два заметных остатка текста (p01-r005, p07-r001); защищённая отметка оставлена без изменений (p06-r009).
- Найдены четыре ложные подсветки на чистых областях; одна попала на декоративную границу облачка (p08-r006). Безопасность автоматического удаления **не подтверждена**.

### Цветные буквы на близком по яркости фоне (синтетический контроль)

18 сцен с цветным остатком и 18 парных чистых сцен; засчитывалась локализация не менее половины ядра букв. Проверялись фактические предсказания CTD и известные маски, в том числе PNG и JPEG.

| Подход | Найдено остатков | Ложная подсветка чистых сцен |
| --- | ---: | ---: |
| Яркость + CTD | 0/18 | 0/18 |
| Только RGB-контраст | 17/18 | 18/18 |
| RGB + штатный CTD | 9/18 | 9/18 |
| Второе контрастное представление + CTD | 2/18 | 6/18 |

Второе представление не прошло заранее заданный критерий. Изменения автоматического клина не приняты.

### Ранее: физический GPU, 0.9.3.3 → 0.9.3.4

43 из 44 контрольных фрагментов совпали попиксельно. В одном контроле изменения пикселей вне известных букв сократились с 6 414 до 3 724, при этом ошибка по буквам немного выросла. На главе 20 страниц / 295 областей подготовлено 266 черновиков, 60 областей утверждены после подтверждения главы, 235 остались неутверждёнными. 50 SFX и 1 021 127 защищённых пикселей не изменены. В главе не было эталонного чистого рисунка, поэтому утверждение не доказывает художественную корректность. Частные тестовые главы здесь не выкладываем.
