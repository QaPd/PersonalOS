# PeanutOS

<img src="system_files/usr/share/pixmaps/peanutos-logo.png" alt="PeanutOS logo" width="120" align="right">

PeanutOS is a personal Linux desktop built on [Bazzite](https://bazzite.gg) (Fedora Atomic with KDE Plasma).
GitHub rebuilds it every day, so it keeps getting Bazzite's updates, and any update can be undone from the boot menu.

## Versions

| Image | For |
|---|---|
| `ghcr.io/qapd/peanutos-nvidia:stable` | PCs with NVIDIA RTX graphics cards (uses NVIDIA's open driver, required for RTX 50 series) |
| `ghcr.io/qapd/peanutos:stable` | AMD/Intel PCs and virtual machines |

<img src="system_files/usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/contents/previews/fullscreenpreview.jpg" alt="The PeanutOS Shell desktop" width="720">

## What's in it so far

- **PeanutOS Shell**, its own look: cream and peanut-orange colors, a floating taskbar in the middle of the screen,
  peanut wallpaper, the DM Sans font and Papirus icons
- PeanutOS cursors: the Bibata Modern set, recolored peanut
- A dark-roast night side: the boot screen, login screen and lock screen
- PeanutOS log-out popup (shut down, restart, sleep, log out) and splash screen
- Terminal (Konsole) in PeanutOS colors, with the peanut in `fastfetch` and PeanutOS welcome text
- PeanutOS name and peanut logo: About this System, start button
- **Peanut**, the built-in assistant, powered by Claude (see below)
- **Roblox and Roblox Studio**, installed for you and pinned to the taskbar (see below)
- The official Claude app, one click away in the start menu
- Everything Bazzite already includes: Steam, graphics drivers, media codecs, automatic updates

## Try it in a virtual machine (Windows Hyper-V)

1. Download the Bazzite installer from [bazzite.gg](https://bazzite.gg): desktop, KDE Plasma, AMD/Intel graphics.
2. In Hyper-V Manager, create a **Generation 2** VM: 8 GB RAM, 100 GB disk, the Default Switch for network.
   In the VM's settings, give it 6 processors, and under Security either turn Secure Boot off or set the template to *Microsoft UEFI Certificate Authority*.
3. Install Bazzite, create your account and log in once.
4. Open Konsole and switch to PeanutOS, then restart:

   ```bash
   sudo bootc switch ghcr.io/qapd/peanutos:stable
   systemctl reboot
   ```

The VM can't use your graphics card, so it'll feel slower than the real thing. That's expected.

## The look

New accounts start with PeanutOS Shell. An account that already exists catches up the next time you log in after an update:
the colors, icons, font, cursor and wallpaper switch over, and the taskbar is rebuilt the first time.
(`/usr/libexec/peanutos-apply-look` does this; it runs once per look version.)

To put it back later, open **System Settings → Colors & Themes → Global Theme**, pick **PeanutOS Shell** and apply it with the desktop layout included.
Or run:

```bash
plasma-apply-lookandfeel --apply org.peanutos.shell.desktop --resetLayout
```

## Peanut, the assistant

Open Peanut with **Meta+C**, the Copilot key, the peanut on the taskbar, or **Peanut** in the start menu.
Chat with it like the Claude app, and it can also do things on the PC: run commands, change files, look at
the screen, open apps, and check for and install PeanutOS updates.

The first time, Peanut walks you through two steps: installing Claude Code (Anthropic's official agent,
downloaded from Anthropic into your home folder, where it keeps itself updated) and signing in with your
Claude account (Pro or Max).

Pick how much Peanut may do at the top of its window:

| Mode | What Peanut does |
|---|---|
| Look | Looks around and explains, never changes anything |
| Ask | Asks before running commands or changing files (Allow / Always allow in this chat / Don't allow) |
| Auto | Works on its own; Claude Code's safety checks block risky actions |

Under the message box, pick the model and the effort:

- **Model**: Default (Claude Code's pick for your plan), an exact version (Opus 5.5, 5, 4.8, 4.7, 4.6; Sonnet 5.5,
  5, 4.6; Haiku 5.5, 4.5; Fable 5.2, 5.1, 5), *Opus plans, Sonnet does* (Opus in Look mode, Sonnet once it gets
  to work), or **Another model…** to type any model name, like `claude-opus-5-5`. A change applies from the
  next message, also in a chat you already started. Fable can be billed to usage credits depending on your plan,
  so Peanut asks before switching to it. If Claude Code answers with a different model than you picked (say the
  model isn't on your plan), Peanut tells you.
- **Effort**: Auto (the model's own default) or Low, Medium, High, Extra high, Max. Models that don't take a
  level gray out (Haiku 4.5 takes none; Opus 4.6 and Sonnet 4.6 have no Extra high).

The list lives in `MODEL_CHOICES` in `peanut_core.py`; it follows Claude Code's
[model configuration page](https://code.claude.com/docs/en/model-config).

Like the Claude app, Peanut can also:

- **Take attachments**: the paperclip, dragging files onto the window, or pasting a picture. Pictures go to Claude
  directly; other files by their path (dropped or pasted files are saved under `~/.local/share/peanut/attachments`).
- **Show things in the chat**: screenshots and pictures appear inline, and what Peanut makes (web pages, little apps,
  charts, SVG drawings, Markdown documents) opens in a preview panel next to the chat. Pages there run in a sandbox
  that can't reach Peanut or open windows.
- **Click and type**: Peanut can use the mouse and keyboard (click, drag, scroll, type, press keys) through
  KDE's own remote control permission, the way remote-desktop apps do. The first time, KDE asks you to allow
  it (share all screens); KDE shows while it's on, and Peanut lets go after 10 minutes without using it. In
  Ask mode every action asks first (or **Always allow in this chat**); in Look mode it's off.
- **Follow you to your phone**: **On your phone** at the top opens the chat in Claude Code with
  [Remote Control](https://code.claude.com/docs/en/remote-control) in a terminal window. Then pick it up in the
  Claude app (Code tab) or at claude.ai/code, where **Share** also makes a link for other people. The work
  still runs on the PC; close that window to continue in Peanut.

Peanut runs Claude Code with your own sign-in, on your own PC. That's fine for you, but if you ever share
PeanutOS with other people, Anthropic's rules say apps built on Claude Code should use API keys unless
Anthropic approves otherwise.

## Roblox and Roblox Studio

Roblox has no Linux version, so PeanutOS installs two unofficial apps by [VinegarHQ](https://vinegarhq.org)
from Flathub, for everyone on the PC, the first time it starts with internet (`peanutos-flatpaks.service`):

| App | What it is |
|---|---|
| **Vinegar** = Roblox Studio | Installs Studio and its own Wine the first time you open it, keeps Studio updated, and opens Studio from the **Edit** buttons on roblox.com and from `.rbxl` files |
| **Sober** = Roblox | Runs Roblox's Android app natively; the **Play** buttons on roblox.com open it |

Both get pinned to the taskbar next to Steam once they're installed. If you remove one, PeanutOS leaves it removed.
The list is `system_files/usr/share/peanutos/flatpaks`; check on the download with `systemctl status peanutos-flatpaks`.

**Peanut inside Roblox Studio:** while Studio is open, Peanut connects to Studio's built-in MCP server, so it can read
and edit scripts, explore your place, run Luau, playtest, insert Creator Store assets and more. Turn it on once in
Studio: **Assistant → … → Manage MCP Servers → Enable Studio as MCP server**. Peanut doesn't ask before looking
(reading scripts, the output, the viewport); it asks before changing things. For Claude Code in a terminal:

```bash
claude mcp add --transport stdio Roblox_Studio -- /usr/bin/peanutos-roblox-studio-mcp
```

`peanutos-roblox-studio-mcp` does on PeanutOS what Studio's `mcp.bat` does on Windows: it starts Studio's
`StudioMCP.exe` with Vinegar's Wine. The Hyper-V test VM has no graphics card, so try Studio on the real PC.

## The Claude app

**Claude** in the start menu installs Anthropic's official Claude app (chat, projects, Cowork and Claude Code).
Its Linux version is a beta made for Ubuntu and Debian, so on PeanutOS it's unofficial: `peanutos-claude-app`
downloads Anthropic's own package, checks Anthropic's signature and checksums, and unpacks it into your home
folder. It checks for a new version once a day.

Cowork runs its tasks in a small virtual machine, so it needs hardware virtualization and your account in the
`kvm` group (the installer offers to add it). It won't work inside the Hyper-V test VM unless nested
virtualization is turned on.

## Updates and undoing them

- Updates download in the background and apply the next time you restart.
- If an update breaks something, restart and pick the previous entry in the boot menu, or run `sudo bootc rollback`.
- Don't use Bazzite's rollback helper (`brh`): it switches you back to plain Bazzite.

## Signing (one-time setup)

Signing proves an update really came from this repository. Until it's set up, the builds still work but skip signing.

1. Download `cosign-windows-amd64.exe` from the [cosign releases page](https://github.com/sigstore/cosign/releases).
2. In PowerShell, in the folder you downloaded it to, run:

   ```powershell
   .\cosign-windows-amd64.exe generate-key-pair
   ```

   Press Enter twice when it asks for a password, so the password stays empty. This makes `cosign.key` (private) and `cosign.pub` (public).
3. On GitHub, open this repository's **Settings → Secrets and variables → Actions → New repository secret**.
   Name it `SIGNING_SECRET` and paste in the whole contents of `cosign.key`.
4. Add `cosign.pub` to the root of this repository.

Keep `cosign.key` somewhere safe, and never commit it.

## What's where

| Path | What it is |
|---|---|
| `build_files/` | The build steps, run in order: packages, branding, look, assistant, apps, boot image |
| `system_files/` | Files copied straight into PeanutOS (logos, theme, settings) |
| `system_files/usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/` | The PeanutOS Shell look: defaults, taskbar layout, splash screen |
| `system_files/usr/share/color-schemes/PeanutShell.colors` | The PeanutOS Shell colors |
| `system_files/usr/share/icons/PeanutOS-Cursors/` | The cursors (built by `branding/make_cursors.py`) |
| `system_files/usr/share/peanutos/logout/` | The log-out popup (installed over KDE's by `build_files/30-look.sh`) |
| `system_files/usr/share/plymouth/themes/peanutos/` | The boot screen |
| `system_files/usr/share/konsole/` | Terminal colors and profile |
| `system_files/usr/share/peanutos/peanut/` | Peanut: window (`peanut.py`), engine (`peanut_core.py`), PeanutOS tools for Claude (`peanut_mcp.py`), mouse and keyboard (`peanut_computer.py`), interface (`ui/`) |
| `system_files/usr/bin/peanutos-claude-app` | Installs and updates the official Claude app |
| `system_files/usr/share/peanutos/flatpaks` | Apps installed from Flathub at startup (Roblox, Roblox Studio) by `usr/libexec/peanutos-flatpaks` |
| `system_files/usr/libexec/peanutos-pin-apps` | Pins Roblox Studio and Roblox to each taskbar once they're installed |
| `system_files/usr/bin/peanutos-roblox-studio-mcp` | Roblox Studio's MCP server (through Vinegar's Wine) for Peanut and Claude Code |
| `tests/peanut/` | Peanut tests with a fake Claude Code: `test_engine.py`, `test_computer.py` (pretend KDE remote control), and `ui_check.py` (headless Chrome) |
| `tests/apps/` | Tests for the app scripts above, with stand-ins for `flatpak` and the desktop |
| `branding/` | Logo source drawings, plus the scripts that turn them into icons (`make_logo_assets.py`) and the wallpaper, previews and terminal logo (`make_shell_assets.py`) |
| `.github/workflows/build.yml` | The daily build of both versions |
| `.github/workflows/build-disk.yml` | Optional: builds a PeanutOS installer ISO when you run it by hand |

To regenerate the icons after changing the logo:

```bash
python3 branding/make_logo_assets.py branding/peanutos-logo-color-source.png branding/peanutos-logo-mono-source.png . /tmp/peanut-preview
```

And the wallpapers, theme previews, boot screen images and terminal logo:

```bash
python3 branding/make_shell_assets.py .
```

And the cursors, from a copy of [Bibata](https://github.com/ful1e5/Bibata_Cursor):

```bash
git clone --depth 1 https://github.com/ful1e5/Bibata_Cursor /tmp/bibata
python3 branding/make_cursors.py /tmp/bibata system_files/usr/share/icons/PeanutOS-Cursors /tmp/cursor-preview.png
```

(Needs Python with Pillow, NumPy and OpenCV, plus `rsvg-convert` for the icons.)

## Plan

1. Base and branding (done)
2. Apps: Roblox Studio and the Roblox player (done), then Discord, Spotify, Blender, Godot, LMMS, Prism Launcher, an IDE
3. An original look: theme, taskbar, wallpaper, cursors, boot, login, lock and log-out screens (done), then sounds
4. Peanut, the PeanutOS assistant, powered by Claude (first version done)
5. Trial on the real PC, then replace Windows

## Credits

Built from Universal Blue's [image-template](https://github.com/ublue-os/image-template) (Apache-2.0) on top of [Bazzite](https://github.com/ublue-os/bazzite).
Icons by the [Papirus](https://github.com/PapirusDevelopmentTeam/papirus-icon-theme) project (GPL-3.0), installed from Fedora's packages.
[DM Sans](https://github.com/googlefonts/dm-fonts) font by the DM Sans Project Authors (SIL Open Font License 1.1).
Cursors drawn by Abdulkaiz Khatri for [Bibata](https://github.com/ful1e5/Bibata_Cursor) (GPL-3.0), recolored for PeanutOS.
Peanut's window uses [marked](https://github.com/markedjs/marked) (MIT) and [DOMPurify](https://github.com/cure53/DOMPurify) (Apache-2.0 or MPL-2.0).
The splash screen, color scheme and log-out popup are built on KDE Plasma's Breeze versions (GPL-2.0-or-later).
