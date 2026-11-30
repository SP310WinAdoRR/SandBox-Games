# SandBox Games

Aplicación de escritorio para ejercicios interactivos en una caja de arena de realidad aumentada. Incluye un juego de rehabilitación motriz con cuadrículas, figuras concéntricas y caminos. El operador configura la sesión, observa el relieve y exporta los resultados en CSV y JSON.

[Magic-Sand-Unlimited](https://github.com/SP310WinAdoRR/Magic-Sand-Unlimited) captura la profundidad del Kinect, calcula el relieve y controla el proyector. SandBox Games evalúa las metas y devuelve al motor la imagen del juego. Ambos se comunican por TCP mediante `MSND` v1.

## Instalación

Desde el repositorio, con Python 3.10 o posterior y `venv` disponibles:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

El último comando abre la biblioteca. Selecciona **Rehabilitación por cuadrantes** para abrir la sesión.

## Compilar el ejecutable para Linux

Desde el repositorio, con Docker Compose y BuildKit:

```bash
mkdir -p ../executables
BUILD_UID="$(id -u)" BUILD_GID="$(id -g)" docker compose run --build --rm build
../executables/SandBox-Games/SandBox-Games
```

El paquete requiere Linux x86-64 con glibc 2.31 o posterior. Conserva el directorio `_internal` junto al ejecutable al moverlo a otro equipo. Docker se usa solo para compilar. Para cambiar el destino, asigna a `SANDBOX_GAMES_BUILD_OUTPUT` un directorio que ya exista.

## Ejecución

| Modo | Comando | Uso |
| --- | --- | --- |
| TCP | `.venv/bin/python main.py --protocol tcp` | Sesión con Magic Sand. Abre antes el puente TCP del motor. El destino predeterminado es `127.0.0.1:7000`. |
| Emulador | `.venv/bin/python main.py --emulator` | Prueba con ratón y proyección local. El botón izquierdo eleva la arena y el derecho la excava. |
| OSC | `.venv/bin/python main.py --protocol osc` | Compatibilidad con un motor que implemente los mensajes OSC de cuadrículas. |

En modo TCP, Magic Sand abre la ventana del proyector. Puedes abrir una vista adicional en Python con `--local-proj-window` o con `P` durante la sesión. Usa `--seed` para reproducir una partida y `--env` para elegir un perfil. Ejecuta `.venv/bin/python main.py --help` para consultar las opciones.

## Sesión y telemetría

- **Cuadrículas.** Alcanza las alturas pedidas en las celdas activas y mantenlas durante el tiempo indicado. La dificultad aumenta con la progresión.
- **Figuras concéntricas.** Modela las regiones superpuestas según la acción de cada capa.
- **Caminos.** Mantén el relieve solicitado a lo largo de todo el trayecto.

La telemetría registra el resultado de cada meta, la altura medida, el tiempo, el puntaje y las semillas de sesión y ronda. Las comparaciones por lado se refieren a la posición en la arena. Al ejecutar desde el código fuente, los reportes se guardan en `dist/records/`. La variable `SANDBOX_GAMES_RECORDS_DIR` permite elegir otra carpeta.

## Desarrollo

- `src/core/` contiene los contratos, el protocolo, el renderizado compartido y el bucle de aplicación.
- `src/games/quadrant_game/` contiene las reglas, los perfiles y la interfaz del juego.
- `src/games/__init__.py` registra los juegos de la biblioteca. Cada paquete de juego proporciona una fábrica `create_game`.
- `tools/` contiene los simuladores TCP y OSC y el lanzador interactivo del emulador.

```bash
.venv/bin/python -m unittest discover -s tests
```

Las pruebas verifican el intercambio TCP y la reconexión, la generación reproducible, la continuidad de los caminos, el cambio de semilla durante una partida, el arranque en emulador y la exportación. Se ejecutan sin Kinect en un entorno con sockets de bucle local. La distribución USB omite las carpetas de pruebas y herramientas.

### Calibrar el cero de arena por TCP

Con el motor C++ conectado y la arena nivelada, abre **Ajustes → Calibración de arena → Nuevo cero**. El juego toma la mediana de la cuadrícula actual. Si la referencia de C++ es −200 mm, la arena a −200 mm pasa a valer 0 mm en la cuadrícula y en el mapa continuo. Los botones de 1 y 10 mm permiten afinar la referencia local. **Usar cero de C++** quita el ajuste del juego. Si recalibras el nivel del mar en C++, vuelve a usar su cero o captura otra referencia local.

**Invertir** se activa en C++. Las celdas TCP llegan ya orientadas al juego.
