# Надпись на пергаменте · Lettering on parchment

![Original / Clean / Russian typeset](workflow.png)

**RU.** Пять участков на свитке выделены вручную. Заголовок и нижнюю фразу убрал «Умный подбор клина»: режим маски «Гибридная» в интерфейсе, расширение 0 px; умный режим сам построил маску и выбрал Anime-LaMa. Для трёх подписей сработали Anime-LaMa + классическая маска, расширение 3 px. Фон автоматически, без принудительной заливки и второго прохода. Нижнюю строку в этом прогоне дорисовывать кистью не понадобилось. Одним пресетом это не получилось: умный режим остановился на трёх подписях.

Остальные реплики и рисунок вокруг свитка не менялись. Русский текст подготовлен для демонстрации, внесён отдельно и не является выводом OCR/автоперевода. Шрифт Segoe Print, тёмно-коричневый, фактические кегли 24–37 px на странице 2481×3503. Это результат восстановления, а не оригинальный «чистый слой»: вблизи букв фактура местами сглажена, мелкие подписи удобнее смотреть в масштабе.

**EN.** Five text regions on the parchment were selected by hand. Smart Cleaner chose Anime-LaMa for the heading and dedication (hybrid selected, 0 px expansion; Smart creates its own mask). The three signatures used Anime-LaMa with the classic mask expanded by 3 px. No force fill, second pass or brush strokes. Smart alone declined to clean the three signatures. The Russian adaptation was typeset separately in Segoe Print; this is not OCR or machine translation. Texture inside the letter masks is reconstructed, not a reference clean plate.

[Original panel](original-panel.png) · [Clean only](clean-panel.png) · [Russian typeset](typed-panel.png) · [Clean preview in Neon Type](ui-clean.png) · [Approved typeset in Neon Type](ui-typed-approved.png)

**Verification.** Stock Neon Type 0.1.0, five confirmed regions. Clean preview and typed result had zero changed pixels outside the five selected rectangles; the exported PNG contains the same pixels as the reviewed typed preview, including after saving and reopening. [Settings / local provenance without machine paths](proof.json).

## Credits / attribution

Artwork and story: **David Revoy**. *Pepper&Carrot*, episode 32, **The Battlefield**, page 3. Korean localization: **Jihoon Kim**. [Official Korean source and full episode credits](https://www.peppercarrot.com/kr/webcomic-sources/ep32_The-Battlefield__files.html) · [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).

Beta readers: Arlo James Barnes, Craig Maloney, Martin Disch, Nicolas Artance, Parnikkapore, Stephen Paul Weber, Valvin, Vejvej. Hereva universe: original creator David Revoy; lead director Craig Maloney; writers Craig Maloney, Nicolas Artance, Scribblemaniac, Valvin; contributors Alex Gryson, CGand, Hali, Marno van der Maas, Moini, Willem Sonke.

Changes for this example: crops and comparison layout; selective text removal and original Russian demo lettering in Neon Type. No existing Russian artwork or clean plate was used. This is a third-party software demonstration, not an endorsement by the comic creators. The image credit is separate from the software license; font files are not included.
