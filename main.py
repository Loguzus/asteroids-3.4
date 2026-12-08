"""Точка входа, состояния игры, обработка событий и столкновений."""

from __future__ import annotations

import argparse
import os
import random
from enum import Enum

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

import settings as cfg  # noqa: E402
from entities import (  # noqa: E402
    Asteroid,
    Explosion,
    Missile,
    Ship,
    collides,
    direction,
    torus_distance,
)
from graphics import Renderer  # noqa: E402


class State(Enum):
    """Три состояния: начальная заставка, игра и итоговая заставка."""

    TITLE = "title"
    PLAYING = "playing"
    GAME_OVER = "game_over"


class Game:
    """Модель партии, независимая от окна, отрисовки и реальных часов."""

    def __init__(self, rng: random.Random | None = None) -> None:
        """Подготовить начальную заставку с тремя жизнями и нулём очков."""
        self.rng = rng if rng is not None else random.Random()
        self.state = State.TITLE
        self.running = True
        self.paused = False
        self.lives = cfg.INITIAL_LIVES
        self.score = 0
        self.ship: Ship | None = None
        self.asteroids: list[Asteroid] = []
        self.missiles: list[Missile] = []
        self.explosions: list[Explosion] = []
        self.spawn_elapsed = 0.0
        self.background_offset = 0.0

    def start(self) -> None:
        """Начать новую партию, сбросив игровые объекты, счёт и жизни."""
        self.state = State.PLAYING
        self.paused = False
        self.lives = cfg.INITIAL_LIVES
        self.score = 0
        self.ship = Ship.centered()
        self.asteroids.clear()
        self.missiles.clear()
        self.explosions.clear()
        self.spawn_elapsed = 0.0

    def finish(self) -> None:
        """Показать итоговую заставку, сохранив последние счётчики."""
        self.state = State.GAME_OVER
        self.paused = False
        self.ship = None
        self.asteroids.clear()
        self.missiles.clear()
        self.explosions.clear()

    def handle_event(self, event: pygame.event.Event) -> None:
        """Обработать выход, клик по заставке и ручную/автоматическую паузу."""
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.running = False
            elif event.key == pygame.K_p and self.state == State.PLAYING:
                self.paused = not self.paused
        elif event.type == pygame.WINDOWFOCUSLOST:
            if self.state == State.PLAYING:
                self.paused = True
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if (
                event.button == 1
                and self.state != State.PLAYING
                and pygame.Rect(cfg.MENU_RECT).collidepoint(event.pos)
            ):
                self.start()

    def spawn_asteroid(self) -> None:
        """Добавить случайный астероид в безопасной от корабля точке тора."""
        if self.ship is None or len(self.asteroids) >= cfg.MAX_ASTEROIDS:
            return
        radius = self.rng.randint(
            cfg.ASTEROID_RADIUS_MIN, cfg.ASTEROID_RADIUS_MAX
        )
        for _ in range(cfg.SPAWN_ATTEMPTS):
            position = pygame.Vector2(
                self.rng.uniform(0, cfg.WIDTH), self.rng.uniform(0, cfg.HEIGHT)
            )
            gap = torus_distance(position, self.ship.position)
            if gap > radius + self.ship.radius + cfg.SPAWN_SAFE_DISTANCE:
                heading = direction(self.rng.uniform(0, 360))
                speed = self.rng.uniform(
                    cfg.ASTEROID_SPEED_MIN, cfg.ASTEROID_SPEED_MAX
                )
                self.asteroids.append(
                    Asteroid(
                        position,
                        heading * speed,
                        radius,
                        angle=self.rng.uniform(0, 360),
                        spin=self.rng.uniform(
                            -cfg.ASTEROID_SPIN_MAX, cfg.ASTEROID_SPIN_MAX
                        ),
                    )
                )
                return

    def update(
        self,
        dt: float,
        left: bool = False,
        right: bool = False,
        thrust: bool = False,
        fire: bool = False,
    ) -> None:
        """Обновить фон и, если партия активна, выполнить один шаг физики."""
        self.background_offset = (
            self.background_offset + cfg.BACKGROUND_SPEED * dt
        ) % cfg.WIDTH
        if self.state != State.PLAYING or self.paused or self.ship is None:
            return
        for effect in self.explosions:
            effect.update(dt)
        self.explosions = [
            effect for effect in self.explosions if effect.alive
        ]
        self.ship.control(left, right, thrust)
        self.ship.update(dt)
        if fire:
            missile = self.ship.fire()
            if missile is not None:
                self.missiles.append(missile)
        for rock in self.asteroids:
            rock.update(dt)
        for missile in self.missiles:
            missile.update(dt)
        self.missiles = [missile for missile in self.missiles if missile.alive]
        self.resolve_collisions()
        if self.state != State.PLAYING:
            return
        self.spawn_elapsed += dt
        while self.spawn_elapsed >= cfg.SPAWN_INTERVAL:
            self.spawn_elapsed -= cfg.SPAWN_INTERVAL
            self.spawn_asteroid()

    def resolve_collisions(self) -> None:
        """Разрешить попадания ракет, затем одно столкновение с кораблём."""
        destroyed_rocks: set[int] = set()
        destroyed_missiles: set[int] = set()
        for missile_index, missile in enumerate(self.missiles):
            for rock_index, rock in enumerate(self.asteroids):
                if rock_index not in destroyed_rocks and collides(
                    missile, rock
                ):
                    destroyed_rocks.add(rock_index)
                    destroyed_missiles.add(missile_index)
                    self.explosions.append(Explosion(rock.position.copy()))
                    self.score += 1
                    break
        self.asteroids = [
            rock
            for index, rock in enumerate(self.asteroids)
            if index not in destroyed_rocks
        ]
        self.missiles = [
            missile
            for index, missile in enumerate(self.missiles)
            if index not in destroyed_missiles
        ]
        if self.ship is None or self.ship.shield > 0:
            return
        for index, rock in enumerate(self.asteroids):
            if collides(self.ship, rock):
                self.explosions.append(Explosion(rock.position.copy()))
                self.asteroids.pop(index)
                if self.lives == 0:
                    self.finish()
                else:
                    self.lives -= 1
                    self.ship = Ship.centered(cfg.RESPAWN_SHIELD_TIME)
                break


def run(smoke_test: bool = False) -> int:
    """Запустить окно либо короткую проверку тем же кодом без дисплея."""
    if smoke_test:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"
    pygame.display.init()
    pygame.font.init()
    try:
        screen = pygame.display.set_mode((cfg.WIDTH, cfg.HEIGHT))
        pygame.display.set_caption(cfg.TITLE)
        renderer = Renderer(screen)
        game = Game(random.Random(cfg.ART_SEED) if smoke_test else None)
        clock = pygame.time.Clock()
        accumulator = 0.0
        frames = 0
        while game.running:
            elapsed = (
                cfg.FIXED_DT
                if smoke_test
                else min(clock.tick(cfg.FPS) / 1000, cfg.MAX_FRAME_TIME)
            )
            if smoke_test and frames == 1:
                game.handle_event(
                    pygame.event.Event(
                        pygame.MOUSEBUTTONDOWN,
                        button=1,
                        pos=pygame.Rect(cfg.MENU_RECT).center,
                    )
                )
            for event in pygame.event.get():
                game.handle_event(event)
            keys = pygame.key.get_pressed()
            accumulator += elapsed
            while accumulator >= cfg.FIXED_DT:
                game.update(
                    cfg.FIXED_DT,
                    keys[pygame.K_LEFT],
                    keys[pygame.K_RIGHT],
                    keys[pygame.K_UP] or smoke_test,
                    keys[pygame.K_SPACE] or smoke_test,
                )
                accumulator -= cfg.FIXED_DT
            renderer.draw(game)
            pygame.display.flip()
            frames += 1
            if smoke_test and frames >= cfg.SMOKE_TEST_FRAMES:
                break
        if smoke_test:
            print(f"Smoke test OK: {frames} frames rendered.")
        return 0
    finally:
        pygame.quit()


def main() -> int:
    """Разобрать параметры командной строки и запустить приложение."""
    parser = argparse.ArgumentParser(
        description="Астероиды — аркадная игра на Python"
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="проверить запуск и отрисовку без открытия окна",
    )
    args = parser.parse_args()
    return run(args.smoke_test)


if __name__ == "__main__":
    raise SystemExit(main())
