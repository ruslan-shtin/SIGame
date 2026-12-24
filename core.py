from state import GameState, Phase, Player
from commands import AddPlayer, StartGame, SelectCell, SelectResponder, Judge


class CoreError(Exception):
    pass


class GameCore:
    def __init__(self, load_bank):
        self.state = GameState()
        self._load_bank = load_bank    # callable() -> list[state.Theme]
        # один раз собираем словарь обработчиков
        self._handlers = {
            AddPlayer:       self._add_player,
            StartGame:       self._start_game,
            SelectCell:      self._select_cell,
            SelectResponder: self._select_responder,
            Judge:           self._judge,
        }

    def apply(self, cmd) -> GameState:
        """Применить команду. Возвращает новое состояние.
        Неверную команду не бросает — кладёт текст в state.error."""
        self.state.error = None
        handler = self._handlers.get(type(cmd))
        if handler is None:
            self.state.error = f"Неизвестная команда: {cmd!r}"
            return self.state
        try:
            handler(cmd)
        except CoreError as e:
            self.state.error = str(e)
        return self.state

    # ---- обработчики ----

    def _add_player(self, cmd: AddPlayer):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Игроков можно добавлять только до старта")
        if cmd.name in self.state.players:
            raise CoreError(f"Игрок {cmd.name!r} уже существует")
        self.state.players[cmd.name] = Player(cmd.name)

    def _start_game(self, cmd: StartGame):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Игра уже идёт")
        if not self.state.players:
            raise CoreError("Нужен хотя бы один игрок")

        # любая проблема загрузки банка — это CoreError, а не падение UI
        try:
            themes = self._load_bank()
        except CoreError:
            raise
        except Exception as e:                      # FileNotFound, JSONDecode, BankError и т. п.
            raise CoreError(f"Не удалось загрузить банк вопросов: {e}")

        if not themes:
            raise CoreError("Банк вопросов пуст")

        self.state.themes = themes
        self.state.phase = Phase.BOARD

    def _select_cell(self, cmd: SelectCell):
        if self.state.phase != Phase.BOARD:
            raise CoreError("Сейчас нельзя выбирать ячейку")
        cell = self._find(cmd.theme, cmd.value)
        if cell.used:
            raise CoreError("Эта ячейка уже сыграна")
        cell.used = True
        self.state.current_cell = cell
        self.state.phase = Phase.QUESTION

    def _select_responder(self, cmd: SelectResponder):
        if self.state.phase != Phase.QUESTION:
            raise CoreError("Сейчас нет активного вопроса")
        if cmd.player not in self.state.players:
            raise CoreError(f"Игрока {cmd.player!r} нет")
        self.state.current_responder = cmd.player
        self.state.phase = Phase.JUDGING

    def _judge(self, cmd: Judge):
        if self.state.phase != Phase.JUDGING:
            raise CoreError("Сейчас некому засчитывать ответ")

        cell = self.state.current_cell
        responder = self.state.current_responder
        if cell is None or responder is None:
            raise CoreError("Состояние повреждено: нет активного вопроса или отвечающего")

        player = self.state.players.get(responder)
        if player is None:
            raise CoreError(f"Игрок {responder!r} не найден")

        delta = cell.value if cmd.correct else -cell.value
        player.score += delta

        self.state.current_cell = None
        self.state.current_responder = None

        if all(c.used for t in self.state.themes for c in t.cells):
            self.state.phase = Phase.END
        else:
            self.state.phase = Phase.BOARD

    def _find(self, theme, value):
        for t in self.state.themes:
            if t.name == theme:
                for c in t.cells:
                    if c.value == value:
                        return c
        raise CoreError(f"Нет ячейки {theme!r}/{value}")