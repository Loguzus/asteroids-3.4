"""Физические объекты и геометрия тороидального игрового поля."""

from __future__ import annotations

import math
from dataclasses import dataclass

from pygame.math import Vector2

import settings as cfg


def direction(angle: float) -> Vector2:
    """Вернуть единичный вектор: 0° вправо, 90° вниз на экране."""
    return Vector2(1, 0).rotate(angle)


def wrap_position(position: Vector2) -> None:
    """Перенести позицию на тор, не меняя скорость и ориентацию объекта."""
    # Остаток от деления работает и для отрицательных координат: -1 → W-1.
    position.x %= cfg.WIDTH
    position.y %= cfg.HEIGHT


def torus_distance(first: Vector2, second: Vector2) -> float:
    """Вычислить кратчайшее расстояние с учётом обеих склеенных границ."""
    dx = abs(first.x - second.x) % cfg.WIDTH
    dy = abs(first.y - second.y) % cfg.HEIGHT
    # По каждой оси сравниваем прямой путь и путь через склеенный край.
    # Теорема Пифагора даёт длину кратчайшего из девяти образов смещения.
    return math.hypot(min(dx, cfg.WIDTH - dx), min(dy, cfg.HEIGHT - dy))


def collides(first: Body, second: Body) -> bool:
    """Проверить пересечение круговых оболочек на торе."""
    return torus_distance(first.position, second.position) <= (
        first.radius + second.radius
    )


@dataclass
class Body:
    """Движущееся тело с линейной и угловой скоростью."""

    position: Vector2
    velocity: Vector2
    radius: float
    angle: float = 0.0
    spin: float = 0.0

    def update(self, dt: float) -> None:
        """Интегрировать движение за dt секунд и замкнуть координаты."""
        self.position += self.velocity * dt
        self.angle = (self.angle + self.spin * dt) % 360
        wrap_position(self.position)


@dataclass
class Ship(Body):
    """Корабль с двигателем, перезарядкой и защитой при возрождении."""

    thrusting: bool = False
    cooldown: float = 0.0
    shield: float = 0.0

    @classmethod
    def centered(cls, shield: float = 0.0) -> Ship:
        """Создать неподвижный корабль в центре, носом вверх."""
        return cls(
            Vector2(cfg.WIDTH / 2, cfg.HEIGHT / 2),
            Vector2(),
            cfg.SHIP_RADIUS,
            angle=-90,
            shield=shield,
        )

    def control(self, left: bool, right: bool, thrust: bool) -> None:
        """Установить поворот и двигатель по состоянию клавиш."""
        self.spin = (int(right) - int(left)) * cfg.SHIP_TURN_SPEED
        self.thrusting = thrust

    def update(self, dt: float) -> None:
        """Применить ускорение либо сопротивление и обновить таймеры."""
        if self.thrusting:
            self.velocity += direction(self.angle) * cfg.SHIP_ACCELERATION * dt
            if self.velocity.length() > cfg.SHIP_MAX_SPEED:
                self.velocity.scale_to_length(cfg.SHIP_MAX_SPEED)
        else:
            # Решение dv/dt = -k*v: v(t+dt) = v(t)*exp(-k*dt).
            # Порог ниже нужен, поскольку экспонента не достигает нуля сама.
            self.velocity *= math.exp(-cfg.SHIP_DRAG * dt)
            if self.velocity.length() < cfg.SHIP_STOP_SPEED:
                self.velocity.update(0, 0)
        self.cooldown = max(0.0, self.cooldown - dt)
        self.shield = max(0.0, self.shield - dt)
        super().update(dt)

    def fire(self) -> Missile | None:
        """Выпустить ракету из носа, если закончилась перезарядка."""
        if self.cooldown > 0:
            return None
        heading = direction(self.angle)
        nose = self.position + heading * cfg.SHIP_NOSE
        self.cooldown = cfg.FIRE_INTERVAL
        return Missile(
            nose, heading * cfg.MISSILE_SPEED, cfg.MISSILE_RADIUS, self.angle
        )


@dataclass
class Asteroid(Body):
    """Астероид, свободно пролетающий сквозь другие астероиды."""



@dataclass
class Missile(Body):
    """Ракета с постоянной скоростью и ограниченным временем жизни."""

    age: float = 0.0

    @property
    def alive(self) -> bool:
        """Сообщить, не истёк ли допустимый срок полёта."""
        return (
            self.age < cfg.MISSILE_LIFETIME
            and 0 <= self.position.x < cfg.WIDTH
            and 0 <= self.position.y < cfg.HEIGHT
        )

    def update(self, dt: float) -> None:
        """Продвинуть ракету и увеличить её возраст."""
        self.position += self.velocity * dt
        self.age += dt


@dataclass
class Explosion:
    """Неподвижный эффект, выбирающий кадр общего атласа взрывов."""

    position: Vector2
    age: float = 0.0

    @property
    def frame(self) -> int:
        """Вернуть индекс текущего кадра, ограниченный размерами атласа."""
        # Возраст в секундах умножается на кадров/с; целая часть — индекс.
        return min(int(self.age * cfg.EXPLOSION_FPS), cfg.EXPLOSION_FRAMES - 1)

    @property
    def alive(self) -> bool:
        """Сообщить, остались ли ещё кадры анимации."""
        return self.age < cfg.EXPLOSION_DURATION

    def update(self, dt: float) -> None:
        """Увеличить возраст эффекта на dt секунд."""
        self.age += dt
