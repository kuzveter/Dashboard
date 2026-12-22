from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleInfo:
    id: str
    title: str
    stage: int
    description: str
    implemented: bool = False  # flipped only when the module is really implemented and tested


MODULES: list[ModuleInfo] = [
    ModuleInfo("command_center", "Command Center", 2, "Сводка состояния компьютера"),
    ModuleInfo("system_monitor", "System Monitor", 2, "CPU, RAM, GPU, диски, сеть, процессы"),
    ModuleInfo("application_hub", "Application Hub", 3, "Каталог установленных программ"),
    ModuleInfo("project_station", "Project Station", 4, "Обнаружение и управление проектами"),
    ModuleInfo("ai_center", "AI Command Center", 5, "AI-инструменты и локальные модели"),
    ModuleInfo("file_commander", "File Commander", 6, "Навигация, поиск, закладки"),
    ModuleInfo("windows_control", "Windows Control", 7, "Автозагрузка, службы, питание, звук"),
    ModuleInfo("digital_analytics", "Digital Analytics", 8, "Локальная аналитика использования"),
    ModuleInfo("system_intelligence", "System Intelligence", 9, "Диагностика и тренды"),
    ModuleInfo("hardware_center", "Hardware Center", 11, "Оборудование: CPU, GPU, память, диски, плата, устройства", True),
    ModuleInfo("backup_center", "Backup Center", 12, "Профили резервного копирования и восстановление", True),
    ModuleInfo("automation_center", "Automation Center", 13, "Сценарии автоматизации", True),
    ModuleInfo("notifications", "Notifications", 9, "Центр уведомлений"),
    ModuleInfo("plugin_manager", "Plugin Manager", 14, "Подключаемые модули и их разрешения", True),
    ModuleInfo("nexus_memory", "Nexus Memory", 15, "Локальная база знаний: заметки, связи, индекс файлов", True),
    ModuleInfo("entity_graph", "Entity Graph", 15, "Граф сущностей: связи приложений, проектов, моделей, заметок", True),
    ModuleInfo("storage_intelligence", "Storage Intelligence", 15, "Анализ занятого места, большие файлы, дубликаты", True),
    ModuleInfo("developer_center", "Environment & Developer", 15, "Инструменты разработки, версии, PATH, git-статус проектов", True),
    ModuleInfo("settings", "Settings & Security", 1, "Тема, приватность, данные, журнал действий", True),
]


def get(module_id: str) -> ModuleInfo:
    for m in MODULES:
        if m.id == module_id:
            return m
    raise KeyError(module_id)
