# Модули
Command Center, System Monitor, Application Hub, Project Station, AI Command Center, File Commander, Windows Control, Digital Analytics, System Intelligence, Notifications, Settings — каждый в `src/nexus/modules/<имя>` (логика) и `src/nexus/ui/pages/<имя>_page.py` (интерфейс).
Известные пределы: GPU — только NVIDIA (nvidia-smi); сеть по процессам — UNKNOWN; модель диска — UNKNOWN; переключение аудио-устройств недоступно; изменение сетевой конфигурации не реализовано; квантование GGUF определяется по имени файла.
