# ATLAS

**Explore the solar system, plan a trip to the Moon, and fly a light sail to Alpha Centauri. It all runs on your own computer, in your browser.**

![Orbiting the 3D solar system in ATLAS](docs/images/solar.webp)

No account, API key or GPU needed. Once it's installed, the simulations work offline.

## Try it

You need Git and Python 3.12 on Linux or macOS.

```sh
git clone https://github.com/colt2822/elyraon-atlas.git
cd elyraon-atlas
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
./start.sh
```

Then open **http://127.0.0.1:8137**.

## Three things to do first

### 1. Fly a light sail to Alpha Centauri

![A light sail passing Alpha Centauri A](docs/images/sail.jpg)

Open [Interstellar](http://127.0.0.1:8137/interstellar), choose a cruise speed and sail angle, then try to slow down using only starlight. **Search 4,096 fixed-angle paths** looks for a better approach.

It's hard. An early version of ATLAS reported that a sail had been captured into orbit in under a century. When we added relativistic light pressure, the same mission flew straight past at about 1,304 km/s. The app shows you both, and the [audit](ASTRA_003_AUDIT.md) explains what went wrong. **Can you find an approach that does better?**

### 2. Send cargo to the Moon

![Comparing human, robot and probe crews on a lunar cargo run](docs/images/planner.jpg)

On the home page, choose **Load 400 km Earth → Moon example**. Compare human, robot and probe crews carrying the same cargo, scrub through the trip, and save the plan as a file you can share.

### 3. Wander around the solar system

Follow Voyager 1, Halley's Comet, Ceres or Eris along paths built from JPL Horizons data. Drag to orbit, or switch to **Free flight** and use WASD.

## Also inside

| Page | What it does |
|---|---|
| [Orbit](http://127.0.0.1:8137/orbit) | Launch a probe around a star and see whether its motion reveals the law of gravity |
| [Discovery](http://127.0.0.1:8137/discovery) | Recover hidden formulas from data, then test them on points the search never saw |
| [Network](http://127.0.0.1:8137/network) | Plan bases, stations and the flights between them |
| [Lab](http://127.0.0.1:8137/lab) | Run small design studies, including one you can step through |
| [Research](http://127.0.0.1:8137/research) | Replay the light sail missions and see which checks they pass |

You can also [make your own crew](MODS.md) or [connect an AI assistant](PROVIDERS.md). AI is optional and off by default.

## How real is it?

The simulations use real equations with simplified assumptions, and the pages say what they leave out. ATLAS is for learning and experimenting, not for planning actual flights. No light sail capture here has been established as physically achievable.

- [Technical notes](docs/SCIENCE.md): models, units, data sources and limits
- [Mission 003 audit](ASTRA_003_AUDIT.md) and [numerical review](MATH_AUDIT.md): what we checked and what failed

## Contributing

Bug reports, mods and better sail trajectories are welcome. Start with [COMMUNITY.md](COMMUNITY.md) and [MODDING.md](MODDING.md).

To run the main tests (the second command needs Node 22):

```sh
.venv/bin/pip install -r requirements-test.txt
.venv/bin/python -m pytest -q tests
node --test tests/*.test.js
```

## License

ATLAS is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE). You can use, study and modify it for noncommercial purposes. Planet textures, images and data keep their own terms, listed in [ATTRIBUTION.md](ATTRIBUTION.md).
