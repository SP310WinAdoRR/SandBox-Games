"""
Contratos e Interfaces (Puertos) para Inversión de Dependencias.

Define el desacoplamiento arquitectónico para los módulos dentro de 'games/<nombre_juego>/':
  1. Lectura de datos de elevación topográfica a través de 'ISandInputPort'.
  2. Emisión de instrucciones gráficas hacia el proyector mediante 'IProjectionOutputPort'.
  3. Ejecución de ciclo de vida, eventos y renderizado sobre superficies 'pygame.Surface'
     mediante 'ISandboxGame'.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
import pygame


class ISandInputPort(ABC):
    """
    Puerto de Entrada Topográfica (Input Port):
    Abstrae el origen de los datos de elevación de la arena física (en milímetros),
    independizando la lógica del juego respecto a si la captura proviene de un sensor
    de profundidad real (Kinect vía protocolo OSC/UDP) o de adaptadores de emulación
    interactiva por ratón.
    """

    @abstractmethod
    def get_heights(self) -> list[float]:
        """
        Retorna la lista ordenada con la elevación media (en milímetros) de cada celda de la cuadrícula.
        
        Returns:
            list[float]: Lista de longitud (cols * rows) con valores de elevación en mm.
                         Valores positivos indican acumulación/elevación de arena;
                         valores negativos indican excavación/depresión del terreno.
        """
        pass

    @abstractmethod
    def set_grid_size(self, cols: int, rows: int) -> None:
        """
        Notifica al proveedor de entrada un cambio dimensional en la cuadrícula de análisis.

        Args:
            cols (int): Número de columnas horizontales de la cuadrícula (>= 1).
            rows (int): Número de filas verticales de la cuadrícula (>= 1).
        """
        pass

    @abstractmethod
    def reset(self) -> None:
        """
        Reinicia o restablece el estado de referencia del terreno a elevación neutra (0.0 mm).
        """
        pass

    def close(self) -> None:
        """
        Libera recursos de red o hardware asociados al puerto de entrada al finalizar la sesión.
        """
        pass


class IProjectionOutputPort(ABC):
    """
    Puerto de Salida de Proyección (Output Port):
    Permite al juego emitir estados gráficos y elementos de interfaz de usuario hacia
    el proyector colocalizado en la caja de arena o hacia el renderizador del motor en C++,
    completamente desacoplado del medio de transporte físico (red OSC/UDP, memoria compartida, etc.).
    """

    @abstractmethod
    def reconfigure_endpoint(self, host: str, port: int) -> None:
        """
        Actualiza el destino de red de emisión si la configuración del juego o perfil .env varía.

        Args:
            host (str): Dirección IP o nombre de host destino (ej. '127.0.0.1').
            port (int): Puerto UDP destino (ej. 7001).
        """
        pass

    @abstractmethod
    def send_grid_setup(self, cols: int, rows: int) -> None:
        """
        Transmite la configuración geométrica de la cuadrícula hacia el motor de proyección.
        Dirección OSC correspondiente: '/render/grid/setup [cols, rows]'.

        Args:
            cols (int): Cantidad de divisiones horizontales (columnas).
            rows (int): Cantidad de divisiones verticales (filas).
        """
        pass

    @abstractmethod
    def send_cell_state(
        self,
        index: int,
        r: int,
        g: int,
        b: int,
        alpha: float = 1.0,
        text: str = "",
    ) -> None:
        """
        Transmite el estado cromático y textual de una celda específica de la cuadrícula.
        Dirección OSC correspondiente: '/render/grid/cell [index, r, g, b, alpha, text]'.

        Args:
            index (int): Índice plano lineal de la celda en la matriz (0 <= index < cols * rows).
            r (int): Componente de color rojo (0 a 255).
            g (int): Componente de color verde (0 a 255).
            b (int): Componente de color azul (0 a 255).
            alpha (float): Opacidad normalizada de la celda (0.0 a 1.0).
            text (str): Cadena de texto superpuesta dentro de la celda proyectada.
        """
        pass

    @abstractmethod
    def send_cell_progress(
        self,
        index: int,
        base_col: tuple[int, int, int],
        inner_col: tuple[int, int, int],
        inner_scale: float,
    ) -> None:
        """
        Transmite el progreso de llenado/excavación visual de una celda activa.
        Dibuja un marco base exterior con un cuadro concéntrico que escala según el progreso.
        Dirección OSC correspondiente: '/render/grid/cell_progress [index, br, bg, bb, ir, ig, ib, scale]'.

        Args:
            index (int): Índice lineal de la celda objetivo.
            base_col (tuple[int, int, int]): Color RGB del fondo exterior de la celda.
            inner_col (tuple[int, int, int]): Color RGB del indicador interior concéntrico.
            inner_scale (float): Factor de escala radial del cuadro concéntrico (0.0 a 1.0).
        """
        pass

    @abstractmethod
    def send_hud_timer(
        self,
        progress: float,
        r: int = 255,
        g: int = 255,
        b: int = 255,
        alpha: int = 75,
    ) -> None:
        """
        Transmite el progreso del temporizador circular (*pie timer*) proyectado en el HUD central.
        Dirección OSC correspondiente: '/render/hud/timer [progress, r, g, b, alpha]'.

        Args:
            progress (float): Proporción de tiempo restante normalizada (1.0 = inicio, 0.0 = expirado).
            r (int): Componente rojo del temporizador (0 a 255).
            g (int): Componente verde del temporizador (0 a 255).
            b (int): Componente azul del temporizador (0 a 255).
            alpha (int): Nivel de opacidad alfa (0 a 255).
        """
        pass

    @abstractmethod
    def send_hud_stats(self, round_num: int, score: int) -> None:
        """
        Transmite las estadísticas de juego proyectadas en los extremos superiores del HUD.
        Dirección OSC correspondiente: '/render/hud/stats [round_num, score]'.

        Args:
            round_num (int): Número de ronda o nivel actual en progreso.
            score (int): Puntaje acumulado de la sesión terapéutica.
        """
        pass

    @abstractmethod
    def send_hud_title(self, text: str) -> None:
        """
        Transmite un mensaje de aviso o instrucción prominente en el centro de la proyección.
        Dirección OSC correspondiente: '/render/hud/title [text]'.

        Args:
            text (str): Texto explicativo proyectado (ej. 'NIVELA LA ARENA', 'FIN DEL JUEGO').
        """
        pass

    @abstractmethod
    def send_round_clear(self) -> None:
        """
        Limpia las indicaciones dinámicas proyectadas en el terreno y reinicia los buffers visuales.
        Dirección OSC correspondiente: '/render/clear []'.
        """
        pass

    def send_projection_frame(self, surface: pygame.Surface) -> None:
        """
        Transmite un fotograma rasterizado completo (caja negra RGBA/RGB) hacia el motor externo.
        Por defecto es no-op en adaptadores discretos (OSC); implementado en 'SandboxTCPBridge'.
        """
        return None


class ISandboxGame(ABC):
    """
    Contrato Base para Videojuegos Terapéuticos ('games/<nombre_juego>'):
    Define el ciclo de vida, actualización de reglas lógicas, gestión de entradas
    y desacoplamiento del renderizado sobre superficies gráficas Pygame.
    """

    @property
    @abstractmethod
    def title(self) -> str:
        """
        Título descriptivo del juego presentado en la barra de título de la ventana de supervisión.
        """
        pass

    @property
    @abstractmethod
    def grid_shape(self) -> tuple[int, int]:
        """
        Dimensiones lógicas activas de la cuadrícula de trabajo en formato (columnas, filas).
        """
        pass

    @abstractmethod
    def get_network_config(self) -> tuple[str, int, int]:
        """
        Retorna la tupla con los parámetros de red activos: (dirección_host, puerto_rx, puerto_tx).
        """
        pass

    @abstractmethod
    def can_exit_on_escape(self) -> bool:
        """
        Determina si pulsar la tecla ESC debe provocar la salida de la aplicación,
        o si debe ignorarse temporalmente por encontrarse editando un campo de texto en la interfaz.
        """
        pass

    @abstractmethod
    def handle_key_event(self, event: pygame.event.Event) -> None:
        """
        Procesa eventos de entrada por teclado inyectados desde el bucle principal de Pygame.

        Args:
            event (pygame.event.Event): Evento de teclado de SDL/Pygame a evaluar.
        """
        pass

    @abstractmethod
    def handle_inspector_click(self, mx: int, my: int) -> bool:
        """
        Procesa un clic del ratón dentro de la ventana de telemetría y consola clínica.

        Args:
            mx (int): Coordenada horizontal en píxeles dentro de la ventana del inspector.
            my (int): Coordenada vertical en píxeles dentro de la ventana del inspector.

        Returns:
            bool: True si el clic interactuó con un control o botón de la interfaz; False en caso contrario.
        """
        pass

    @abstractmethod
    def update(self, dt: float) -> None:
        """
        Avanza la simulación lógica del juego durante un intervalo temporal 'dt',
        leyendo alturas desde 'ISandInputPort' y emitiendo comandos hacia 'IProjectionOutputPort'.

        Args:
            dt (float): Tiempo delta transcurrido desde el frame anterior, en segundos.
        """
        pass

    @abstractmethod
    def render_inspector(self, surface: pygame.Surface, is_emulator: bool = False) -> None:
        """
        Renderiza la interfaz de supervisión clínica, telemetría y configuración sobre la superficie indicada.

        Args:
            surface (pygame.Surface): Superficie destino de Pygame sobre la cual dibujar el inspector.
            is_emulator (bool): Indica si se opera bajo emulación interactiva local sin sensores físicos.
        """
        pass

    @abstractmethod
    def render_projection(self, surface: pygame.Surface) -> None:
        """
        Renderiza la imagen de proyección proyectada sobre la arena física o simulada en segunda pantalla.

        Args:
            surface (pygame.Surface): Superficie destino sobre la cual proyectar la vista interactiva.
        """
        pass

    @abstractmethod
    def shutdown(self) -> None:
        """
        Rutina de finalización invocada al cerrar la aplicación para consolidar métricas y exportar reportes.
        """
        pass
