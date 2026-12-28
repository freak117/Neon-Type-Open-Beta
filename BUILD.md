# Building Neon Type 0.1.0

Windows x64, Python 3.13 (the beta was built with PyInstaller 6.22.3 and Inno Setup 6.5.3).

Use a clean Python environment with the runtime dependencies listed in `requirements.txt`, plus PyInstaller, RapidOCR, ONNX Runtime, OpenCV, and cryptography. The model manager installs compatible optional runtimes and model weights separately. The source and release packages do not ship model weights; do not put local model files in Git.

From this source directory, build the updater first and the application second:

```powershell
python -m PyInstaller --noconfirm --distpath "..\updaterdist" --workpath "..\updaterwork" packaging\NeonTypeUpdater.spec
python -m PyInstaller --noconfirm --distpath "..\dist" --workpath "..\work" packaging\NeonType.spec
```

With a compatible Inno Setup compiler installed, compile `packaging/NeonType_setup.iss`. It expects that `..\dist\NeonType\NeonType.exe` and the matching `_internal` payload exist. Build outputs do not belong in the repository. The installer intentionally excludes neural weights. This is a private beta; a clean third-party redistribution/license audit and a separate fresh-environment dependency-install test remain to be done before public distribution.

## Сборка

Собственная копия приложения собирается из этих исходников под Windows x64, Python 3.13. Сначала соберите updater, затем основной EXE командами выше, используя отдельное окружение с зависимостями. Установщик компилируется из `packaging/NeonType_setup.iss` в Inno Setup. Папки `dist`, `work` и установленные модели не включаются в Git. Автоматический источник обновлений не настроен. Перед публичной публикацией отдельно проверим лицензии и сборку на чистой системе.

## Packaging the third-party notices / Комплект сторонних лицензий

The main PyInstaller recipe verifies the files in `packaging/ThirdParty/` against `packaging/THIRD_PARTY_SHA256SUMS.txt` and places them in `ThirdParty/` next to the executable. Include this whole directory in the portable ZIP; the Inno recipe includes the same directory in Setup. Unpack a portable update into a fresh folder (do not overlay the old ZIP); preserve your own `Data/` separately. Source sidecars such as the version-matched OpenCV/FFmpeg archive belong next to release downloads, not inside the program or its runtime. They do not clear every remaining redistribution question. See `ThirdParty/SOURCE_ACCESS.md` for current limitations.

При сборке проверяются хэши файлов `packaging/ThirdParty/`; копия помещается рядом с EXE в `ThirdParty/`. Она нужна и в portable, и в установщике. Portable-обновление распаковывайте в новый каталог, сохраняя собственную `Data/`. Архивы соответствующих исходников распространяются отдельно от приложения. Наличие текстов лицензий само по себе не означает готовность к внешней раздаче.

## Source layout / Структура исходников

| Directory | Contents |
| --- | --- |
| `manga_studio.py` | Desktop entry point. From this directory: `python manga_studio.py`. |
| `app/` | Editor, clean-up routines, model management, updater, worker scripts and runtime resources. |
| `app/adaptive_vendor/` | Bundled third-party code and its original notices. |
| `tests/` | Regression checks. Names such as `test_v085.py` record when a check was added; they are not other releases. Some are used by the EXE self-test flags. |
| `packaging/` | Active PyInstaller specs, version metadata and the Inno Setup recipe. |
| `tools/benchmarks/` | Optional benchmarks; inputs are **not** shipped. Set `NEON_LAB_ROOT` to the parent of the external laboratory tree and optionally `NEON_BENCH_OUTPUT`. |
| `tools/release/` | Optional release-maintainer tools. Not used for normal startup. |
| `tools/history/` | Old one-time source migrations and an obsolete build recipe (text only). Do **not** reapply them to this release. |
| `examples/` | Illustrations used in the project documentation. |

Быстрая проверка запуска: `python manga_studio.py --smoke-test`. Отдельный тест из корня: `python -m tests.test_png_export`. Для проверки интерфейса без окна задайте `QT_QPA_PLATFORM=offscreen`; используйте отдельные рабочий каталог и профиль, чтобы не менять настройки пользователя. Некоторые проверки требуют дополнительных моделей, лабораторных данных или ручного подтверждения.

For a headless checkout smoke test, set `QT_QPA_PLATFORM=offscreen` and use an isolated QA profile and working directory. Run the entry point with `--smoke-test`. Standalone checks can also be run from the project root, e.g. `python -m tests.test_png_export`. Not all historical checks are fixture-free or noninteractive.
