"""Pygame viewer for a Microcountry world.

Controls:
  Mouse wheel      zoom (centred on cursor)
  Left/Middle drag pan
  R                new preview (standalone mode only; not saved)
  ESC              quit
"""

import numpy as np
import pygame

from world import TILE_COLORS, TILE_NAMES, WATER_TILES

MAP_W, MAP_H = 512, 512
SCREEN_W, SCREEN_H = 1024, 768


def build_surface(tiles, info):
    """Turn the tile grid into one pygame Surface (1 pixel per tile)."""
    rgb = TILE_COLORS[tiles].astype(np.float32)
    # subtle height shading on land so terrain doesn't look flat
    land = ~np.isin(tiles, WATER_TILES)
    shade = 0.88 + 0.24 * info["elevation"]
    rgb[land] *= shade[land][:, None]
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    # pygame wants [x, y, channel]
    return pygame.surfarray.make_surface(rgb.swapaxes(0, 1))


def show_world(tiles, info, on_regenerate=None):
    """Display a world until the window is closed.

    on_regenerate is an optional callable returning (tiles, info) for the R
    key. The menu passes None so the saved world is never replaced by a
    preview.
    """
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas", 16)

    def set_caption(current_info):
        pygame.display.set_caption(
            f"Microcountry World (seed {current_info['seed']})"
        )

    set_caption(info)
    map_surf = build_surface(tiles, info)
    height, width = tiles.shape

    zoom = min(SCREEN_W / width, SCREEN_H / height)    # px per tile
    cam_x = cam_y = 0.0                                # top-left, in tiles
    dragging = False

    running = True
    while running:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif ev.key == pygame.K_r and on_regenerate is not None:
                    tiles, info = on_regenerate()
                    height, width = tiles.shape
                    set_caption(info)
                    map_surf = build_surface(tiles, info)
                    zoom = min(SCREEN_W / width, SCREEN_H / height)
                    cam_x = cam_y = 0.0
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (1, 2):
                dragging = True
            elif ev.type == pygame.MOUSEBUTTONUP and ev.button in (1, 2):
                dragging = False
            elif ev.type == pygame.MOUSEMOTION and dragging:
                cam_x -= ev.rel[0] / zoom
                cam_y -= ev.rel[1] / zoom
            elif ev.type == pygame.MOUSEWHEEL:
                mx, my = pygame.mouse.get_pos()
                wx, wy = cam_x + mx / zoom, cam_y + my / zoom
                zoom = max(1.0, min(32.0, zoom * (1.15 ** ev.y)))
                cam_x, cam_y = wx - mx / zoom, wy - my / zoom

        # keep the camera sensible
        cam_x = max(-50, min(width - SCREEN_W / zoom + 50, cam_x))
        cam_y = max(-50, min(height - SCREEN_H / zoom + 50, cam_y))

        # draw only the visible slice of the map
        screen.fill((10, 10, 14))
        x0, y0 = max(0, int(cam_x)), max(0, int(cam_y))
        x1 = min(width, int(cam_x + SCREEN_W / zoom) + 2)
        y1 = min(height, int(cam_y + SCREEN_H / zoom) + 2)
        if x1 > x0 and y1 > y0:
            sub = map_surf.subsurface((x0, y0, x1 - x0, y1 - y0))
            size = (
                max(1, round((x1 - x0) * zoom)),
                max(1, round((y1 - y0) * zoom)),
            )
            screen.blit(
                pygame.transform.scale(sub, size),
                ((x0 - cam_x) * zoom, (y0 - cam_y) * zoom),
            )

        # tile under the mouse
        mx, my = pygame.mouse.get_pos()
        tx, ty = int(cam_x + mx / zoom), int(cam_y + my / zoom)
        if 0 <= tx < width and 0 <= ty < height:
            label = f"({tx}, {ty})  {TILE_NAMES[tiles[ty, tx]]}"
            screen.blit(
                font.render(label, True, (255, 255, 255), (0, 0, 0)),
                (8, 8),
            )

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


def main():
    from world import generate_world

    tiles, info = generate_world(MAP_W, MAP_H)
    show_world(
        tiles,
        info,
        on_regenerate=lambda: generate_world(MAP_W, MAP_H),
    )


if __name__ == "__main__":
    main()
