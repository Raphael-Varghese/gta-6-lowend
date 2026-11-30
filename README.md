# GTA 6 Low-End

An independent personal project exploring an open-world, Vice City-inspired 3D driving game built with Python and Panda3D, with performance-conscious design for laptops using integrated graphics.

> **Personal project notice:** This is an independent, unofficial personal project. It is not affiliated with, endorsed by, sponsored by, or connected to Rockstar Games or Take-Two Interactive. Grand Theft Auto and related names are trademarks of their respective owners. This repository does not contain official GTA VI code or assets.

## Project Status

**Pre-development / Planning**

The game has not been implemented yet. The initial goal is to establish the technical architecture, gather properly licensed assets, and validate performance on low-end hardware before expanding the world and gameplay systems.

## Project Goals

- A large, explorable coastal city inspired by the atmosphere of Vice City.
- A hybrid world built from modular environment assets and procedural systems.
- Dynamically loaded world regions to limit memory and rendering costs.
- Vehicle-focused gameplay, with realistic-feeling driving and vehicle interaction.
- Traffic, pedestrians, and police-response systems, developed incrementally.
- Third-person character and vehicle cameras.
- A configurable HUD, menus, audio, and graphics settings.
- Scalable rendering designed to run on integrated GPUs.

These are development goals, not claims about features that currently exist.

## Planned Technology

| Component | Technology |
|---|---|
| Language | Python 3 |
| 3D Engine | Panda3D |
| Model Loading | panda3d-gltf |
| Rendering | OpenGL initially |
| Physics | Panda3D Bullet + custom vehicle logic |
| Models | GLB / glTF |
| Audio | OGG / WAV |
| Shaders | Custom GLSL |
| World | Procedural + modular asset streaming |

## Initial Hardware Target

| Component | Specification |
|---|---|
| CPU | Intel Core 3 100U |
| GPU | Intel integrated graphics |
| System RAM | 8 GB |
| Display | 1920 × 1200 |
| Display Modes | Windowed, Borderless Fullscreen, Fullscreen |
| FPS | Configurable, including uncapped |

Performance will be measured on the actual target machine. Resolution, visual quality, world density, and effects will be adjustable. No fixed frame rate is guaranteed at this planning stage.

## Performance Principles

The project will prioritize consistent frame times and predictable memory use over expensive effects.

Planned techniques include:

- Frustum and distance culling.
- Level-of-detail models.
- Instancing for repeated scenery.
- Chunk-based world streaming.
- Simplified collision meshes.
- Texture-size limits and mipmaps.
- Limited dynamic lights and shadow casters.
- Optional, scalable post-processing.
- Profiling before adding costly systems.

A large world will need careful asset budgets. A single monolithic city model or unlimited high-resolution textures would be unsuitable for the initial 8 GB RAM target.

## Asset Policy

Models, textures, fonts, and audio will be supplied separately by the project maintainer or obtained from sources whose licenses permit the intended use.

**Do not assume that a model being downloadable from Sketchfab or another asset site makes it free to use.** Check the individual asset's license, attribution requirements, redistribution terms, and commercial-use restrictions before including it.

Large third-party assets will not be committed to this repository by default.

Do not upload copyrighted game assets, ripped GTA assets, or files you do not have permission to redistribute.

## Planned Repository Structure

\`\`\`text
gta-6-lowend/
├── README.md
├── vice_city.py
├── assets/
│   ├── models/
│   ├── textures/
│   ├── audio/
│   └── fonts/
└── docs/
    ├── planning/
    └── asset-guide/
\`\`\`

## Development Roadmap

1. Planning and asset specification.
2. Rendering prototype.
3. Vehicle physics and camera systems.
4. World streaming and LOD.
5. City environment and population.
6. Traffic, pedestrians, and AI.
7. Missions and gameplay systems.
8. Audio, HUD, menus, and presentation.
9. Optimization and packaging.

Each milestone depends on testing the previous one. The complete feature set is not expected to exist in the first playable build.

## Running the Project

There is no runnable game build yet. Installation instructions will be added when the first prototype and its dependency versions are ready.

## Contributions

This is currently a personal project. Suggestions, bug reports, and constructive feedback are welcome, but please check with the maintainer before contributing or redistributing third-party assets.

## License

No blanket open-source license is granted at this stage. Unless a future LICENSE file states otherwise, all original source code and project materials in this repository are reserved by the author. Third-party assets remain subject to their own licenses.
