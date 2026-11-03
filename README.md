# 🏖️ SandBox Games
### *Suite de Videojuegos de Realidad Aumentada para Rehabilitación Motriz*

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Pygame-CE](https://img.shields.io/badge/Render-Pygame--CE%202.5%2B-informational?logo=pygame&logoColor=white)](https://pyga.me/)
[![Protocol](https://img.shields.io/badge/Protocol-OpenSoundControl%20(OSC)-orange.svg)](http://opensoundcontrol.org/)
[![Tests](https://img.shields.io/badge/Tests-11%2F11%20Passing-brightgreen.svg)]()
[![License](https://img.shields.io/badge/License-Academic%20%2F%20Research-lightgrey.svg)]()

> **Grupo de Investigación Multimedia**  
> *Universidad Distrital Francisco José de Caldas (2026)*

---

## 📋 Tabla de Contenidos
- [Visión General](#-visión-general)
- [Arquitectura del Sistema](#-arquitectura-del-sistema)
- [Modos de Juego](#-modos-de-juego)
- [Fundamentación Biofísica](#-fundamentación-biofísica)
- [Instalación y Configuración](#-instalación-y-configuración)
- [Guía de Ejecución](#-guía-de-ejecución)
  - [1. Modo Emulador (Desarrollo Local)](#1-modo-emulador-desarrollo-local)
  - [2. Modo Producción con Hardware AR](#2-modo-producción-con-hardware-ar)
  - [3. Simulador de Motor C++](#3-simulador-de-motor-c)
- [Controles y Atajos de Teclado](#-controles-y-atajos-de-teclado)
- [Estructura del Repositorio](#-estructura-del-repositorio)
- [Validación y Pruebas](#-validación-y-pruebas)

---

## 🎯 Visión General

**SandBox Games** es una plataforma terapéutica interactiva diseñada para operar sobre una **Caja de Arena de Realidad Aumentada (AR Sandbox)**. Mediante la colocalización de un sensor de profundidad (Kinect) y un proyector cenital calibrado, transforma la interacción con arena física en un entorno de rehabilitación neuromotora cuantificable.

### Objetivos Clínicos y Terapéuticos:
* **Coordinación Visomotora:** Estimulación de seguimiento visual y sincronización óculo-manual en tiempo real.
* **Graduación y Regulación de Fuerza:** Modulación propioceptiva al esculpir montículos o excavar fosas según metas de profundidad en milímetros.
* **Praxis Bimanual y Rango Articular:** Dinámicas unimanuales y bimanuales cruzadas que ejercitan rangos de movimiento en muñeca, antebrazo, codo y cintura escapular.
* **Evaluación Cuantitativa Objetiva:** Exportación automática de métricas de precisión, tiempo de sostenimiento (*hold time*) y simetría bilateral para seguimiento clínico.

---

## 🏗️ Arquitectura del Sistema

El flujo de comunicación desacopla el procesamiento físico de la lógica del videojuego mediante datagramas **OSC (Open Sound Control)** sobre **UDP**:

```
 ┌─────────────────────────────────────────────────────────┐
 │               Caja de Arena AR (Hardware)               │
 │       [ Sensor Kinect ]          [ Proyector Cenital ]  │
 └──────────────┬───────────────────────────▲──────────────┘
                │ Profundidad               │ Proyección
                ▼                           │
 ┌─────────────────────────────┐ ┌──────────┴──────────────┐
 │     Motor C++ de Captura    │ │   Comandos de Proyección│
 │   (Magic-Sand-Unlimited)    │ │      (/render/...)      │
 └──────────────┬──────────────┘ └──────────▲──────────────┘
                │ UDP :7000                 │ UDP :7001
                ▼ (/sandbox/grid)           │
 ┌──────────────────────────────────────────┴──────────────┐
 │             SandBox Games (Python Core)                 │
 │  ┌───────────────────────┐   ┌───────────────────────┐  │
 │  │  OSCSandInputAdapter  │   │OSCProjectionOutputPort│  │
 │  └───────────┬───────────┘   └───────────▲───────────┘  │
 │              ▼                           │              │
 │  ┌───────────────────────────────────────┴───────────┐  │
 │  │        LayeredQuadrantTherapyGame (Black-box)     │  │
 │  │   • Modo 1: Cuadrículas   • Modo 2: Capas Raster  │  │
 │  └───────────────────────────────────────────────────┘  │
 └─────────────────────────────────────────────────────────┘
```

---

## 🎮 Modos de Juego

La suite cuenta con un motor unificado de doble evaluación:

| Característica | Modo 1: Cuadrículas Discretas | Modo 2: Capas Rasterizadas y Continuas |
| :--- | :--- | :--- |
| **Representación** | Matriz regular ($2\times 2$ hasta $8\times 8$) | Mapa continuo 2D (`ContinuousSandMap`, $160\times 120$) |
| **Mecánica** | Elevar o excavar celdas cuadrangulares específicas | Esculpir figuras concéntricas, polígonos ($n=3..8$) y caminos |
| **Evaluación** | Altura promedio por celda vs. umbral $\Delta h$ | Integración volumétrica por máscara de bits ($A \setminus B$) |
| **Interacción** | Enfoque analítico cuadrantal | Enfoque de motricidad fina y coordinación espacial |
| **Objetivo Terapéutico** | Aislamiento articular y control grueso de cuadrante | Destreza visomotora continua y moldeado topográfico |

---

## 📐 Fundamentación Biofísica

A diferencia de interfaces visuales convencionales, esculpir sobre arena real está gobernado por las propiedades de los materiales granulares cohesivos y no cohesivos.

### Ángulo de Reposo Natural ($\theta_{\text{talud}}$)
Para arena de sílice seca, el ángulo de talud natural es aproximadamente $\theta \approx 32^\circ$. Para evitar que el juego exija pendientes físicamente inestables que colapsen por gravedad, las alturas máximas se calculan en función del radio efectivo de la figura:

$$\Delta h_{\text{máx}} \le r_{\text{efectivo}} \cdot \tan(32^\circ) \approx 0.625 \cdot r_{\text{efectivo}}$$

### Tolerancia de Cobertura y Holgura
* **Márgenes Radiales Dinámicos:** Las figuras concéntricas garantizan una holgura mínima de $30\text{ px}$ entre el inradio exterior y el circunradio interior, permitiendo el apoyo de la mano sin invadir la zona adyacente.
* **Sustracción Booleana de Capas:** La capa exterior se cuantifica como $M_{\text{ext}} = M_{\text{figura}} \setminus M_{\text{interior}}$, evitando interferencias mutuas en las lecturas de telemetría.

---

## 💻 Instalación y Configuración

### Prerrequisitos
* **Python 3.10** o superior.
* Sistema Operativo: Linux (probado en Ubuntu / Debian), Windows o macOS.

### Clonar e Instalar Entorno
```bash
# 1. Clonar el repositorio
git clone https://github.com/usuario/SandBox-Games.git
cd SandBox-Games

# 2. Crear y activar el entorno virtual
python3 -m venv .venv
source .venv/bin/activate  # En Windows: .venv\Scripts\activate

# 3. Instalar dependencias
pip install -r requirements.txt
```

---

## 🚀 Guía de Ejecución

### 1. Modo Emulador (Desarrollo Local)
*Permite ejecutar, depurar y jugar la suite completa con dos ventanas (Inspector de Telemetría + Proyección Simulada) mediante el ratón y pincel radial, sin requerir hardware físico:*

```bash
./.venv/bin/python test_emulator.py --seed 777
```

**Opciones útiles:**
```bash
# Iniciar directamente en nivel especial de figura concéntrica:
./.venv/bin/python test_emulator.py --special BOSS_SHAPE

# Iniciar directamente en nivel especial de camino trazable:
./.venv/bin/python test_emulator.py --special WINDING_PATH

# Cambiar el paciente y perfil de dificultad:
./.venv/bin/python test_emulator.py --patient PACIENTE_02 --env configs/alta_exigencia.env
```

---

### 2. Modo Producción con Hardware AR
*Conecta el juego con el proyector físico y el motor C++ Magic Sand mediante sockets OSC/UDP:*

```bash
./.venv/bin/python main.py --host 127.0.0.1 --rx-port 7000 --tx-port 7001 --seed 777
```

**Parámetros CLI de `main.py`:**
| Parámetro | Tipo | Por Defecto | Descripción |
| :--- | :---: | :---: | :--- |
| `--game` | `str` | `quadrant_game` | Nombre del paquete dentro de `games/`. |
| `--patient` | `str` | `PACIENTE_01` | Identificador único del paciente para los reportes. |
| `--env` | `str` | `default.env` | Perfil de configuración clínica en `configs/`. |
| `--seed` | `str/int` | `None` (Aleatoria) | Semilla generativa procedural para niveles reproducibles. |
| `--special` | `str` | `None` | Fuerza inicio en `BOSS_SHAPE` o `WINDING_PATH`. |
| `--host` | `str` | `127.0.0.1` | Dirección IP del motor Magic Sand C++. |
| `--rx-port` | `int` | `7000` | Puerto UDP de entrada (lectura de alturas de arena). |
| `--tx-port` | `int` | `7001` | Puerto UDP de salida (comandos gráficos de proyección). |

---

### 3. Simulador de Motor C++
*Emula el tráfico de red de un sensor Kinect real para pruebas de integración:*

```bash
# Prueba automática de conexión bidireccional y resampleo de grilla:
./.venv/bin/python mock_engine_osc.py --self-test

# Simulación interactiva continua con agente autónomo (autopiloto):
./.venv/bin/python mock_engine_osc.py --autopilot
```

---

## ⌨️ Controles y Atajos de Teclado

| Tecla / Acción | Contexto | Descripción |
| :---: | :---: | :--- |
| `Espacio` | Global | Iniciar partida / confirmar fase de aplanado de arena. |
| `R` | Global | Nivelar instantáneamente el terreno a $0.0\text{ mm}$. |
| `F` | Telemetría / Emulador | Conmutar inmediatamente a ronda especial de **Figura Superpuesta**. |
| `C` | Telemetría / Emulador | Conmutar inmediatamente a ronda especial de **Camino Continuo**. |
| `N` | Telemetría / Emulador | Restablecer a ronda regular de **Cuadrículas Estándar**. |
| `G` | Global | Forzar la exportación de métricas clínicas en disco (`.json` y `.csv`). |
| `Escape` | Global | Cerrar la aplicación de manera ordenada. |
| `Clic Izquierdo` | Emulador | Esculpir arena: acumular / elevar altura ($+\text{mm}$). |
| `Clic Derecho` | Emulador | Esculpir arena: excavar / vaciar profundidad ($-\text{mm}$). |
| `Rueda del Ratón` | Emulador | Incrementar o disminuir el radio del pincel de esculpido. |
| `[` / `]` | Emulador | Ajustar granularmente el diámetro del pincel radial. |

---

## 📂 Estructura del Repositorio

```
SandBox-Games/
├── main.py                             # Composition Root con comunicación OSC/UDP
├── test_emulator.py                    # Emulador interactivo con doble ventana y pincel radial
├── mock_engine_osc.py                  # Simulador de hardware Kinect / motor C++
├── requirements.txt                    # Dependencias de producción
│
├── core/                               # Núcleo desacoplado de infraestructura
│   ├── contracts.py                    # Interfaces de puertos (ISandInputPort, IProjectionOutputPort)
│   ├── procedural_seed.py              # GenerativeSeed (SHA-256) y RoundLevelSpec
│   ├── layers/                         # Subsistema de capas continuas y mapa de arena
│   │   ├── raster_layer.py             # ContinuousSandMap, RasterMaskLayer y LayerEvaluationResult
│   │   └── layered_renderer.py         # LayeredRendererMixin (proyección y telemetría por capas)
│   ├── network/                        # Adaptadores de comunicación en red OSC
│   │   ├── osc_receiver.py             # OSCSandInputAdapter (RX :7000 con resampleo bilineal)
│   │   └── osc_transmitter.py          # OSCProjectionOutputAdapter (TX :7001)
│   └── runtime/                        # Gestión del bucle de eventos y ventanas SDL
│       └── pygame_runner.py            # Orquestador desacoplado de pantallas Pygame
│
├── games/                              # Catálogo de juegos terapéuticos
│   └── quadrant_game/                  # Módulo principal de terapia motriz
│       ├── game.py                     # Modo 1: Juego clásico por cuadrículas
│       ├── layered_game.py             # Modo 2: Extensión híbrida con figuras y capas continuas
│       ├── shape_factory.py            # Fábrica matemática de figuras y caminos trazables
│       ├── procedural_generator.py     # Generador procedural de arquetipos morfológicos
│       ├── config_manager.py           # Gestor de configuración clínica y persistencia
│       ├── metrics.py                  # Telemetría motriz y exportador de sesiones clínicas
│       ├── configs/                    # Perfiles de calibración terapéutica (.env)
│       │   ├── default.env             # Perfil clínico equilibrado
│       │   ├── alta_exigencia.env      # Perfil intensivo con umbrales altos y menor tiempo
│       │   └── baja_exigencia.env      # Perfil de iniciación con tolerancias amplias
│       └── records/                    # Almacenamiento local de reportes (.json y .csv)
│
└── tests/                              # Suite de pruebas automatizadas
    └── test_procedural_seed.py         # Pruebas de determinismo, tolerancias y cobertura
```

---

## ✅ Validación y Pruebas

Para ejecutar la batería completa de pruebas unitarias y verificar la integridad matemática y funcional del sistema:

```bash
./.venv/bin/python -m unittest discover tests
```

**Cobertura de pruebas:**
* Determinismo estocástico y reproducibilidad idéntica con semillas SHA-256.
* Derivación independiente de sub-semillas por ronda (`derive_round_seed`).
* Disyunción geométrica y sustracción booleana de máscaras en capas compuestas.
* Verificación de márgenes seguros de desbordamiento en polígonos de 3 a 8 lados.
* Trazabilidad completa y exportación de reportes clínicos (`.json` y `.csv`).

---

<p align="center">
  <b>SandBox Games</b> — Diseñado con fines de investigación científica y clínica.<br>
  <i>Facultad de Ingeniería — Universidad Distrital Francisco José de Caldas</i>
</p>
