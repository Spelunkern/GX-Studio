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

The Consumables list and editor show the full GX skill ID for known aliases.
Item.SData stores the low byte in `Range`. A full item install keeps an
existing SQLite consumable skill ID when its low byte matches the item file.

Open Item.SData and double-click a row to edit it. **All Items** lists
every recorded item ID, including placeholders and items with no gameplay
properties. Individual tabs focus on their own families. **Ctrl+F** searches
by name or ID. **Grades** groups definitions by their loot grade. Right-click a
grade and choose **Empty grade…** to set all its items to grade 0, including
items hidden by filters. Confirm the operation, then use **Save** or **Install**
to apply the pending edits. The icon picker uses client icon atlases. **Enchant ID → Browse…** searches valid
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

Each item page can be narrowed with **Filter** beside the tabs, or by
right-clicking its tab or column header: class and armor or weapon type on the
gear and weapon pages, faction and type for accessories, faction for capes and
mounts, link target for lapis, and quest items or consumables. Filters combine
with Find and are remembered per page while the window is open.

**Restrict.** is the item's `ReqOg` byte:

| Value | Selector | Effect in Shaiya GX |
| --- | --- | --- |
| 0 | No Restriction | Can be dropped, traded and stored anywhere. |
| 1 | Account Bound | No drop, trade, duel wager, player market, auction or guild warehouse. The personal warehouse moves it between the account's characters. |
| 2 | Character Bound | As 1, and it cannot enter the personal warehouse. |

NPC merchants buy all three. Save writes it to Item.SData and SQLite; restart
GX World and the client to apply it.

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

## Themes

The **Theme** menu changes the look of the whole Studio at once, without a
restart, and remembers the choice in `studio.ini`:

- **Classic:** the original light look, and the default.
- **Dark:** charcoal with a blue accent.
- **Blue:** a clearly blue light theme.

A theme is one table of named colors in `gx_items/themes.py` (window, text,
selection, borders, and the colors for matching, differing and read-only
values), so adding a theme means adding one table. Model and map previews keep
their own backgrounds in every theme.

## Drops editor

Open **Drops editor** below **SQLite** in a GX workspace. The editor uses
SQLite for drop slots and grade membership. Compatible client data supplies
the monster model and item atlas icons. Select a slot or enter a grade to
inspect its item names and icons.

Choose a server map and a spawn area to limit the list to the MobIDs defined
by that `.svmap`. Select individual monsters with Ctrl or Shift, or use
**Select Visible** after filtering. Select a drop slot, enter its grade and
rate, and click **Set**. **Clear** disables that
slot. Mixed values are shown when the selected monsters have different
drops. Each action stages only the selected slot.

**Save SQLite Drops** writes the staged changes together and creates a
verified backup. The map is a selection filter. Drops are shared by MobID,
so changes apply wherever those monsters spawn. Restart GX World after
saving to load the new values. Monster drop grades use 1–5000, and grade 0 disables the slot.

## Starter items

Open **Starter items** below **Drops editor** in a GX workspace. It edits
`PS_GameDefs_BaseItemsDefs`, the items each race and class receives when a
character is created. Pick a race and class, then add, remove or reorder its
items. Each item has:

- **Position:** *Automatic* keeps the original placement (the first weapon is
  equipped, the rest fill bag 1). *Equipped* puts it in any equipment slot it
  fits (armor, weapon, shield, cape, rings, bracelets or a vehicle) and *Bag*
  at an exact bag and slot. Level, race and class are not checked, and whether
  the item can be traded is the item's own property.
- **Lapis:** up to six linked lapis, limited by the item's sockets and the
  lapis that fit its kind.
- **Recreation and enchant:** per-stat values up to the item's maximum, only
  the stats its kind can roll, no more distinct stats than it allows, and an
  enchant level up to the cap in `ItemEnchant.ini`.

The editor disables whatever the selected item cannot hold, and the server
treats any invalid part as inactive, so a bad value never blocks a new
character. A row whose position is taken or does not fit is shown in red; the
server carries it in the first free bag slot. There is no durability.

**Save Starter Items** replaces the rows of the changed classes in one
transaction after a verified backup. Restart GX World to load the new items.
An older database is upgraded the first time the current GX Server starts.

## Status, experience and class tables

Three more tables below **Starter items** edit the numbers GX World loads at startup. Restart GX World after saving.

- **Status Defs** (`PS_GameDefs_StatusDefs`): base HP, SP and MP for each class and level. Pick the class in the box
  at the top. *Add level* appends the next level (copying the last one) and *Remove last level* drops the top one.
  *Per-level formula…* fills HP, SP and/or MP of every level as `level 1 value + added per level × (level − 1)`, for the
  chosen class or all classes. The result stays staged until you save.
- **Experience Defs** (`PS_GameDefs_ExpDefs`): cumulative experience to leave each level. The last row is the level
  cap. Values never fall and levels stay consecutive.
- **Class Stats** (`PS_GameDefs_ClassStats`): starting attributes, automatic gains per level and the stat and skill
  points granted per level for every playable race and class.

Edit a number directly in the grid; a value outside its allowed range is put back. Saving checks the rules above,
backs up the database to the Studio `backups` folder and refuses to overwrite changes made in SQLite since loading.

## World drops

Open **Server Data → WorldDrops.ini** in a GX workspace. Add or edit rules
with a loot grade, an inclusive monster level range and a literal drop
percentage from 0 to 100, with up to eight decimal places. Grades 1–5000
are available for loot groups.

With GX SQLite connected, expand a grade in the browser beside the rules
to see its objects, item IDs and available client icons. Enter a grade
number to show just that group. Selecting a rule opens its grade in the
browser.

With GX SQLite connected, **Find Item Grade…** shows eligible objects and
their grades. Search by name or item ID, or enter an exact grade in the
filter. Choosing an object sets its grade, and the rule rolls against the
whole grade pool. The picker uses client icons when the client catalog is
available.

Use **Save WorldDrops.ini** to write the rules and create a verified dated
backup. Restart GX World to load the changes.

## Models, effects and other assets

- **MON** stores monster, NPC and vehicle meshes, textures, animation
  references, sounds, height and effect bindings. **Bone Effects…** edits
  emitter-to-bone assignments. Preview configured action effects from the
  control under the model.
- **Vehicle.MON** records have a **Rider pose** of *Seated* (1) or *Standing*
  (2), stored in the byte after the record name. Accepting the editor writes 1
  for any value other than 2.
- **Vehicle.MON** also loads the sibling `bones.ini` for its race. Open a
  model to see the male rider and optional female passenger in the mount's
  idle pose. Use the zoom menu or scroll over the preview. At magnifications
  above **Fit**, the selected bone becomes the zoom center.
  **Show bone map** draws the numbered skeleton. Pick a bone to highlight it
  and click **Set rider** or **Set passenger**, or enter its index directly.
  **None** in the passenger field leaves a single seat. Model indices and
  bone indices are zero-based. The editor stages both files and **Save**
  writes the changes together with verified backups. Restart the client
  to load the saved tables.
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

GX Studio supports a subset of client `.wld` and GX World catalog layouts.
A source with an unrecognized layout may be unavailable for editing. Keep
the original files to compare results after saving.

## Texture mipmaps

**Edit → Check Texture Mipmaps…** scans the model textures of the open client
data (`Character`, `Monster`, `Npc`, `Vehicle`, `Item` and cloak cloth DDS) and
its scenery textures (`Entity`, `Terrain` and `World`), and lists the ones whose
mip chain is incomplete, with the missing levels and the bytes each fix adds.
Effect, sky and interface textures are left as they are.
Untick any file you want to leave alone, press **Fix
selected**, and confirm the list. Each original is copied to
`backups/Mipmaps/<date>/` before it is replaced. Missing levels are box-filtered
from the last stored level and encoded in the texture's own format (DXT1, DXT3,
DXT5 or 24/32-bit uncompressed), like the GX client's offline tool. Other
formats are skipped.

## Convert text to UTF-8

GX uses UTF-8 text. Older clients store names, descriptions and dialogue in a
language-specific encoding. **Edit → Convert Text to UTF-8…** checks the Item,
Skill, NpcSkill, Monster, Cash and NpcQuest catalogs and the INI files of the
open client data, plus the server's NpcQuest catalog when it is connected, and
lists the files with other text.

Expand each file to preview the converted text. Studio detects Western, Russian,
Turkish, Greek, Thai, Korean and Japanese text. Choose **Original language** when
the preview is wrong, and always for Polish, Czech, Hungarian, Romanian,
Vietnamese and Chinese, which cannot be told apart reliably. Korean text left
in a translated client is still read as Korean.

**Convert selected** copies each original to `backups/UTF-8/<date>/` and then
replaces the file. Only text outside UTF-8 changes; IDs, values and encryption
are kept. Studio closes the client data while it works and opens it again when
you close the window. When you open client data with such text, Studio offers
this tool; tick **Do not ask again for this folder** to stop the notice. The
`sysmsg-uni.txt` and `world/*.txt` tables use UTF-16 and are left as they are, and
so are the resource names inside models and maps. Convert EP4.5 and EP6.4
catalogs to EP5.4 first.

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

## Collision boxes

Collision boxes (`cbox` / `c_box` model names and `Box_C`) are invisible in the game.
Studio draws them as translucent magenta volumes with outlines in Live 3D, and
as solid shapes in the catalog preview, so they can be placed and edited. The
Live 3D overlay needs a GX World Preview build that includes it.

### EP5 skill options

The skill editor shows explanations for details 74–77, 84, 96–98 and 126,
flat absorption (ability 48) and the two REC damage modes (6 and 7). Hover
over the selected option or an entry in the drop-down list to read its
behavior. For periodic debuffs (61), each rank exposes its periodic damage
type next to the Time Damage values. Type 12 uses those values for the first
pulse after two seconds and doubles each subsequent pulse to a cap of
30,000 per pool. The Mob Skill Editor exposes the same periodic damage selector.

## Auras

Item type 125 is an aura, a cosmetic effect at the character's feet. Its
**Model** is a section of `Item/Auras.ini`, whose `Effect` names an `.eft` file
of the client's `Effect` folder:

```ini
[Aura_1]
Effect = Aura1.EFT
```

The Aura Editor plays that effect on a reference character, lets you choose
another one and saves only that line. `Auras.ini` also opens from the client
shortcuts, where new sections can be added. Stats, price and icon
(`interface/icon/auras.png`, 16 columns) are edited like any other item.

## Wings

Item type 121 is a wing. Its **Model** is a record of `Character/Wing/wing.MON`,
which also opens from the client shortcuts beside `Monster.mon`. The Wing
Editor in the item window shows the record on a reference character from any
race and class, hung from the skeleton exactly as the GX client does. The game
draws wings at their authored size. Effects attached to the wings are edited in
`wing.MON`, like any other model.

## Costumes

Type 150 items use their Model field as the ID in `Item/Costumes.ini`.
Open that table from the client data tree to edit the torso, hands, legs,
boots and helmet MLT indices (saved as readable INI) and preview the result on a selected body and sex.
The **Show helmet** control affects only the preview. Studio uses the character's own face and hair in the preview.
An incomplete set of compatible models displays an unavailable message.

Use the **Costumes** item tab to edit the costume ID, attributes and
recreation settings. Inventory icons come from `interface/icon/costumes.png`.

The **Costumes** item editor shows the linked costume on a character
beside its fields. The preview can switch body, sex and helmet visibility.
