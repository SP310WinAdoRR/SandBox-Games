"""Library window for selecting a game installed with the application."""
from __future__ import annotations

import time
from collections.abc import Sequence

import pygame

from core.runtime.pygame_runner import init_pygame_multi_monitor_safe, windowpos_centered_display
from games import GameEntry


BACKGROUND = (15, 22, 25)
PANEL = (25, 36, 39)
BORDER = (65, 87, 86)
TEXT = (236, 242, 238)
SECONDARY = (170, 190, 183)
ACCENT = (143, 229, 190)


def _render(surface, fonts, entries, selection):
    heading, title, body, small = fonts
    w, h = surface.get_size()
    surface.fill(BACKGROUND)
    surface.blit(small.render("SANDBOX GAMES", True, ACCENT), (36, 29))
    surface.blit(heading.render("Biblioteca", True, TEXT), (34, 52))
    pygame.draw.line(surface, BORDER, (36, 119), (w - 36, 119))

    button = pygame.Rect(w - 200, h - 67, 164, 40)
    rows = []
    row_height = 78
    capacity = max(1, (button.y - 156) // row_height)
    first = max(0, min(selection - capacity + 1, len(entries) - capacity))
    for index in range(first, min(len(entries), first + capacity)):
        entry = entries[index]
        rect = pygame.Rect(36, 140 + len(rows) * row_height, w - 72, 66)
        is_selected = index == selection
        pygame.draw.rect(surface, PANEL, rect, border_radius=10)
        pygame.draw.rect(surface, ACCENT if is_selected else BORDER, rect, 1, border_radius=10)
        if is_selected:
            pygame.draw.circle(surface, ACCENT, (rect.x + 20, rect.y + 23), 4)
        surface.blit(title.render(entry.title, True, TEXT), (rect.x + 35, rect.y + 10))
        surface.blit(body.render(entry.description, True, SECONDARY), (rect.x + 35, rect.y + 37))
        rows.append((rect, index))

    if entries:
        pygame.draw.rect(surface, ACCENT, button, border_radius=8)
        label = title.render("Abrir juego", True, BACKGROUND)
        surface.blit(label, label.get_rect(center=button.center))
        if len(entries) > len(rows):
            surface.blit(small.render("↑ ↓  Seleccionar   ·   Intro  Abrir", True, SECONDARY), (36, button.y + 12))
    else:
        surface.blit(body.render("No hay juegos instalados.", True, SECONDARY), (36, 155))
    return rows, button


def choose_game(entries: Sequence[GameEntry], max_seconds: float | None = None) -> str | None:
    """Open the library and return the selected plugin identifier."""
    init_pygame_multi_monitor_safe()
    height = min(620, 236 + max(1, len(entries)) * 78)
    window = pygame.Window("SandBox Games · Biblioteca", size=(780, height), position=windowpos_centered_display(0))
    try:
        fonts = tuple(
            pygame.font.SysFont("DejaVu Sans", size, bold=bold)
            for size, bold in ((42, True), (18, True), (14, False), (13, False))
        )
        surface = window.get_surface()
        clock = pygame.time.Clock()
        started = time.monotonic()
        selection = 0
        while max_seconds is None or time.monotonic() - started < max_seconds:
            rows, button = _render(surface, fonts, entries, selection)
            window.flip()
            for event in pygame.event.get():
                if event.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                    return None
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return None
                    if entries and event.key in (pygame.K_UP, pygame.K_DOWN):
                        step = 1 if event.key == pygame.K_DOWN else -1
                        selection = (selection + step) % len(entries)
                    if entries and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        return entries[selection].key
                if entries and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if button.collidepoint(event.pos):
                        return entries[selection].key
                    for rect, index in rows:
                        if rect.collidepoint(event.pos):
                            selection = index
                            break
            clock.tick(30)
        return None
    finally:
        window.destroy()
        pygame.quit()
