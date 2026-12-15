# Build a crew profile for the lunar route

Use a current Node.js installation with the built-in test runner. From the repository root, run `node tools/atlas-mod.cjs init my.json`. The command creates a versioned JSON file and refuses to replace an existing file.

Edit the Author profile in your copy. Each unit has a transport mass in kg (`unit`), equipment in kg (`support`) and consumables in kg per day (`daily`). The example values are editable assumptions. For two units on a five-day trip, the profile adds twice the sum of transport mass, equipment and five days of consumables.

1. Run `node tools/atlas-mod.cjs validate my.json` to check the fields and ranges.
2. Run `node tools/atlas-mod.cjs test my.json` to calculate the sample trip and check reproducibility.
3. Run `node tools/atlas-mod.cjs build my.json lunar.json` to package the sample network and profile.
4. In [Solar](http://127.0.0.1:8137/solar), export your current plan first. Under **Verified bundles**, import `lunar.json`. Inspect the Author row alongside the standard crews. Change one value in the source, build to a new file and compare the departure masses.

The Python entry point `python3 -m atlas.mods` accepts the same arguments and requires Node. To apply just the profiles to your own route, use **Custom profile file** with a bare profile map shaped like [crew.json](web/crew.json). Keep the versioned envelope for the CLI.

The SHA-256 digest detects changed contents. Anyone can recompute it, so verify the author separately. This SDK accepts data only and supports crew profiles. It cannot load executable physics extensions.
