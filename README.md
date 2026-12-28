# Neon Type 0.1.0 · Open Beta

**Windows desktop editor for manga and manhwa localization**

I started Neon Type because I wanted to spend less time moving between different programs while translating a chapter. The idea is to keep cleaning, typesetting and translation edits in one place, without taking the final decision away from the editor.

This is an early beta. You can import pages, mark text regions, edit translations and font styles, clean simple areas or use optional local models, review the result and export PNG pages or a ZIP. The residual-text checker only highlights possible leftovers; it never erases them for you. Complex artwork, colored lettering and unusual speech bubbles still need a human eye.

- Choose **NeonType_Setup_0.1.0.exe** if you'd like to install the program.
- Choose **NeonType_Portable_0.1.0.zip** if you'd rather unpack it and run `NeonType.exe` without installation.
- Neither distribution includes neural network weights. Use the model manager to select what you need, or connect an existing compatible `Data` folder. You can skip model setup and use the manual tools.

If you try the beta, I'd especially like to know which parts of your actual workflow take too many clicks, where cleaning fails and what would make the editor easier to use day to day. Please only share sample pages you have permission to share.

## A look at the workflow

![Original, clean background and typeset preview](examples/workflow.png)

This is an original synthetic test page, rendered with Neon Type's actual classical cleaner and typesetting preview. It demonstrates the simple-bubble workflow, not removal over complex artwork.

![Neon Type editor in Open Beta 0.1.0](examples/editor.png)

The editor keeps the source page, text regions and translation side by side. Drafts remain drafts until approved for export.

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

---

## Русский

**Редактор для перевода и оформления манги и манхвы под Windows**

Neon Type появился из простой мысли: хочется тратить меньше времени на переключение между разными программами при работе над главой. Я хочу собрать клин, тайп и редактирование перевода в одном месте, сохранив за редактором возможность решать, какой результат принять.

Это ранняя бета. Программа умеет импортировать страницы, работать с текстовыми областями, редактировать перевод и стиль шрифта, чистить простые участки вручную или с помощью дополнительных локальных моделей, показывать результат и экспортировать страницы в PNG либо ZIP. Проверка остатков текста только подсвечивает возможные следы: сама ничего не стирает. Сложные рисунки, цветные надписи и необычные облачка пока требуют ручного контроля.

- **NeonType_Setup_0.1.0.exe** — обычный установщик.
- **NeonType_Portable_0.1.0.zip** — готовая программа, распакуйте архив и запустите `NeonType.exe`.
- Веса нейросетей в поставку не входят. Нужные модели можно установить через менеджер или подключить существующую совместимую папку `Data`. Установку моделей можно пропустить и пользоваться ручными инструментами.

Если попробуете бету, мне особенно интересно, где в вашем обычном процессе приходится делать лишние действия, где плохо работает клин и чего не хватает для удобной работы каждый день. Пожалуйста, прикладывайте только те примеры страниц, которыми вы вправе делиться.

## Пример работы

![Исходник, чистый фон и превью тайпа](examples/workflow.png)

Это специально нарисованная тестовая страница, которую обработал настоящий классический клинер Neon Type. Пример показывает простой рабочий сценарий, а не восстановление сложной иллюстрации.

![Редактор Neon Type Open Beta 0.1.0](examples/editor.png)

В редакторе видно исходную страницу, отдельные текстовые области и перевод. Черновики не становятся утверждёнными сами собой.

**Что уже считаю сильными сторонами**

- Локальная работа с главой от импорта до экспорта PNG/ZIP, без облачных сервисов для ручных инструментов.
- Отдельные области, маски и стили: сложное место можно исправить отдельно, не переделывая всю страницу.
- Сравнение и явное подтверждение результата. Подсветка остаточного текста только помогает найти место для проверки.
- Возможность выбирать нужные модели и не скачивать сразу все веса.

**Что хотелось бы сделать дальше**

- Улучшить клин цветных надписей, фактурного рисунка и тонких линий.
- Улучшить поиск облачков, переносы русского текста и переиспользуемые стили и шрифты.
- Сократить рутинные действия при работе над главой, сохранив ручную правку сложных случаев.
- Проверить готовые страницы вместе с людьми, которые действительно занимаются клином и тайпом.

Буду развивать проект по мере сил и свободного времени. Это планы, а не обещание сроков.

[Инструкция по сборке](BUILD.md) · [Описание версии](RELEASE_NOTES.md)

**Лицензия / License:** пока условия открытой публикации проекта не выбраны. Лицензии сторонних компонентов сохранены (см. `adaptive_vendor/NOTICE.txt`). / A project-wide open-source license has not yet been selected. Third-party notices are retained.
