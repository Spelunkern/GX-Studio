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
uses the client NPC skill icon and description. The Lapisia Editor and
SQLite item view expose **Upgrade success (Special)**. Standard rate (0)
uses the GX World chance table. Guaranteed 100% (71) succeeds on eligible
upgrades. The gold cost is set separately through ReqIg.

Right-click an item and choose **Nullify item…** to turn it, after a
confirmation, into a hidden native placeholder (`???177`, no properties,
every value 0, still stackable). The item is not removed; Save or Install
applies it to the client table and SQLite, and Revert item undoes it before.

Cash.SData opens in **Small Icons** and remembers the view. Select a product
to edit its text, code, price, icon and up to 24 item ID/quantity pairs.
Choose a bundle slot and use **Browse Items…** to find an item. Hidden
category-zero entries are preserved. GX uses one active price. Each product belongs to one of six sections, matching the six Item Mall
tabs of Shaiya GX. The last two, **Costumes** and **Pets**, accept any
product. The section is stored in Cash.SData only; the SQLite product list
has no section column.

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
World’s server-only catalog formats, and the locked Wings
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


## Costumes

Type 150 items use their Model field as the ID in `Item/DualLayerClothes.SData`.
Open that table from the client data tree to edit the torso, hands, legs,
boots and helmet MLT indices and preview the result on a selected body and sex.
The **Show helmet** control affects only the preview. Studio preserves the
native face value and uses the character's own face and hair in the preview.
An incomplete set of compatible models displays an unavailable message.

Use the **Costumes** item tab to edit the DualLayer ID, attributes and
recreation settings. Inventory icons come from `interface/icon/icon_duallayer_dds.png`.

## Weapon skins

Use the **Weapon Skins** item tab for type 149. The **DualLayer ID** is the
item's Model byte. **Edit Weapon Skin…** in the item editor opens its row. **Save and Use**
saves the ITM selection and puts the chosen DualLayer ID in the item
editor. Confirm the item and save the item catalog to persist that link.
**File → Edit Weapon Skins…** opens the shared
`Item/DualLayerClothes.SData` table and edits only the first selector of
each skin row. Select an equipped weapon family to preview that selector's
record in its ITM. **Choose ITM model** lists the available indexes for
that family and assigns the selected index to the shared skin row. If
the record or its assets are missing, the game keeps
the equipped weapon's appearance. Assign skin icons from
`interface/icon/weaponskin.png`, a 16 × 16 grid.

## Pets

Edit type 120 from the **Pets** tab. The item Model byte is an offset into
the client Monster.SData pet range. The item editor shows row
`4000 + Model` with the MON index and visual scale. Use the reference body
and sex controls to compare the pet with a player at the same scene scale.
Confirming the item writes changes to client Monster.SData with a backup.
Items sharing the offset also share that appearance. Pet icons come from
`interface/icon/pets.png`.
