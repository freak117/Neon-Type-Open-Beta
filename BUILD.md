# Building Neon Type 0.1.0

Windows x64, Python 3.13 (the beta was built with PyInstaller 6.22.3 and Inno Setup 6.5.3).

Use a clean Python environment with the runtime dependencies listed in `requirements.txt`, plus PyInstaller, RapidOCR, ONNX Runtime, OpenCV, and cryptography. The model manager installs compatible optional runtimes and model weights separately. The source and release packages do not ship model weights; do not put local model files in Git.

From this source directory, build the updater first and the application second:

```powershell
python -m PyInstaller --noconfirm --distpath "..\updaterdist" --workpath "..\updaterwork" NeonTypeUpdater.spec
python -m PyInstaller --noconfirm --distpath "..\dist" --workpath "..\work" NeonType.spec
```

With a compatible Inno Setup compiler installed, compile `NeonType_setup.iss`. It expects that `..\dist\NeonType\NeonType.exe` and the matching `_internal` payload exist. Build outputs do not belong in the repository. The installer intentionally excludes neural weights. This is a private beta; a clean third-party redistribution/license audit and a separate fresh-environment dependency-install test remain to be done before public distribution.

## Сборка

Собственная копия приложения собирается из этих исходников под Windows x64, Python 3.13. Сначала соберите updater, затем основной EXE командами выше, используя отдельное окружение с зависимостями. Установщик компилируется из `NeonType_setup.iss` в Inno Setup. Папки `dist`, `work` и установленные модели не включаются в Git. Автоматический источник обновлений не настроен. Перед публичной публикацией отдельно проверим лицензии и сборку на чистой системе.
