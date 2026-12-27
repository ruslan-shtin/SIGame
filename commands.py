from dataclasses import dataclass

@dataclass(frozen=True)
class AddPlayer:
    name: str

@dataclass(frozen=True)
class StartGame:
    pass

@dataclass(frozen=True)
class SelectCell:
    theme: str
    value: int

@dataclass(frozen=True)
class SelectResponder:
    player: str

@dataclass(frozen=True)
class Judge:
    correct: bool

@dataclass(frozen=True)
class Quit:
    pass

@dataclass(frozen=True)
class SkipQuestion:
    """Пропустить вопрос: никто не отвечает, показать ответ."""
    pass

@dataclass(frozen=True)
class ContinueAfterAnswer:
    """Перейти от показа ответа к следующей ячейке (или к концу партии)."""
    pass

@dataclass(frozen=True)
class SelectBank:
    """Выбрать другую базу вопросов (только в фазе SETUP)."""
    path: str

@dataclass(frozen=True)
class AdjustScore:
    """Начислить (или списать, если delta<0) очки игроку.

    Разрешено только в фазе BOARD — ведущий может «подкрутить»
    счёт между вопросами: дать фору, оштрафовать, исправить ошибку.
    """
    player: str
    delta: int

@dataclass(frozen=True)
class SelectModifierTarget:
    """Выбрать игрока — цель модификатора (украсть / отдать)."""
    player: str

@dataclass(frozen=True)
class FinishGame:
    """Завершить игру досрочно и перейти к финальному экрану.

    Разрешено только в фазе BOARD — ведущий может остановить партию,
    когда посчитает нужным. Победитель определяется по итоговому счёту.
    """
    pass

@dataclass(frozen=True)
class SaveGame:
    """Сохранить игру в файл (только в фазе BOARD)."""
    path: str


@dataclass(frozen=True)
class LoadGame:
    """Загрузить игру из файла (только в фазе SETUP)."""
    path: str