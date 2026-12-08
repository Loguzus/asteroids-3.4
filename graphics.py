"""Простая отрисовка игровых объектов и интерфейса."""

from functools import lru_cache

import pygame

import settings as cfg


def wrapped_blit(
    target: pygame.Surface,
    sprite: pygame.Surface,
    position: pygame.Vector2,
) -> None:
    """Нарисовать изображение и необходимые копии за границами тора."""
    rect = sprite.get_rect(center=(round(position.x), round(position.y)))
    offsets_x, offsets_y = [0], [0]
    if rect.left < 0:
        offsets_x.append(cfg.WIDTH)
    if rect.right > cfg.WIDTH:
        offsets_x.append(-cfg.WIDTH)
    if rect.top < 0:
        offsets_y.append(cfg.HEIGHT)
    if rect.bottom > cfg.HEIGHT:
        offsets_y.append(-cfg.HEIGHT)
    for dx in offsets_x:
        for dy in offsets_y:
            target.blit(sprite, rect.move(dx, dy))


class Art:
    """Небольшие изображения, используемые повторно в каждом кадре."""

    def __init__(self) -> None:
        """Подготовить корабль, фоновые камни и кадры взрыва."""
        self.ship_idle = pygame.Surface((64, 64), pygame.SRCALPHA)
        pygame.draw.polygon(
            self.ship_idle, "white", [(62, 32), (15, 47), (21, 32), (15, 17)]
        )
        self.ship_thrust = self.ship_idle.copy()
        pygame.draw.polygon(
            self.ship_thrust, "orange", [(20, 27), (3, 32), (20, 37)]
        )

        self.foreground = pygame.Surface((cfg.WIDTH, cfg.HEIGHT))
        self.foreground.set_colorkey("black")
        self.foreground.set_alpha(50)
        for x, y, radius in [(120, 170, 18), (530, 560, 24), (910, 280, 15)]:
            pygame.draw.circle(self.foreground, "gray", (x, y), radius)

        tile = cfg.EXPLOSION_TILE_SIZE
        columns = cfg.EXPLOSION_COLUMNS
        rows = (cfg.EXPLOSION_FRAMES + columns - 1) // columns
        self.explosion_sheet = pygame.Surface(
            (columns * tile, rows * tile), pygame.SRCALPHA
        )
        self.explosion_frames = []
        for i in range(cfg.EXPLOSION_FRAMES):
            rect = (i % columns * tile, i // columns * tile, tile, tile)
            frame = self.explosion_sheet.subsurface(rect)
            pygame.draw.circle(
                frame, "orange", (tile // 2, tile // 2), 4 + 2 * i, 2
            )
            self.explosion_frames.append(frame)


@lru_cache(maxsize=64)
def rock_image(radius: int) -> pygame.Surface:
    """Сохранить основу камня каждого размера для повторной отрисовки."""
    image = pygame.Surface((2 * radius + 1, 2 * radius + 1), pygame.SRCALPHA)
    pygame.draw.circle(image, "gray", (radius, radius), radius)
    pygame.draw.circle(image, "dimgray", (radius, radius // 2), radius // 4)
    return image


class Renderer:
    """Рисует игровое поле, счёт и текущее меню."""

    def __init__(self, screen: pygame.Surface) -> None:
        """Подготовить экран и один шрифт для интерфейса."""
        self.screen = screen
        self.art = Art()
        self.font = pygame.font.SysFont("arial", 25)

    def label(self, text: str, center: tuple[int, int]) -> None:
        """Вывести строку с центром в указанной точке."""
        image = self.font.render(text, True, "white")
        self.screen.blit(image, image.get_rect(center=center))

    def draw_world(self, game) -> None:
        """Нарисовать объекты с учётом их положения и ориентации."""
        for rock in game.asteroids:
            image = pygame.transform.rotate(
                rock_image(round(rock.radius)), -rock.angle
            )
            wrapped_blit(self.screen, image, rock.position)
        for missile in game.missiles:
            pygame.draw.circle(
                self.screen, "orange", missile.position, round(missile.radius)
            )
        ship = game.ship
        if ship:
            image = (
                self.art.ship_thrust if ship.thrusting else self.art.ship_idle
            )
            image = pygame.transform.rotate(image, -ship.angle)
            if ship.shield > 0:
                ring = pygame.Surface((75, 75), pygame.SRCALPHA)
                pygame.draw.circle(ring, "cyan", (37, 37), 35, 1)
                wrapped_blit(self.screen, ring, ship.position)
            wrapped_blit(self.screen, image, ship.position)
        for effect in game.explosions:
            wrapped_blit(
                self.screen,
                self.art.explosion_frames[effect.frame],
                effect.position,
            )

    def draw(self, game) -> None:
        """Показать партию, паузу или кликабельную заставку."""
        self.screen.fill((12, 18, 28))
        offset = round(game.background_offset)
        for x in (-offset, cfg.WIDTH - offset):
            self.screen.blit(self.art.foreground, (x, 0))
        center = cfg.WIDTH // 2
        if game.state.value == "playing":
            self.draw_world(game)
            if game.paused:
                self.label("Пауза — нажмите P", (center, cfg.HEIGHT // 2))
        else:
            panel = pygame.Rect(cfg.MENU_RECT)
            pygame.draw.rect(self.screen, (42, 53, 70), panel)
            title = (
                "Астероиды"
                if game.state.value == "title"
                else "Полёт завершён"
            )
            self.label(title, (center, panel.centery - 25))
            self.label(
                "Нажмите здесь, чтобы начать", (center, panel.centery + 25)
            )
        self.label(
            f"Жизни: {game.lives}     Счёт: {game.score:04d}", (center, 25)
        )
        self.label(
            "← → поворот     ↑ тяга     Пробел — огонь     P — пауза",
            (center, cfg.HEIGHT - 24),
        )
