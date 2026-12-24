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