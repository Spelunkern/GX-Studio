# Editing with GX Studio

Set the three sources in **File → Workspace Settings…**. The workspace tree
shows each source and its status. Hover a row to see the full path. A
read-only SQLite connection can be browsed. Use a writable copy of the
runtime database for changes. The editor accepts Unicode paths and writes
edited text in UTF-8. It preserves the source bytes of untouched legacy
text and records wherever the format supports it.

## Files, SQLite and server rules

| Action | Destination |
| --- | --- |
| **Save** in Item, Cash, Skill or NpcSkill | Applies the staged changes to the client SData and corresponding gameplay fields in the active workspace SQLite database. |
| **Install…** in those catalogs | Reconciles the entire client catalog with its SQLite table. It can insert, update or remove definitions. The confirmation shows both paths and the affected table. |
| **Export Copy…** | Writes a copy for offline work or review. **Link SQLite for Export…** in Items lets that copy include a SQLite snapshot. Install still uses the active workspace connection. |
| **Save** in NpcQuest | Writes the client file and updates changed gameplay rules in the linked GX World file. Without a linked server file, a confirmation offers a client-only save. |
| **Install Rules to Server…** in NpcQuest | Reconciles the entire gameplay rule set. The server retains its own dialogue and file encryption format. |
| **Save Client Monster.SData…** and **Save SQLite Mobs…** | Separate commits for the client and the active server database. |
| **Save** in model, cloak and emblem tables | Writes the client table and keeps a dated copy of the original. |

SQLite definitions use `PS_GameDefs_Items`, `PS_GameDefs_ProductList`,
`PS_GameDefs_Skills` (SkillID and SkillLevel), and `PS_GameDefs_NpcSkills`
(SkillID and Rank). Monster definitions use `PS_GameDefs_Mobs` and
`PS_GameDefs_MobItems`. Running GX processes may cache these definitions.
Reload the client or restart GX World as indicated in the save confirmation.

For direct item edits, open **SQLite → PS_GameDefs_Items**. Save confirms the
database path and changed columns. The editor checks that the affected values
still match the ones you opened. If they changed outside Studio, refresh and
review the new values before saving.

### Backups and recovery

Studio stores dated backups in `backups/` beside the portable launcher.
SQLite backups include committed WAL contents. Saves that coordinate more
than one file keep their recovery data in the dated transaction folder.
A pending manifest is used to verify or roll back interrupted operations.
Keep the dated folder intact and reopen the same source when retrying. If
Studio reports that the targets have changed since an interrupted operation,
compare the current files with the backup before restoring anything. Shut
down GX World and GX Login before replacing a runtime database from backup,
including any associated WAL files.

## Items and the Item Mall

Open Item.SData and double-click a row to edit it. **All Items** lists
every recorded item ID, including placeholders and items with no gameplay
properties. Individual tabs focus on their own families. **Ctrl+F** searches
by name or ID. **Grades** groups definitions by their loot grade. The icon
picker uses client icon atlases. **Enchant ID → Browse…** searches valid
consumable materials by name or ID. Quest items show related quests, drop
mobs and objectives when the corresponding client or database data is
available.

An equipment form previews the model selected by its native ITM, MLT or
cloak entry. Drag to rotate. Armor previews use eligible body variants.
For cloaks, **Chest fit** shows the native fit presets. Lapis displays the
base link percentage and gold cost for its cost tier. The Debuff selector
uses the client NPC skill icon and description. Lapisia shows the gold
cost, with enchantment chance determined in GX World.

Cash.SData opens in **Small Icons** and remembers the view. Select a product
to edit its text, code, price, icon and up to 24 item ID/quantity pairs.
Choose a bundle slot and use **Browse Items…** to find an item. Hidden
category-zero entries are preserved. GX uses one active price.

## Player and NPC skills

**Toon Skills** and **Noss Skills** group player skills. Changing **Spell
effect** updates the fields available for that effect, including supported
trap damage, reflection channels and transformation targets. The rank cells
open rank-specific values. **Edit Text…** opens names and descriptions for
every rank. Chain skills can specify the previous skill.

NpcSkill uses the combined GX NPC skill schema. Select a rank when several
ranks share the same SkillID. The form exposes the target, duration, range,
effect, damage or healing, and associated icons and stats.

## NPCs and quests

NpcQuest opens in **Merchants**. The tabs also cover gatekeepers, standard
NPCs and quests. Merchant stock shows item icons and supports search.
**Edit → Item Links…** edits the client’s item-to-quest links. Quest Details
groups requirements, objectives, dialogue and rewards. Its contextual
**Additional Fields…** dialog includes GX flags and timers. Use **File →
Export Sentences of a Quest…** for a UTF-8 dialogue export.

For a workspace catalog, **Server Data Settings…** links the GX World copy
at `game/NpcQuest.SData`. For a standalone client file, **Select Server File…**
can link its matching server file. Look at the two source summaries for paths,
encryption and rule differences before saving.

## Monsters

Double-click a monster to open the compact record view. SQLite values
appear in green and turn red when a corresponding client value differs.
Client values use the regular text color. Focusing a field shows its source,
native name, editable range, and comparison. **More Monster Fields…**
exposes the remaining client and server fields. The model button opens the preview. **Drops >>** shows the nine
drop slots and the client items in the selected grade. Slots 1–6 use integer
percentages, and slots 7–9 accept 0.0001% increments. Native limits include
4,294,967,295 HP and 255 UTF-8 bytes for a client monster name.

**Tools → Import SQLite Values…** previews an import for one MobID or all
matching MobIDs. It uses the saved SQLite values and skips values outside
the client field's range. Localized names are optional. **Save Client
Monster.SData…** writes staged changes with a backup.

## Models, effects and other assets

- **MON** stores monster, NPC and vehicle meshes, textures, animation
  references, sounds, height and effect bindings. **Bone Effects…** edits
  emitter-to-bone assignments. Preview configured action effects from the
  control under the model.
- **ITM/IT2** stores equipment meshes, textures, effects and native model
  flags. The preview can show the enchantment effect resolved from a
  compatible SEFF lookup.
- **MLT** edits character model tables and preserves the table's native
  MLT/ML2 signature. **ALT** exposes animation references.
- **Cloak** includes PC geometry or placement data, CTL texture tables and
  the EmblemFront, EmblemBack and EmblemList catalogs. Choose a texture to
  preview its DDS. Appending keeps existing one-based emblem IDs intact.
- **Open Asset…** opens individual supported files for inspection. DDS,
  PNG and other supported images, bitmap fonts and Ogg playback are
  available. EFT and SEFF default to the full configured effect where
  sequence information is present. The component selector isolates
  emitters. Previews bound drawing work for responsiveness.

The `.svmap` editor supports drawn and manual monster areas, selecting
monsters by name, and moving spawn boxes from the minimap. Save map
placements with **Save Server Map**. Save the current map's safe zones
separately with **Save SafeZones.INI**. Both saves create dated backups.

This beta omits full `.wld` editing and viewing, portions of GX
World’s server-only catalog formats, and the locked Pets, Wings and Costumes
item sections. A source with an unrecognized layout may be unavailable for
editing. Keep the original files to compare results during beta testing.

## Client world layouts

In a GX workspace, use **File → Open World Layout** for a loose `.wld`, or
**New World Layout** to create a flat field or an empty dungeon layout.
The editor opens field and dungeon layouts, including the GX dungeon sky
extension. Double-click a property to edit it. The terrain pane edits
world height Y and the texture byte at one sample at a time. Studio
converts Y to the nearest representable WLD height at 0.02-unit
intervals. The stored height is read-only. A value of 10000 represents
world Y = 0. The status bar distinguishes the FLD world extent from the
number of height samples. A DUN uses the bounding
box of its referenced DG geometry for its extent. The **Minimap** tab
displays the authored image when available. Clicking it in a field
selects a terrain sample using GX's north-up projection.

Opening or creating a WLD starts the GX world renderer directly in an
offline Live 3D View. If Studio cannot locate a compatible renderer, it
asks for a GX executable that supports `-map-preview` and `-map-embed`.
The properties view remains available when the renderer cannot start.
The viewport is embedded on Windows and X11 (including XWayland through
Qt's xcb platform). Other platforms use a separate GX window.
The map window opens maximized on its display. With the pointer over the
3D viewport, use WASD to fly, Q/E to move vertically, and right-drag to look. Press Home to return to the
starting point. Click the terrain to select a sample in the editor.
The workspace browser sorts numbered WLD and SVMAP files by map ID.

### Export server geometry

Use **Export server geometry…** in Live 3D or **File → Export Server
Geometry…** on a numbered WLD. Studio uses the current WLD and SVMAP draft
snapshots, including pending edits. If the SVMAP has no draft changes,
Studio reads its matching installed copy or the file beside the WLD.

Choose a parent directory for the new `GX-geometry-<map ID>-<timestamp>` folder.
GX's native map builder produces collision, navigation and player physics
files plus their manifest and catalog. Dungeon exports also include the
structure-only `mob-dungeons/` generation. Studio verifies artifact and
input hashes before publishing the folder. A failed build leaves the
current map and deployment files in place.

Studio looks for `gx_mapbuild` in the server's `tools/` or `build/`
directory, on PATH, or in the GX development checkout. Place
`gx_recast_baker` beside the binary or set `GX_RECAST_BAKER`. For source
builds, Studio can use GX's `server/tools/mapbuild/generate.py`. Select one
of these builders in the file picker if it cannot be found automatically.

Deploy the WLD and SVMAP matching the export. With GX Server stopped
and the old files backed up, merge the exported files into
`data/geometry/`, including the optional `mob-dungeons/` tree. Keep the
other maps' files. The exported catalog retains the selected server
workspace's entries as of export time. If the destination catalog
changed after export, merge the map ID into its current catalog.

The left panel groups controls into editing modules. **Sky,Clouds,Fog** provides
thumbnail selectors, an inline RGB fog picker and start/end sliders.
**Water** selects a WTR from the workspace and updates the animated
surface on the map. It is available for fields.
**Sounds / Music** displays sound spheres, linked sound boxes and music
boxes in the viewport. Select an outline or a record, adjust its
coordinates, radius and audio resources, then apply. Use **Add here**
with an audio file selected to create a volume at the current listener
position below the camera.
**Labels** displays named-area boxes and edits their bounds and banner
image. The outline captions show the selected sound filename, localized
label text, or banner filename at the center of the region. Localized
text uses the record number in the map's `.txt` file.

**Terrain** is available on field maps. Select a layer and choose a
texture from the installed detail-texture thumbnails. **Add texture
layer** fills an empty slot or appends one within GX's eight-slot limit.
The selected layer also exposes its native tile size and footstep
reference. **Play** auditions the installed footstep for that reference
at low volume. Hold the left mouse button over the 3D terrain to paint or sculpt. The
ring shows the brush radius. Adjust hardness and strength before
painting, raising, lowering, smoothing, or flattening to a world Y.
Drag to apply the brush along the stroke or hold it in place to build up
the effect. Each drag is one undo step. Texture painting edits the WLD material
indices and its companion section alpha DDS files together. The layer
picker opens in the sidebar. Preview edits update the affected terrain
materials and mesh batches while the camera and the rest of the map
stay loaded.

**Portals** edits a client WLD and its matching server SVMAP in one draft.
Configure the GX Server workspace or place a same-numbered SVMAP beside
the WLD. Select a portal by clicking its activation box or using the
sidebar list. The client uses the box in the WLD to send the portal index.
The SVMAP supplies the server trigger point, access rules, destination map
and arrival position. GX Server can override the trigger bounds and
arrival Y through its portal bounds configuration. The viewport shows the client activation boxes and indices.

Use **New** or **Reposition**, then click the field or dungeon surface.
The viewport previews the box at the pointer. Adjust width, height, and
depth in **Box**, fine-tune its bounds in **XYZ**, or edit access and
destination in **Server**. **Apply** records the change in the draft.
Reordering and deletion
update both lists by index. Files with different portal counts can be
inspected in the viewport. A matching pair is required to apply edits.
Undo and redo restore both files together. The install confirmation lists
both paths, and the backup contains both originals and the draft history.
GX Server loads the updated SVMAP when restarted.

**Monsters** reuses the SVMAP spawn-area editor. Select **Place** and
click two opposite corners on the WLD surface, then choose the monster
IDs and counts. Spawn areas belong to the SVMAP. The WLD provides the
terrain or dungeon for placement.

**NPC** reuses the SVMAP NPC editor. Click the starting position, then
choose the type and ID and configure any patrol points. The WLD copy of
an NPC is matched by type, ID and nearby starting position. A new NPC
adds both records. Studio leaves unrelated WLD placements intact and
asks you to resolve ambiguous duplicates before editing.

Use **Reposition** on an existing entry to use the same viewport tool.
Redrawing a monster area keeps its IDs and counts. Moving an NPC
translates all of its patrol points and keeps their orientations.

In **NPC**, select **Draw patrol** to start a new route at the selected
NPC's position. Click the map to add waypoints. Use **Undo point** to
remove the last waypoint, **Cancel** to discard the drawing, or
**Apply patrol** to save it to the paired draft. Applying the starting
point alone makes the NPC stationary.

**Effects** uses the sequence IDs from the installed map EFT catalog.
Search by the original name or numeric ID in **Catalog**. The embedded
preview animates the selected effect and pauses when hidden. Choose
**Preview & place** to see it at the pointer over the map before
clicking the surface. Use **On map** to edit an existing placement. GX validates the sequence and its assets before placement.
Select an effect on the map to move it, set its height, rotate it by
yaw, pitch or roll, or delete it. Studio writes the catalog ID and
orientation to the WLD. Legacy maps with existing effects keep their
declared library and its local IDs.

**Shape**, **Building**, **Tree**, and **Grass** each show only the
installed SMOD models for that WLD group. Search and rotate the model
in the **Catalog** preview. Use **Place one** or **Place group** to
preview positions around the pointer, then click to add them. A group
starts with three objects and has adjustable count, radius and optional
yaw variation. The whole group is one undo step. Click an existing
object in the viewport to pick it up, then click again to confirm its
new position. **On map** also provides manual height, rotation and deletion.
While placing or moving objects or effects, use **1** and **2** for
height (+0.1 and −0.1), **3** and **4** for yaw (−5° and +5°), and
**Esc** to cancel. Hold a key for continuous adjustment. Studio reuses or adds the correct local
asset reference and keeps asset indices stable. **VANI 1** and **VANI 2**
share the installed VANI catalog and keep separate placement lists.
VANI 2 uses the game's blended rendering pass. **MANI** pairs a
Building SMOD with a MANI animation. Studio writes both native indices
and previews the animated pair while placing it.

**Dungeons** places native DG geometry inside a field. The catalog
previews the model and the editor saves it in the WLD's Dungeons group.
Use the same move, height, yaw and delete controls as other assets.
Changing a dungeon placement updates the field geometry and collision.

**Object (ladders)** places models from `Entity/Object` in the map's
native Objects section. During placement or movement, the 3D preview marks
the climbable face in green. The arrow points toward the approach side and
turns with the model when you adjust yaw.

**Lightmaps** paints RGB directly onto the field. Pick the brush color,
radius and opacity, then drag on the terrain. White leaves the underlying
terrain unchanged. Gray darkens it and RGB colors tint it. A stroke can
cross sector boundaries and is one undo step. The sector controls also
support adjusting brightness and contrast or importing a replacement. Install writes the DDS to `world/Field/<map>/` with
the original saved in the draft backup. Dungeon layouts hide Lightmaps,
Terrain, Water and Dungeons.

**Respawns** shows fixed-size markers for the server's SVMAP rebirth
entries. Use **Pick spawn** to create a point on the WLD surface,
**Reposition** to move an existing one, or **XYZ** / **New XYZ** for
manual coordinates. Existing server boxes keep their dimensions when
moved. GX Server uses their floor height and applies its usual spawn
offset.

Both modules use the same map draft, undo history, and backed-up
installation as Portals. Only the active module shows models. GX limits
the preview to its standard nearby visibility cells. The viewport
shows authored spawns and starting positions. The live server runs patrols
and monster AI after loading the installed map.




The viewport shows its measured FPS in the top-right corner.

View range (Low, Medium, High), Glow, Brightness, and Water reflections
are general preview controls at the bottom of the panel. They use the
canonical client settings. Reflections are temporarily disabled while
Water is open and the selected preference returns when leaving it. Map
sounds and music follow the player-height position beneath the camera at
low volume across every module and can be muted independently. Sound
spheres use their authored radius. **Go to region** moves the listener
into a selected audio volume. Fields without music boxes show that in
the Music boxes panel.

Studio automatically keeps each completed edit and its undo history
in a local draft. Ctrl+Z undoes an edit and Ctrl+Shift+Z or Ctrl+Y redoes
it. Reopening the source resumes its draft. **Finish editing** offers
installation, keeping the draft for later, discarding it and its undo
history, or returning to editing.
Installation requires confirmation and verifies a backup of the previous
WLD and modified alpha masks when present, the new versions, and the
draft history. Models, detail textures, lightmaps, water geometry,
dungeon geometry and server gameplay data are separate assets. A new WLD does not create
those companion files or register the map with the server.


## Convert a static model to SMOD

Open **Tools → Model Converter** and select a GLB, glTF, or OBJ model.
Studio reads these files directly. For OBJ, use Y-up coordinates.
Keep external glTF buffers, OBJ material files, and textures in their
original relative locations.

Drag either preview to rotate it. The source panel shows the imported static
mesh and the size of the selected source file. The result panel reopens the
generated SMOD and reports triangles, vertices, mesh count, dimensions,
collision triangles, and the total size of the SMOD and its textures.

Use **Scale** to set the size in GX units. Enable **GX character** to show
the default-height Human Fighter from the linked client workspace beside
the model in both previews. The source preview responds to scale changes
before export. The reference character keeps its native size and stays out
of the exported asset. The converter applies object
transforms and maps the scene to GX's Y-up coordinates. Base color and
texture alpha are supported. Material effects such as normal maps,
metallic/roughness, and skeletal animation are outside the static SMOD
format.

Under **Preview**, choose **Model + collision** to overlay the collision
wireframe in orange or **Collision only** to inspect the mesh by itself.
The left pane shows the planned export collision and the right pane shows
the collision read back from the SMOD. Use **Open SMOD…** to inspect an
existing result.

For **Export collision**, choose **No collision** for decorative objects,
**Use visible geometry** for a simple solid prop, or **Use COLLISION_
meshes** for authored collision. **Generate box** fits a 12-triangle box
around the model. Edit **Center XYZ** and **Size XYZ** to narrow it to the
solid part, such as a tree trunk. The controls use the source coordinates
before **Scale**. Both the visual and collision geometry are scaled when
written to SMOD.

Each conversion creates a fresh folder under `conversions/` beside Studio,
or under the directory selected with **Work folder…**. It contains the
SMOD, its DDS textures under `Entity/Texture/`, and a JSON conversion report.
To install an asset, place the SMOD in the appropriate GX entity category
and copy the textures into the client's `data/Entity/Texture/`.
