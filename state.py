"""Состояние игры — «снимок» партии, который видит визуализатор.

Здесь живут:
  * `Phase`     — фаза игры (SETUP → BOARD → QUESTION → JUDGING → END)
  * `Player`    — имя + счёт
  * `Cell`      — runtime-ячейка доски (с флагом `used`)
  * `Theme`     — группа ячеек
  * `GameState` — контейнер всего перечисленного + поля текущего хода

Контракт с ядром: `GameCore.apply(cmd)` мутирует `GameState` **in-place**
и возвращает его же. Визуализатор читает state и отрисовывает. Визуализатор
не должен мутировать state — если ему нужно что-то изменить в мире, он
отправляет новую команду через контроллер.

Важно: `state.Cell` / `state.Theme` — **не то же самое**, что
`question_bank.Cell` / `question_bank.Theme`. Разница:

    question_bank.Cell   →  value, question, answer         (хранится на диске)
    state.Cell           →  + theme, used                   (живёт только в партии)

`used` — runtime-флаг, который ставится в `_select_cell` и никогда не
попадает в JSON-банк. Конвертер `to_state_themes()` (в `question_bank.py`)
создаёт **новые** объекты с `used=False` при каждом старте игры — именно
поэтому мутация состояния не портит банк.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional

__all__ = ["Phase", "Player", "Cell", "Theme", "GameState"]


# ======================================================================
#  Фаза
# ======================================================================

class Phase(Enum):
    """Фаза игры. Определяет, какие команды допустимы в ядре.

    Переходы (все — через `GameCore.apply`):
        SETUP    ──StartGame────────►  BOARD
        BOARD    ──SelectCell───────►  QUESTION
        QUESTION ──SelectResponder──►  JUDGING
        QUESTION ──SkipQuestion─────►  ANSWER_SHOW
        UDGING   ──Judge(true)──────►  BOARD  / END
        JUDGING  ──Judge(false)─────►  QUESTION  (есть ещё игроки)
                                    ANSWER_SHOW  (все ошиблись)
        ANSWER_SHOW ──ContinueAfterAnswer──► BOARD / END

    Обратных переходов нет: одна партия — один проход по доске.
    """
    SETUP    = auto()     # набор игроков (add_player)
    BOARD    = auto()     # ждём выбор ячейки (select_cell)
    QUESTION = auto()     # показан вопрос, ждём отвечающего (select_responder)
    CAT_SELECT  = auto()   # «кот в мешке»: назначаем «жертву» до объявления вопроса
    MODIFIER_TARGET = auto()   # выбор жертвы/получателя модификатора
    JUDGING  = auto()     # отвечающий выбран, ждём вердикт (judge)
    ANSWER_SHOW = auto()  # показ правильного ответа
    END      = auto()     # все ячейки сыграны


# ======================================================================
#  Игрок
# ======================================================================

@dataclass
class Player:
    """Игрок и его счёт.

    `score` может уходить в минус — в классической «Своей игре»
    это допустимо (неверный ответ списывает стоимость вопроса).
    """
    name: str
    score: int = 0


# ======================================================================
#  Ячейка и тема (runtime-версии)
# ======================================================================

@dataclass
class Cell:
    """Ячейка доски во время партии.

    Поля `theme` и `used` — runtime-специфичные:
      * `theme` — имя темы-владельца. Нужно, чтобы показать
                  «Космос / 100» в панели вопроса и чтобы найти
                  ячейку по (theme, value) в `_find`.
      * `used`  — пометка «уже сыграна». Ставится в `_select_cell`,
                  читается в `_judge` (для определения `END`),
                  отображается в визуализаторах как «—».
    """
    theme: str
    value: int
    question: str
    answer: str
    used: bool = False
    cat_in_bag: bool = False
    modifier: Optional[dict] = None
    image: Optional[str] = None


@dataclass
class Theme:
    """Тема — группа ячеек с общим названием."""
    name: str
    cells: list[Cell] = field(default_factory=list)

    def values(self) -> list[int]:
        """Стоимости ячеек в порядке хранения. Удобно для тестов
        и отладки: `theme.values() == [100, 200, 300]`."""
        return [c.value for c in self.cells]


# ======================================================================
#  Состояние партии
# ======================================================================

@dataclass
class GameState:
    """Полное состояние партии в конкретный момент.

    Поля:
      players            — {имя: Player}, порядок вставки сохраняется
                           (важно для стабильного отображения списка
                           в Combobox'е GUI и подсказке терминала)
      themes             — темы банка, загруженные в `StartGame`;
                           до старта — пустой список
      phase              — текущая фаза (см. `Phase`)
      current_cell       — выбранная ячейка; не None только в
                           фазах QUESTION и JUDGING
      current_responder  — имя отвечающего; не None только в JUDGING
      error              — текст последней ошибки ядра; None, если
                           последняя команда прошла успешно

    Инварианты, которые поддерживает ядро (и проверяют тесты):
      * `phase == SETUP`    ⇒ `themes == []`, `current_* is None`
      * `phase == BOARD`    ⇒ `current_cell is None`, `current_responder is None`
      * `phase == QUESTION` ⇒ `current_cell is not None`, `current_responder is None`
      * `phase == JUDGING`  ⇒ `current_cell is not None`, `current_responder is not None`
      * `phase == END`      ⇒ `all_cells_used()` истинно, `current_* is None`

    Визуализатор **не проверяет** эти инварианты — он доверяет ядру.
    Аномалия в state (например, `current_cell is None` в JUDGING)
    означает баг в ядре или ручную правку состояния; `_judge` такие
    случаи отлавливает и кладёт текст в `error`, чтобы UI не упал.
    """
    players: dict[str, Player] = field(default_factory=dict)
    themes: list[Theme] = field(default_factory=list)
    phase: Phase = Phase.SETUP
    current_cell: Optional[Cell] = None
    current_responder: Optional[str] = None
    wrong_responders: set[str] = field(default_factory=set)
    error: Optional[str] = None
    info: Optional[str] = None 

    # Путь к файлу базы вопросов, выбранный пользователем.
    # None → будет использован путь по умолчанию, зашитый в load_bank.
    bank_path: Optional[str] = None

    def all_cells_used(self) -> bool:
        """Все ли ячейки сыграны.

        Используется ядром для перехода `JUDGING → END`. Для пустого
        `themes` возвращает `True` (что логично: «все 0 ячеек сыграны»,
        но в реальной игре пустой банк отсекается ещё в `_start_game`,
        поэтому сюда пустой список не попадает).
        """
        return all(c.used for t in self.themes for c in t.cells)