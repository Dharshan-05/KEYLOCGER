"""Sample Demonstration Game: Nebula Drift (clearly labelled demo project)."""

class PlayerShip:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y

    def move(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy


def run_game() -> None:
    ship = PlayerShip(0.0, 0.0)
    ship.move(1.0, 2.0)
