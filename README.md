# Mixamo -> [Detis](https://detissoftworks.itch.io/detis-engine)

Turns a Mixamo character (its mesh FBX and its animation FBXs) to `.glb` and its textures to `.dds` that Detis Engine loads.  
Detis has no importer: you copy the finished files into your `content/` folder and point the Mesh, Skeletal and Animation components at them.

This is a community tool. It is not affiliated with or endorsed by Detis Engine or its author. The name "Detis Engine" is used only to say what the tool works with.

## Before using it

**This is NOT a replacement for the Detis Mixamo preset.** The Skeletal component's **Mixamo** coordinate system preset already loads raw Mixamo files (it fixes the Y-up, 0.01 scale and +90 X rotation). This tool does more, all in one go:

- turns the character to face engine forward (-Z). With the preset, it faces +Z.
- gives the files clean names.
- exports the Mixamo textures as `.dds`.
- removes root motion, which the **current** Detis doesn't support.
- scales the character to the height you choose.

Its output already has these fixes, so use it with the **Default** preset (`coordinate_system_preset` `0`), not Mixamo.

>NOTE: In future versions of Detis this little toolchain might be irrelevant, but for now it works for any Detis project.

## Prerequisites

1. Install [git](https://git-scm.com/install/)
2. Tested with **Blender 4.5** and **GIMP 3.0.4** so currently installing those guarantees functionality. Other versions may work, but I haven't checked yet.
3. **Windows only.** The runner (`mixamo_to_detis.bat` and `mixamo_to_detis.ps1`) is Windows-only. The Blender and GIMP scripts are plain Python and may need little change.

>NOTE: **Help wanted: Linux.** I can't test Linux on my machine. If you can, a Linux runner (e.g. a shell script that does what the `.ps1` does) is welcome.

## How to use it

### 1. Set it up (once)

1. Get this with `git clone` rather than a zip download.[^zip]
2. Install **Blender 4.5**. To get textures too, install **GIMP 3** (tested with 3.0.4). Both are free.
3. In this folder, copy `config.example.ini` and name the copy `config.ini`.
4. Open `config.ini` in Notepad and fill in three lines:

   | Line | What to write |
   |---|---|
   | `Blender_Path` | Where `blender.exe` is, e.g. `C:\Program Files\Blender Foundation\Blender 4.5\blender.exe`. |
   | `Gimp_Path` | Where GIMP's `gimp-console-3.x.exe` is, in GIMP's `bin` folder. If it's wrong, the tool asks whether to go on without textures. |
   | `Desired_Character_Height` | How tall the character should be, in metres, from feet to the top of the head, e.g. `1.80`. |

5. Save the file.

### 2. Download the character from Mixamo

**Fastest: download an animation pack.** For a character with a full set of animations (idle, walk, run, turn, jump, ...), get a whole Mixamo pack instead of picking animations one by one:

1. On mixamo.com, choose a character.
2. Search the animations for `pack` and open one, e.g. *Male Locomotion Pack*.
3. Click **Download** with:
   - **Format:** FBX Binary (.fbx)
   - **Skin:** Without Skin
   - **Frames per Second:** 30
4. Unzip it into its own folder. The zip holds the character and every animation of the pack, so that folder is ready to convert.

You can still add single animations to that folder later, as below.

**One by one:**

1. On mixamo.com, choose a character and click **Download** with:
   - **Format:** FBX Binary (.fbx)
   - **Pose:** T-pose
2. With the **same character** still chosen, open each animation you want and click **Download** with:
   - **Format:** FBX Binary (.fbx)
   - **Skin:** Without Skin
   - **Frames per Second:** 30
3. Put the character and its animations in one folder, e.g. `Hero\`. Use one folder per character.

Each output file will be named after its downloaded file, with spaces and `( )` turned into `_`: `Walking (1).fbx` becomes `Walking__1_.glb`. For cleaner names, rename the downloaded files however you like, e.g. `Walking (1).fbx` to `Walking.fbx`.

### 3. Convert it

1. Drag the `Hero` folder onto `mixamo_to_detis.bat`. A window opens and shows the progress.
   - To do several characters at once, drag several folders, or one folder that holds them.
2. Wait for **Summary** and *Press any key to continue*. `failed 0` means it all worked.
3. Find the results in `Hero\Hero_detis\`:
   - `Hero.glb`: the character.
   - One `.glb` per animation.
   - `.dds` files: the textures.
   - `png\`: the same textures as PNGs, to edit or redo with PBR magic if you like.
4. If something failed, open `mixamo_to_detis.log` next to the `.bat`. It holds everything the window showed.

Then copy the results into your game (see **Use the output in Detis** below).

### 4. Add or change things later

- Add or replace files in the character folder and drag it onto the `.bat` again. Only new or changed files are converted again.
- After you change `Desired_Character_Height`, delete the `Hero_detis` folder first. Otherwise the tool keeps the old size.

## What it does

**Mesh or animation.** The FBX with meshes and no action (or only the 1-2 frame T-pose) is the mesh. Every other FBX with an action is an animation. A folder needs exactly one mesh. Output files are named after their FBX, with spaces and `( )` turned into `_` (`Walking (1).fbx` -> `Walking__1_.glb`).

**Mesh file `<name>.glb`** (`<name>` is the mesh FBX name):

- Removes Mixamo's extra `Geo` empty and the T-pose action.
- Joins all meshes into one, merges materials that use the same base colour texture, and names the slots `<name>_<part>` (e.g. `swat_body`). The body comes first, as slot 0.
- Keeps only the UV map the materials use.
- Applies the FBX rotation and centimetre scale, scales to `Desired_Character_Height`, and turns the character to **face engine forward (-Z)**.
- Exports armature + mesh, no animations, no images, at most 4 bone influences per vertex.
- Writes the textures as `png/<name>_<part>_albedo|normal|specular.png`, for the GIMP step and for editing.

**Animation files `<animation>.glb`:** armature + exactly one action each, sampled every frame at 30 fps, on the same skeleton and rest pose as the mesh.

- **Root motion:** horizontal Hips travel is removed, so animations play in place and still loop cleanly. Vertical motion and rotation stay. The removed travel is the straight line from the first frame to the last, so moving the entity at that speed keeps the feet planted. Animations named `*death*` keep their travel.
- The `[summary]` lines in the log list each animation's removed speed in m/s. Use them for your gameplay movement speeds.

**Textures `.dds`** (GIMP), with a full mip chain:

- `*_albedo` -> DXT1 with sRGB mips, or DXT5 if the alpha channel is used.
- `*_normal` -> DXT1 with linear mips, channels not swapped.
- `*_specular` is skipped: Detis materials have no specular map slot.

**Blender options.** `mixamo_to_detis.py` also takes `--keep-root-motion "<globs>"` (default `*death*`). The `.bat` doesn't pass it; run Blender by hand to use it (see the top of the `.py`).

## Use the output in Detis

Engine paths resolve from `bin/`, so they start with `../content/...`. Here's an example layout that could work for you:
```
content/<project>/characters/<name>/
|-- meshes/<name>.glb
|-- animations/<animation>.glb
|-- textures/*.dds
`-- materials/*.mat
```
1. **Rename the animations** to lowercase, with any prefix your code expects (e.g. `Walking__1_.glb` -> `hero_walk.glb`). The engine names each animation after its file, in lowercase. Use that name in `current_animation` and `animation_play`.
2. **Materials:** make one `.mat` per material slot. Copy an opaque `.mat` from the engine's `content/materials/` and set:
   ```ini
   [textures]
   u_albedo_map = ../content/<project>/characters/<name>/textures/<name>_<part>_albedo.dds
   u_normal_map = ../content/<project>/characters/<name>/textures/<name>_<part>_normal.dds
   ```
   Keep `u_use_albedo_map = true` and `u_use_normal_map = true` under `[uniforms]`.
3. **Entity:** on one entity, add these components (in the editor, or in the `.entity` JSON):
   ```json
   {
      "type": "Mesh",
      "mesh_file": "../content/<project>/characters/<name>/meshes/<name>.glb",
      "material_files": ["../content/<project>/characters/<name>/materials/<name>_body.mat"]
   },
   {
      "type": "Skeletal", "coordinate_system_preset": 0, "show_socket_debug": false
   },
   {
      "type": "Animation",
      "animations": [
         {
            "file_path": "../content/<project>/characters/<name>/animations/<animation>.glb",
            "name": "<animation>"
         }
      ],
      "current_animation": "<animation>",
      "animation_playing": true, "animation_looping": true, "animation_paused": false,
      "animation_speed": 1.0, "animation_time": 0.0
   }
   ```
   - `material_files`: one entry per slot, in the slot order printed in the `[mesh]` log line.
   - Leave the entity's rotation at zero: the mesh already faces -Z.
   - Sockets (attachment points) go in the Skeletal component's `sockets` list (`name`, `bone_name`, `position`, `rotation_quat`, `scale`). Mixamo bones are named `mixamorig:<Bone>`, e.g. `mixamorig:Head`.
4. **Play it:** an animation in `current_animation` with `animation_playing` **ON** plays by itself, in the editor too. From Lua: `animation_play(mesh_id, "<animation>", true, 0.0, 0.2)` (loop, from the start, 0.2 s crossfade).
5. **Check it:** run `bin/detis_engine.exe` and look in `bin/log.txt` for load errors. Set `show_socket_debug` to `true` to see the skeleton.

## Things to consider for current Detis built (will update)

- **The engine plays one animation at a time** on the whole mesh: no layers or bone masks.
- **The engine has no root motion.** It plays the Hips movement as bone animation but never moves or turns the entity. A death animation that keeps its travel moves the body up to about 1 m away from the entity. A turn animation turns the mesh, then it snaps back when the animation loops or ends, unless your script turns the entity by the same angle.
- **Animations from another rig** (another Mixamo character) don't fit: the bone names and rest pose must match the mesh. Download each animation for the same character.
- **Placed copies don't update.** Each placed copy of a prefab in a `.world` holds its own `animations` and `material_files`.
- **Texture upside down:** re-export it from GIMP with **Flip image vertically on export** on.
- **Bumps lit from the wrong side:** invert the normal map's green channel and convert it again.

## License
- See [MIT](LICENSE.txt)
- This license covers only the files in this folder. It does **not** cover Detis Engine, Blender, GIMP or Mixamo assets, which keep their own terms.

[^zip]: Windows marks files from a zip download as coming from the internet, and some antivirus programs then flag the `.bat`, because it starts PowerShell with `-ExecutionPolicy Bypass`. Files from `git clone` don't usually get that mark.
