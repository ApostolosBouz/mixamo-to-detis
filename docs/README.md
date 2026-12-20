# Mixamo -> [Detis](https://detissoftworks.itch.io/detis-engine)

Turns a Mixamo character (its mesh FBX and its animation FBXs) to `.glb` and its textures to `.dds` that Detis Engine loads.  
Detis has no importer: you copy the finished files into your `content/` folder and point the Mesh, Skeletal and Animation components at them.

This is a community tool. It is not affiliated with or endorsed by Detis Engine or its author. The name "Detis Engine" is used only to say what the tool works with.

## Before using it

**This is NOT a replacement for the Detis Mixamo preset.** The Skeletal component's **Mixamo** coordinate system preset already loads raw Mixamo files: on load it fixes their Y-up axes, 0.01 scale and +90 X rotation. This tool does more, all in one go:

- turns the character to face engine forward (-Z). With the preset, it faces +Z.
- gives the files clean names.
- exports the Mixamo textures as `.dds`.
- removes root motion, which the **current** Detis doesn't support.
- scales the character to the height you choose.

Its output GLB already has these fixes, so use it with the **Default** preset (`coordinate_system_preset` `0`), not Mixamo.

>NOTE: In future versions of Detis this little toolchain might be irrelevant, but for now it works for any Detis project.

## Prerequisites

1. Install [git](https://git-scm.com/install/)
2. Tested with **Blender 4.5** and **GIMP 3.0.4** so currently installing those guarantees functionality. Other versions may work, but I haven't checked yet.
3. **Windows only.** The runner (`mixamo_to_detis.bat` and `mixamo_to_detis.ps1`) is Windows-only.
4. **Linux currently not supported** since I don't have a linux environment at the moment. It's in the plans though.

## How to use it

### 1. Set it up (once)

1. Get this with `git clone` rather than a zip download.[^zip]
2. Install **Blender 4.5**. To get textures too, install **GIMP 3** (tested with 3.0.4). Both are free.
3. In this folder, copy `config.example.ini` and name the copy `config.ini`.
4. Open `config.ini` in Notepad and fill in these lines:

   | Line | What to write |
   |---|---|
   | `Blender_Path` | Where `blender.exe` is, e.g. `C:\Program Files\Blender Foundation\Blender 4.5\blender.exe`. |
   | `Gimp_Path` | Where GIMP's `gimp-console-3.x.exe` is, in GIMP's `bin` folder. If it's wrong, the tool asks whether to go on without textures. |
   | `Hips_Bone = mixamorig:Hips` | Name of the Mixamo hips bone. You almost never would need to change it, but you never know. |
   | `Keep_Root_Motion` | Animations that keep their travel (root motion), as name patterns separated by commas, case ignored, e.g. `*death*,*dying*`. Without this line, only `*death*` keeps root motion. |
   | `Desired_Character_Height` | How tall the character should be, in metres, from feet to the top of the head, e.g. `1.80`. |

5. Save the file.

### 2. Download the character from Mixamo

**Fastest way is downloading an animation pack with a specific character.** For a character with a full set of animations (idle, walk, run, turn, jump, ...), get a whole Mixamo pack instead of picking animations one by one:

1. On mixamo.com, choose a character.
2. Search the animations for `pack` and open one, e.g. *Male Locomotion Pack*.
3. Click **Download** with:
   - **Format:** FBX Binary (.fbx)
   - **Skin:** Without Skin
   - **Frames per Second:** 30
4. Unzip it into its own folder. The zip holds the character and every animation of the pack, so that folder is ready to convert.

You can still add single animations to that folder later, as below.

**Slowest way is downloading one animation on one character at a time.** This is fine when you just realized you need a few more animations.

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
   - `<character>.glb`: the character, named after its FBX file (the T-pose one).
   - One `.glb` per animation.
   - `.dds` files: the textures.
   - `png\`: the same textures as PNGs, to edit or redo with PBR magic if you like.
4. If something failed, open `mixamo_to_detis.log` next to the `.bat`. It holds everything the window showed.
5. The `[summary]` lines in the log list each animation's root motion speed in m/s. The tool removed that travel so the animation plays in place. Move the entity at that speed in your gameplay code and the feet stay planted.
   - Animations whose name matches a `Keep_Root_Motion` pattern in `config.ini` keep their travel.

Then copy the results into your game (see **Use the output in Detis** below).

### 4. Add or change things later

- Add or replace files in the character folder and drag it onto the `.bat` again. Only new or changed files are converted again.
- After you change `Desired_Character_Height`, delete the `Hero_detis` folder first. Otherwise the tool keeps the old size.
- After you change `Keep_Root_Motion`, delete the `.glb` of each animation the change affects. Otherwise the tool keeps the old ones.

## Use the output in Detis

A few Detis words first:

- An **entity** is an object in a world. Your character is one entity.
- A **component** is a part you add to an entity. A character needs three: **Mesh** (the `.glb` and its materials), **Skeletal** (the coordinate system preset and the sockets) and **Animation** (the animations it can play).
- A **`.mat`** file is a small text file that sets up one material: which textures it uses and a few switches.

Now to set up the character:

1. **Copy the files into your project.** Everything goes under `content/`. Engine paths resolve from `bin/`, so they start with `../content/...`. Here's an example layout that could work for you:

   ```
   content/<project>/characters/<name>/
   |-- meshes/<name>.glb
   |-- animations/<animation>.glb
   |-- textures/*.dds
   `-- materials/*.mat
   ```

2. **Rename the animations** to lowercase, with any prefix your code expects (e.g. `Walking__1_.glb` -> `hero_walk.glb`). The engine names each animation after its file, in lowercase. Use that name in `current_animation` and `animation_play`.
3. **Make the materials:** one `.mat` per material slot. Copy an opaque `.mat` (`type = opaque` under `[general]`) from the engine's `content/materials/`, for example `primitive/primitive_no_texture_white.mat`, into your `materials/` folder. Open the copy in Notepad and set these (if the copy has no `[textures]` section, add it above `[uniforms]`):

   ```ini
   [textures]
   u_albedo_map = ../content/<project>/characters/<name>/textures/<name>_<part>_albedo.dds
   u_normal_map = ../content/<project>/characters/<name>/textures/<name>_<part>_normal.dds
   ```

   Under `[uniforms]`, set `u_use_albedo_map = true` and `u_use_normal_map = true`.
4. **Make the entity:** on one entity, add the Mesh, Skeletal and Animation components. Do it in the editor, or by hand in an `.entity` file (an entity saved as a JSON file, also called a prefab).
   - **In the editor** (`bin/detis_engine.exe`): in the **World Inspector**, right-click and choose **Add New Entity**. Select it, and in the **Entity Inspector** use **Add Component** for each of the three.
     - Mesh: pick the `.glb` as the mesh file and one `.mat` per material slot.
     - Skeletal: leave **Coordinate System** at **Default**.
     - Animation: add each animation `.glb` with **Add Animation**.
     - Then **File > Save World**, or save the entity as a prefab with **Save As** under **Prefab** in the Entity Inspector.
   - **In an `.entity` file**, the three components go in the entity's `components` list:

     ```json
     "components": [
         {
             "type": "Mesh",
             "mesh_file": "../content/<project>/characters/<name>/meshes/<name>.glb",
             "material_files": [
                 "../content/<project>/characters/<name>/materials/<name>_body.mat"
             ]
         },
         {
             "type": "Skeletal",
             "coordinate_system_preset": 0,
             "show_socket_debug": false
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
             "animation_playing": true,
             "animation_looping": true,
             "animation_paused": false,
             "animation_speed": 1.0,
             "animation_time": 0.0
         }
     ]
     ```

   - `material_files`: one entry per slot, in the slot order printed in the `[mesh]` log line.
   - Leave the entity's rotation at zero: the mesh already faces -Z.
   - Sockets (attachment points) go in the Skeletal component's `sockets` list (`name`, `bone_name`, `position`, `rotation_quat`, `scale`), or under **Attachment Sockets** with **Add Socket** in the editor. Mixamo bones are named `mixamorig:<Bone>`, e.g. `mixamorig:Head`.
5. **Play it:** an animation in `current_animation` with `animation_playing` on plays by itself, in the editor too. From Lua: `animation_play(mesh_id, "<animation>", true, 0.0, 0.2)` (loop, from the start, 0.2 s crossfade). `mesh_id` is the entity that has the Animation component.
6. **Check it:** run `bin/detis_engine.exe` and look in `bin/log.txt` for load errors. Set `show_socket_debug` to `true` (**Show Socket Preview** in the editor) to see the skeleton.

## Things to consider for current Detis build (will update)

- **The engine plays one animation at a time** on the whole mesh: no layers or bone masks.
- **The engine has no root motion.** It plays the Hips movement as bone animation but never moves or turns the entity. A death animation that keeps its travel moves the body up to about 1 m away from the entity. A turn animation turns the mesh, then it snaps back when the animation loops or ends, unless your script turns the entity by the same angle.
- **Animations from another rig** (another Mixamo character) don't fit: the bone names and rest pose must match the mesh. Download each animation for the same character.
- **Placed copies don't update.** Each copy of a prefab that you place in a `.world` holds its own `animations` and `material_files`.
- **Texture upside down:** re-export it from GIMP with **Flip image vertically on export** on.
- **Bumps lit from the wrong side:** invert the normal map's green channel and convert it again.

## Contributing (or not)

In the current age of agentic coding, managing pull requests is next to impossible for one person with a day job, even on a ~2000 loc project like this one. So if many people start using this tool and find it useful (or if a future Detis build doesn't render it obsolete), I will be giving collab access on an individual basis, always favouring actual acquaintances to online strangers.

However, feel free to open issues, especially when it comes to bugs surfacing from using other Blender and GIMP versions than the ones I've tested on.

## License

This tool is MIT licensed. See [LICENSE](LICENSE.txt).

The MIT license covers only this tool's own files. Detis Engine, Blender and GIMP are separate programs with their own licenses and terms, and you get and use them under those. Mixamo characters and animations, and the files this tool makes from them, fall under Adobe's Mixamo terms.

[^zip]: Antivirus programs can flag the `.bat` after a zip download. `git clone` usually avoids it.
