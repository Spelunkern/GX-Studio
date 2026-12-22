# GX Studio

GX Studio is the spiritual successor to **Shaiya Studio (shStudio)**, the
editor that Castor introduced in 2011 and that the Shaiya community has
relied on for over a decade. Thank you, Castor, for giving the community
a practical way to work with Shaiya's files.
[Read Castor's original release post](https://www.elitepvpers.com/forum/shaiya-pserver-guides-releases/1063024-release-shstudio-multi-purposes-editor.html).

GX Studio is a modern, lightweight, open-source desktop editor built with
Python and Qt for **Shaiya GX**, with portable builds for Windows and Linux. Browse assets, edit game data, and see map changes in 3D from
one workspace. Everyday editing uses visual controls
and guided save dialogs, so you don't need programming or file-format
knowledge to get started.

[Download GX Studio](https://github.com/Spelunkern/GX-Studio/releases) ·
[Screenshot gallery](gallery/README.md) · [Editing guide](docs/editing.md) ·
[Build and release guide](docs/building.md)

[![GX Studio Live 3D map editor showing the terrain, water, and editing sidebar](gallery/studio-live-map.png)](gallery/README.md)

## What you can do

- **Edit maps in Live 3D.** Open a WLD directly in the GX renderer, paint
  terrain and RGB lightmaps, sculpt heights, adjust water and weather,
  and place objects, effects, and dungeon geometry.
- **Edit linked client and server maps.** Work with portals, monsters,
  NPC patrols, and respawn points through the visual editor. The shared
  draft keeps related WLD and SVMAP changes together when you undo or install.
- **Browse and edit game data.** Use model previews, texture and icon
  pickers, and dedicated editors for items, skills, quests, NPCs, monsters,
  and the Item Mall. Draft history and verified backups help you recover
  from mistakes.
- **Edit drops by map or spawn area.** Select the monsters to update,
  inspect item icons and names by grade, and save the chosen slots to SQLite.
- **Explore older Shaiya data.** GX Studio starts in the GX workspace. Choose
  **File → Open Legacy Data…** to
  inspect supported older client files and browse or extract legacy
  archives. Editing and installation target [Shaiya GX](https://github.com/Spelunkern/Shaiya-GX).

## Download and start

| Platform | Archive suffix | Launcher |
| --- | --- | --- |
| Windows x86-64 | `windows-x64.zip` | `GX Studio.exe` |
| Linux x86-64 | `linux-x64.zip` | `GX Studio` |

1. Download the archive for your system from [Releases](https://github.com/Spelunkern/GX-Studio/releases).
2. Extract the entire folder to a writable location. Run the launcher inside
   the folder. Bundled Python and Qt run without a separate Python installation.
3. Open **File → Workspace Settings…** and choose the sources you want to use.

The Linux build targets Ubuntu 22.04 or equivalent system libraries on a newer
distribution. Each release publishes
`SHA256SUMS.txt` for download verification.

The package contains the editor and its dependencies. Point it at your own
Shaiya GX data and GX Server installation.

## Interface language

Open **Languages** next to **Views** and select English (default), Spanish,
Brazilian Portuguese, German, French, Turkish, or Russian. Restart GX Studio
to apply the selection. The interface language is saved in `studio.ini`.

Interface strings live in the UTF-8 JSON file `gx_items/resources/appmessage`.
Use `appmessage("message_id")` for UI text and `Message("message_id")` for
metadata resolved by `display_message` when an editor opens. Assign separate
IDs to identical words with different meanings. New entries need only the
original English string under `en`. Studio falls back to that exact text for
missing languages. Preserve numbered placeholders in translations. Editor tabs, field labels,
tooltips, and Studio validation messages use the selected language. Game
catalog text and native identifiers are displayed as stored.

## Workspace

| Source | Choose | Purpose |
| --- | --- | --- |
| **Client Data** | Shaiya GX installation or its loose `data/` folder | Catalogs and assets for editing and previews |
| **Server Data** | GX Server installation or the data directory containing `game/` | GX World files such as `game/NpcQuest.SData` |
| **SQLite** | Automatic detection or a manual `rapture.sqlite` | Gameplay definitions and direct SQLite item edits |

SQLite looks for running GX World and GX Login processes. With a selected
server installation, it can also open that server’s `runtime/rapture.sqlite`
while GX is stopped. If detection finds several candidate databases, select
one explicitly. **Views → Detect GX Database** restores automatic detection.

Right-click **Client** to choose the client folder. **Shortcuts** groups
frequently used catalogs and **All Files** browses the loose data tree.
Double-click a supported file to open it. The **Encryption** column shows
the SData envelope the editor can identify.

`studio.ini` stores paths and interface settings alongside the launcher.
`backups/` holds dated copies created by saves and installs. Each portable
folder has its own settings and backups. Paths under the portable folder
move with it. External paths keep their absolute locations.

## Supported formats

| Format or source | Editing and previews |
| --- | --- |
| `Item.SData` | Item families, grades, icon and enchant pickers, equipment models, lapis and quest links. SQLite item definitions through Save, Install or direct editing. |
| `Cash.SData` | Item Mall products, icon atlas, prices and 24 bundle slots. SQLite product synchronization. |
| `Skill.SData`, `NpcSkill.SData` | Player and Noss skills, NPC skills, named effects and rank-specific fields. Install uses the GX keys for each catalog. |
| `NpcQuest.SData` | Merchants, gatekeepers, standard NPCs, quests, dialogue and item links. Client and GX World files are handled separately. |
| `Monster.SData` and SQLite | Monster appearance, model preview, movement, attacks, resistances, experience, gold and drop grades. Separate client and SQLite saves. |
| `.MON`, `.ITM`, `.IT2`, `.MLT`, `.ALT` | Model tables, equipment, animation references and supported effect bindings. |
| Cloak `.PC` and `.CTL`, emblem `.DAT` | Cloak geometry and textures, emblem placement and texture catalogs. |
| Client `.wld` | Live map creation and editing. Terrain, lightmaps, water, sky and fog, audio, labels, objects, animations, effects and placed dungeons. |
| Server `.svmap` | Client minimap and editing for ladders, NPC patrols, monster areas, portals, spawn boxes, and named areas. Ladder objects placed in the WLD also rewrite the `.svmap` ladder list, so the server knows every ladder. |
| Asset viewers | `.3DC`, `.3DO`, `.3DE`, `.ANI`, `.MANI`, `.VANI`, `.WTR`, `.SMOD`, `.DG`, `.EFT`, `.SEFF`, images, fonts and `.ogg`. |

**Format and preview limits.** Several GX World catalogs remain outside editing coverage. Some historical
encrypted SData variants open read-only. Live 3D requires a compatible
Shaiya GX renderer and loose client data. See the
[editing guide](docs/editing.md) for field ownership, save behavior, recovery,
supported textures and preview limits.

## License

GX Studio source is available under the [BSD 3-Clause License](LICENSE).
[Third-party notices](NOTICE.md) cover format references, borrowed resources
and the libraries that ship in the portable packages.
