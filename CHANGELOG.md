# CHANGELOG — NEXUS DESK

## 2.0.0-dev — 2026-12-20

### Добавления

- Спецификация Release 2.0 сохранена: `FINAL MASTER DEVELOPMENT PROMPT 2.0.md`.
- STAGE 0: аудит целевой среды `research/environment_audit.md` (Windows 11 IoT LTSC 26100 x64, Python 3.12.10, NVIDIA RTX 3050 + nvidia-smi, 4×NTFS, без elevation).
- Документы управления состоянием: `PROJECT_STATUS.md`, `KNOWN_ISSUES.md`, `CHANGELOG.md`.

### Исправления

- (1.0 → GitHub sync) Локальная копия обновлена до актуальной версии репозитория: фикс стрелок QSpinBox и индикаторов QCheckBox в теме, добавлены иконки arrow_up/down (dark/light).

### Изменения

- Зафиксированы технические решения 2.0: графики — собственный компонент (pyqtgraph не добавляется), Windows API — ctypes (pywin32 не добавляется), WMI/CIM через PowerShell как дополнительный источник данных оборудования.

### Известные проблемы

- NEX-1…NEX-6 — см. `KNOWN_ISSUES.md`.
