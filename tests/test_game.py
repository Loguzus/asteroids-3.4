"""Проверки правил задания, граничных случаев и настоящей отрисовки."""

import math
import os
import random
import unittest

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import pygame  # noqa: E402

import settings as cfg  # noqa: E402
from entities import (  # noqa: E402
    Asteroid,
    Body,
    Explosion,
    Missile,
    Ship,
    collides,
    direction,
    torus_distance,
)
from graphics import Renderer, wrapped_blit  # noqa: E402
from main import Game, State  # noqa: E402


def rock_at(x: float, y: float, radius: float = 30) -> Asteroid:
    """Создать неподвижный астероид для точного сценария столкновения."""
    return Asteroid(pygame.Vector2(x, y), pygame.Vector2(), radius)


class PhysicsTests(unittest.TestCase):
    """Проверки движения, управления, тора и сроков жизни объектов."""

    def test_wrap_preserves_velocity_and_spin(self) -> None:
        """Перенос через угол сохраняет линейную и угловую скорость."""
        body = Body(
            pygame.Vector2(cfg.WIDTH - 1, 1),
            pygame.Vector2(20, -40),
            10,
            angle=350,
            spin=50,
        )
        body.update(0.1)
        self.assertEqual(body.position, pygame.Vector2(1, cfg.HEIGHT - 3))
        self.assertEqual(body.velocity, pygame.Vector2(20, -40))
        self.assertEqual(body.spin, 50)
        self.assertEqual(body.angle, 355)

    def test_torus_collision_across_corner(self) -> None:
        """Противоположные углы являются соседними точками тора."""
        a = rock_at(2, 2, 5)
        b = rock_at(cfg.WIDTH - 2, cfg.HEIGHT - 2, 5)
        self.assertAlmostEqual(
            torus_distance(a.position, b.position), math.sqrt(32)
        )
        self.assertTrue(collides(a, b))

    def test_acceleration_and_engine_state(self) -> None:
        """Двигатель ускоряет корабль по направлению носа."""
        ship = Ship.centered()
        ship.control(False, False, True)
        ship.update(0.1)
        self.assertTrue(ship.thrusting)
        self.assertLess(ship.velocity.y, 0)
        self.assertAlmostEqual(ship.velocity.x, 0)
        ship.control(False, False, False)
        self.assertFalse(ship.thrusting)

    def test_drag_reaches_exact_stop(self) -> None:
        """Без двигателя скорость монотонно уменьшается до полного нуля."""
        ship = Ship.centered()
        ship.velocity.update(200, 80)
        for _ in range(1200):
            previous = ship.velocity.length()
            ship.update(cfg.FIXED_DT)
            self.assertLessEqual(ship.velocity.length(), previous)
        self.assertEqual(ship.velocity, pygame.Vector2())

    def test_rotation_and_speed_limit(self) -> None:
        """Поворот работает в обе стороны, двигатель не превышает лимит."""
        ship = Ship.centered()
        ship.control(False, True, True)
        ship.update(0.1)
        self.assertAlmostEqual(
            ship.angle, (-90 + cfg.SHIP_TURN_SPEED * 0.1) % 360
        )
        ship.control(True, False, True)
        self.assertEqual(ship.spin, -cfg.SHIP_TURN_SPEED)
        ship.control(False, False, True)
        for _ in range(600):
            ship.update(cfg.FIXED_DT)
        self.assertLessEqual(ship.velocity.length(), cfg.SHIP_MAX_SPEED + 1e-8)

    def test_missile_nose_heading_and_constant_speed(self) -> None:
        """Ракета выходит из носа, не наследуя скорость корабля."""
        ship = Ship.centered()
        ship.angle = 37
        ship.velocity.update(-140, 200)
        missile = ship.fire()
        self.assertIsNotNone(missile)
        expected = ship.position + direction(ship.angle) * cfg.SHIP_NOSE
        self.assertLess(missile.position.distance_to(expected), 1e-8)
        self.assertAlmostEqual(missile.velocity.length(), cfg.MISSILE_SPEED)
        self.assertLess(
            missile.velocity.normalize().distance_to(direction(37)), 1e-8
        )
        velocity = missile.velocity.copy()
        missile.update(0.1)
        self.assertEqual(missile.velocity, velocity)

    def test_missile_expires_at_edge(self) -> None:
        """Выстрел за границу и пересечение края завершают полёт."""
        ship = Ship.centered()
        ship.position.update(cfg.WIDTH - 2, 200)
        ship.angle = 0
        self.assertFalse(ship.fire().alive)
        ship.cooldown = 0
        ship.position.x -= cfg.SHIP_NOSE
        missile = ship.fire()
        self.assertTrue(missile.alive)
        missile.update(cfg.FIXED_DT)
        self.assertFalse(missile.alive)

    def test_missile_lifetime_and_range(self) -> None:
        """Даже с дискретным шагом ракета не проходит меньшую сторону поля."""
        missile = Ship.centered().fire()
        distance = 0.0
        while missile.alive:
            missile.update(cfg.FIXED_DT)
            distance += cfg.MISSILE_SPEED * cfg.FIXED_DT
        self.assertLess(distance, min(cfg.WIDTH, cfg.HEIGHT))
        self.assertFalse(missile.alive)

    def test_fire_cooldown(self) -> None:
        """Перезарядка препятствует выстрелу на каждом шаге физики."""
        ship = Ship.centered()
        self.assertIsNotNone(ship.fire())
        self.assertIsNone(ship.fire())
        ship.update(cfg.FIRE_INTERVAL)
        self.assertIsNotNone(ship.fire())

    def test_explosion_advances_and_expires(self) -> None:
        """Эффект последовательно использует все кадры и затем удаляется."""
        effect = Explosion(pygame.Vector2())
        observed = set()
        for index in range(cfg.EXPLOSION_FRAMES):
            effect.age = (index + 0.25) / cfg.EXPLOSION_FPS
            observed.add(effect.frame)
        self.assertEqual(observed, set(range(cfg.EXPLOSION_FRAMES)))
        effect.update(cfg.EXPLOSION_DURATION)
        self.assertFalse(effect.alive)


class GameTests(unittest.TestCase):
    """Сценарии партии, обработки событий, генерации и столкновений."""

    def setUp(self) -> None:
        """Создать независимую модель со стабильной случайной генерацией."""
        self.game = Game(random.Random(123))

    def test_initial_state(self) -> None:
        """Заставка содержит 3 жизни и 0 очков; корабля ещё нет."""
        self.assertEqual(self.game.state, State.TITLE)
        self.assertEqual((self.game.lives, self.game.score), (3, 0))
        self.assertIsNone(self.game.ship)
        self.game.update(2)
        self.assertFalse(self.game.asteroids)

    def test_only_left_click_inside_menu_starts(self) -> None:
        """Клавиши и клики вне заставки не запускают игру."""
        rect = pygame.Rect(cfg.MENU_RECT)
        for event in [
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE),
            pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0)),
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, button=1, pos=rect.bottomright
            ),
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, button=3, pos=rect.center
            ),
        ]:
            self.game.handle_event(event)
            self.assertEqual(self.game.state, State.TITLE)
        self.game.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, button=1, pos=rect.topleft
            )
        )
        self.assertEqual(self.game.state, State.PLAYING)
        self.assertEqual(
            self.game.ship.position,
            pygame.Vector2(cfg.WIDTH / 2, cfg.HEIGHT / 2),
        )
        self.assertEqual(self.game.ship.velocity, pygame.Vector2())

    def test_background_moves_on_title_and_game_over(self) -> None:
        """Скорость динамического фона не зависит от состояния партии."""
        self.game.update(0.5)
        self.assertAlmostEqual(
            self.game.background_offset, cfg.BACKGROUND_SPEED * 0.5
        )
        self.game.finish()
        self.game.update(0.5)
        self.assertAlmostEqual(
            self.game.background_offset, cfg.BACKGROUND_SPEED
        )

    def test_spawn_interval_and_limit(self) -> None:
        """Генератор соблюдает интервал и верхнюю границу количества."""
        self.game.start()
        self.game.update(cfg.SPAWN_INTERVAL - 0.01)
        self.assertEqual(len(self.game.asteroids), 0)
        self.game.update(0.02)
        self.assertEqual(len(self.game.asteroids), 1)
        for _ in range(cfg.MAX_ASTEROIDS * 2):
            self.game.spawn_asteroid()
        self.assertEqual(len(self.game.asteroids), cfg.MAX_ASTEROIDS)

    def test_spawn_parameters_and_safe_torus_distance(self) -> None:
        """Астероиды различаются и не появляются вплотную к кораблю у края."""
        self.game.start()
        self.game.ship.position.update(2, 2)
        for _ in range(cfg.MAX_ASTEROIDS):
            self.game.spawn_asteroid()
        for rock in self.game.asteroids:
            self.assertGreater(
                torus_distance(rock.position, self.game.ship.position),
                rock.radius + cfg.SHIP_RADIUS + cfg.SPAWN_SAFE_DISTANCE,
            )
            self.assertGreaterEqual(
                rock.velocity.length(), cfg.ASTEROID_SPEED_MIN
            )
            self.assertLessEqual(
                rock.velocity.length(), cfg.ASTEROID_SPEED_MAX
            )
            self.assertLessEqual(abs(rock.spin), cfg.ASTEROID_SPIN_MAX)
        self.assertGreater(len({rock.spin for rock in self.game.asteroids}), 1)
        self.assertGreater(
            len({tuple(rock.position) for rock in self.game.asteroids}), 1
        )

    def test_missile_hit_removes_both_and_scores_one(self) -> None:
        """Одно попадание удаляет пару и создаёт взрыв в точке астероида."""
        self.game.start()
        self.game.asteroids = [rock_at(100, 100)]
        self.game.missiles = [
            Missile(pygame.Vector2(100, 100), pygame.Vector2(), 3)
        ]
        self.game.resolve_collisions()
        self.assertEqual(self.game.score, 1)
        self.assertFalse(self.game.asteroids)
        self.assertFalse(self.game.missiles)
        self.assertEqual(
            self.game.explosions[0].position, pygame.Vector2(100, 100)
        )

    def test_two_missiles_cannot_score_same_rock_twice(self) -> None:
        """При одновременных попаданиях очко начисляется только один раз."""
        self.game.start()
        self.game.asteroids = [rock_at(100, 100)]
        self.game.missiles = [
            Missile(pygame.Vector2(100, 100), pygame.Vector2(), 3)
            for _ in range(2)
        ]
        self.game.resolve_collisions()
        self.assertEqual(self.game.score, 1)
        self.assertEqual(len(self.game.missiles), 1)

    def test_one_missile_cannot_destroy_two_rocks(self) -> None:
        """Одна ракета поражает только один из перекрывающихся астероидов."""
        self.game.start()
        self.game.asteroids = [rock_at(100, 100), rock_at(100, 100)]
        self.game.missiles = [
            Missile(pygame.Vector2(100, 100), pygame.Vector2(), 3)
        ]
        self.game.resolve_collisions()
        self.assertEqual(len(self.game.asteroids), 1)
        self.assertEqual(self.game.score, 1)

    def test_ship_hit_respawns_motionless_and_does_not_score(self) -> None:
        """Смерть переносит неподвижный корабль в центр и уменьшает запас."""
        self.game.start()
        self.game.ship.position.update(180, 240)
        self.game.ship.velocity.update(70, 30)
        self.game.asteroids = [rock_at(180, 240)]
        self.game.resolve_collisions()
        self.assertEqual(self.game.lives, 2)
        self.assertEqual(self.game.score, 0)
        self.assertEqual(self.game.ship.velocity, pygame.Vector2())
        self.assertEqual(
            self.game.ship.position,
            pygame.Vector2(cfg.WIDTH / 2, cfg.HEIGHT / 2),
        )
        self.assertEqual(
            self.game.explosions[0].position, pygame.Vector2(180, 240)
        )
        self.assertFalse(self.game.asteroids)

    def test_literal_zero_lives_rule_and_restart(self) -> None:
        """Четвёртая смерть завершает партию; новая партия сбрасывает счёт."""
        self.game.start()
        self.game.score = 7
        for remaining in (2, 1, 0):
            self.game.ship.shield = 0
            self.game.asteroids = [rock_at(cfg.WIDTH / 2, cfg.HEIGHT / 2)]
            self.game.resolve_collisions()
            self.assertEqual(self.game.lives, remaining)
            self.assertEqual(self.game.state, State.PLAYING)
        self.game.ship.shield = 0
        self.game.asteroids = [rock_at(cfg.WIDTH / 2, cfg.HEIGHT / 2)]
        self.game.missiles = [
            Missile(pygame.Vector2(10, 10), pygame.Vector2(), 3)
        ]
        self.game.resolve_collisions()
        self.assertEqual(self.game.state, State.GAME_OVER)
        self.assertEqual((self.game.lives, self.game.score), (0, 7))
        self.assertIsNone(self.game.ship)
        self.assertFalse(
            self.game.asteroids or self.game.missiles or self.game.explosions
        )
        self.game.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN,
                button=1,
                pos=pygame.Rect(cfg.MENU_RECT).center,
            )
        )
        self.assertEqual((self.game.lives, self.game.score), (3, 0))
        self.assertEqual(self.game.state, State.PLAYING)

    def test_respawn_shield_prevents_chain_death(self) -> None:
        """Защита не позволяет астероиду сразу повторно убить корабль."""
        self.game.start()
        self.game.ship.shield = cfg.RESPAWN_SHIELD_TIME
        self.game.asteroids = [rock_at(cfg.WIDTH / 2, cfg.HEIGHT / 2)]
        self.game.resolve_collisions()
        self.assertEqual(self.game.lives, 3)
        self.game.ship.update(cfg.RESPAWN_SHIELD_TIME)
        self.game.resolve_collisions()
        self.assertEqual(self.game.lives, 2)

    def test_asteroids_do_not_collide_with_each_other(self) -> None:
        """Перекрывающиеся астероиды не исчезают и не отталкиваются."""
        self.game.start()
        self.game.asteroids = [rock_at(100, 100), rock_at(100, 100)]
        self.game.update(cfg.FIXED_DT)
        self.assertEqual(len(self.game.asteroids), 2)
        self.assertEqual(
            self.game.asteroids[0].position, pygame.Vector2(100, 100)
        )

    def test_expired_objects_removed(self) -> None:
        """Главная модель удаляет отработавшие ракеты и взрывы."""
        self.game.start()
        missile = self.game.ship.fire()
        missile.age = cfg.MISSILE_LIFETIME
        self.game.missiles = [missile]
        self.game.explosions = [
            Explosion(pygame.Vector2(), cfg.EXPLOSION_DURATION)
        ]
        self.game.update(cfg.FIXED_DT)
        self.assertFalse(self.game.missiles or self.game.explosions)

    def test_focus_loss_and_pause_freeze_model(self) -> None:
        """Потеря фокуса ставит физику на паузу, P возобновляет её."""
        self.game.start()
        self.game.handle_event(pygame.event.Event(pygame.WINDOWFOCUSLOST))
        self.game.update(0.1, thrust=True, fire=True)
        self.assertTrue(self.game.paused)
        self.assertEqual(self.game.ship.velocity, pygame.Vector2())
        self.assertFalse(self.game.missiles)
        self.game.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p)
        )
        self.game.update(0.1, thrust=True, fire=True)
        self.assertFalse(self.game.paused)
        self.assertGreater(self.game.ship.velocity.length(), 0)
        self.assertEqual(len(self.game.missiles), 1)

    def test_exit_event(self) -> None:
        """Escape корректно завершает цикл приложения."""
        self.game.handle_event(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
        )
        self.assertFalse(self.game.running)


class GraphicsTests(unittest.TestCase):
    """Интеграционные проверки графики через настоящий pygame без окна."""

    @classmethod
    def setUpClass(cls) -> None:
        """Создать виртуальный дисплей и один набор процедурных ресурсов."""
        pygame.display.init()
        pygame.font.init()
        cls.screen = pygame.display.set_mode((cfg.WIDTH, cfg.HEIGHT))
        cls.renderer = Renderer(cls.screen)

    @classmethod
    def tearDownClass(cls) -> None:
        """Освободить ресурсы SDL после графических проверок."""
        pygame.quit()

    def test_real_tile_atlas_and_distinct_engine_images(self) -> None:
        """Кадры — части общего атласа, а изображения двигателя различаются."""
        art = self.renderer.art
        self.assertEqual(len(art.explosion_frames), cfg.EXPLOSION_FRAMES)
        for frame in art.explosion_frames:
            self.assertIs(frame.get_parent(), art.explosion_sheet)
        self.assertNotEqual(
            pygame.image.tobytes(art.ship_idle, "RGBA"),
            pygame.image.tobytes(art.ship_thrust, "RGBA"),
        )
        self.assertGreater(art.foreground.get_alpha(), 0)
        self.assertLess(art.foreground.get_alpha(), 255)

    def test_wrapped_drawing_reaches_opposite_corner(self) -> None:
        """Копия изображения у угла видна на противоположном краю."""
        target = pygame.Surface((cfg.WIDTH, cfg.HEIGHT))
        target.fill((0, 0, 0))
        sprite = pygame.Surface((10, 10))
        sprite.fill((255, 0, 0))
        wrapped_blit(target, sprite, pygame.Vector2(1, 1))
        self.assertEqual(
            target.get_at((cfg.WIDTH - 1, cfg.HEIGHT - 1))[:3], (255, 0, 0)
        )

    def test_render_all_states(self) -> None:
        """Начало, полёт со взрывом, пауза и финал рисуются без ошибок."""
        game = Game(random.Random(42))
        self.renderer.draw(game)
        title_pixels = pygame.image.tobytes(self.screen, "RGB")
        game.start()
        game.spawn_asteroid()
        game.ship.thrusting = True
        game.missiles.append(game.ship.fire())
        game.explosions.append(Explosion(pygame.Vector2(200, 400), 0.2))
        self.renderer.draw(game)
        self.assertNotEqual(
            title_pixels, pygame.image.tobytes(self.screen, "RGB")
        )
        game.paused = True
        self.renderer.draw(game)
        game.finish()
        game.score = 8
        self.renderer.draw(game)
        self.assertNotEqual(
            title_pixels, pygame.image.tobytes(self.screen, "RGB")
        )


if __name__ == "__main__":
    unittest.main()
