#!/usr/bin/env python3
"""Tests for the Roblox app scripts, with stand-ins for flatpak, gdbus and pgrep.

Run: python3 tests/apps/test_roblox_apps.py   (needs bash and node)
"""

import json
import os
import shutil
import subprocess
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FLATPAKS = os.path.join(REPO, "system_files/usr/libexec/peanutos-flatpaks")
PIN = os.path.join(REPO, "system_files/usr/libexec/peanutos-pin-apps")
STUDIO_MCP = os.path.join(REPO, "system_files/usr/bin/peanutos-roblox-studio-mcp")
LIST = os.path.join(REPO, "system_files/usr/share/peanutos/flatpaks")


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def fake_bin(root):
    """flatpak, gdbus and pgrep that log what they're asked to do."""
    bin_dir = os.path.join(root, "bin")
    write(os.path.join(bin_dir, "flatpak"), """#!/bin/bash
echo "$*" >> "$FAKE_LOG"
case "$1" in
  info) [[ " $FAKE_SYSTEM_APPS " == *" ${@: -1} "* ]] ;;
  install) [[ " $FAKE_FAIL " != *" ${@: -1} "* ]] ;;
  run|enter) printf '%s\\n' "$@" ;;
  ps) [[ -n "$FAKE_VINEGAR_INSTANCE" ]] && printf '%s\\t%s\\n' "$FAKE_VINEGAR_INSTANCE" org.vinegarhq.Vinegar ;;
  *) exit 0 ;;
esac
""", 0o755)
    write(os.path.join(bin_dir, "gdbus"), """#!/bin/bash
echo "$*" >> "$FAKE_LOG"
if [[ "$*" == *NameHasOwner* ]]; then echo "(true,)"; exit 0; fi
if [[ "$*" == *evaluateScript* ]]; then printf '%s' "${@: -1}" > "$FAKE_SCRIPT"; echo "('',)"; fi
""", 0o755)
    write(os.path.join(bin_dir, "pgrep"), "#!/bin/bash\nexit 1\n", 0o755)
    return bin_dir


def run(script, env, check=True):
    proc = subprocess.run(["bash", script], env=env, capture_output=True, text=True, timeout=60)
    if check and proc.returncode != 0:
        raise AssertionError(f"{os.path.basename(script)} exited {proc.returncode}: {proc.stderr}")
    return proc


def test_flatpaks(root, env):
    state = os.path.join(root, "state")
    homes = os.path.join(root, "homes")
    log = env["FAKE_LOG"]
    env = dict(env, PEANUTOS_FLATPAK_LIST=LIST, PEANUTOS_STATE_DIR=state, PEANUTOS_HOMES=homes,
               FAKE_SYSTEM_APPS="", FAKE_FAIL="org.vinegarhq.Vinegar")
    os.makedirs(homes)

    # No internet for Vinegar yet: Sober goes in, Vinegar waits, the service is told to retry.
    proc = run(FLATPAKS, env, check=False)
    assert proc.returncode == 1, proc
    done = open(os.path.join(state, "flatpaks-done")).read().split()
    assert done == ["org.vinegarhq.Sober"], done
    installs = [l for l in open(log).read().splitlines() if l.startswith("install")]
    assert installs == ["install --system --noninteractive --assumeyes flathub org.vinegarhq.Sober",
                        "install --system --noninteractive --assumeyes flathub org.vinegarhq.Vinegar"], installs

    # Next try works; after that there's nothing left to do.
    env["FAKE_FAIL"] = ""
    open(log, "w").close()
    run(FLATPAKS, env)
    assert open(os.path.join(state, "flatpaks-done")).read().split() == ["org.vinegarhq.Sober", "org.vinegarhq.Vinegar"]
    assert [l for l in open(log).read().splitlines() if l.startswith("install")] == [
        "install --system --noninteractive --assumeyes flathub org.vinegarhq.Vinegar"]
    open(log, "w").close()
    proc = run(FLATPAKS, env)
    assert "nothing to install" in proc.stdout and not open(log).read().strip(), open(log).read()
    print("ok  flatpaks: installs once, retries after a failure, then leaves them alone")

    # Someone already installed it for themselves: don't add a second copy.
    shutil.rmtree(state)
    os.makedirs(os.path.join(homes, "sam/.local/share/flatpak/app/org.vinegarhq.Sober"))
    open(log, "w").close()
    run(FLATPAKS, dict(env, FAKE_SYSTEM_APPS="org.vinegarhq.Vinegar"))
    assert not [l for l in open(log).read().splitlines() if l.startswith("install")], open(log).read()
    assert sorted(open(os.path.join(state, "flatpaks-done")).read().split()) == ["org.vinegarhq.Sober", "org.vinegarhq.Vinegar"]
    print("ok  flatpaks: skips apps someone already has")


def run_pin_script(js, launchers):
    """Run the taskbar script against one pretend taskbar; return its launchers afterwards."""
    harness = """
const state = {launchers: %s, reloaded: false};
const widget = {
  type: "org.kde.plasma.icontasks", currentConfigGroup: [],
  readConfig(key, fallback) { return key === "launchers" ? state.launchers : fallback; },
  writeConfig(key, value) { state.launchers = value; },
  reloadConfig() { state.reloaded = true; },
};
const other = {type: "org.kde.plasma.kickoff", readConfig() { throw new Error("not a taskbar"); }};
function panels() { return [{widgets() { return [other, widget]; }}]; }
%s
console.log(JSON.stringify(state));
""" % (json.dumps(launchers), js)
    out = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_pins(root, env):
    home = os.path.join(root, "pinhome")
    apps = os.path.join(root, "exports")
    script = os.path.join(root, "pin.js")
    done = os.path.join(root, "done-list")
    for app in ("org.vinegarhq.Vinegar", "org.vinegarhq.Sober"):
        write(os.path.join(apps, app + ".desktop"), "[Desktop Entry]\nType=Application\nName=x\n")
    env = dict(env, HOME=home, XDG_CURRENT_DESKTOP="KDE", XDG_STATE_HOME=os.path.join(home, ".local/state"),
               XDG_DATA_HOME=os.path.join(home, ".local/share"), PEANUTOS_SYSTEM_APPS=apps,
               PEANUTOS_FLATPAKS_DONE=done, PEANUTOS_PIN_WAIT_ROUNDS="1", PEANUTOS_PIN_WAIT_SECONDS="0",
               FAKE_SCRIPT=script)
    run(PIN, env)
    stamp = os.path.join(home, ".local/state/peanutos/roblox-pins-v1")
    assert os.path.exists(stamp) and os.path.exists(script)
    js = open(script).read()

    studio, player = "applications:org.vinegarhq.Vinegar.desktop", "applications:org.vinegarhq.Sober.desktop"
    base = ["applications:org.peanutos.Peanut.desktop", "applications:org.kde.dolphin.desktop",
            "applications:steam.desktop", "applications:org.kde.konsole.desktop"]
    got = run_pin_script(js, base)
    assert got["launchers"] == base[:3] + [studio, player] + base[3:] and got["reloaded"], got
    got = run_pin_script(js, ",".join(base))
    assert got["launchers"] == base[:3] + [studio, player] + base[3:], got
    got = run_pin_script(js, ["applications:org.kde.dolphin.desktop"])
    assert got["launchers"] == ["applications:org.kde.dolphin.desktop", studio, player], got
    got = run_pin_script(js, base[:3] + [studio, player])
    assert got["launchers"] == base[:3] + [studio, player] and not got["reloaded"], got
    print("ok  pins: Studio and Roblox go right after Steam, once")

    # Second login: already done, nothing happens.
    os.remove(script)
    run(PIN, env)
    assert not os.path.exists(script)

    # Only Studio installed so far, and Sober not handled yet: pin Studio, try Sober again next login.
    shutil.rmtree(os.path.join(home, ".local/state"))
    os.remove(os.path.join(apps, "org.vinegarhq.Sober.desktop"))
    run(PIN, env)
    assert "org.vinegarhq.Vinegar" in open(script).read() and "Sober" not in open(script).read()
    assert not os.path.exists(stamp), "should try again for Roblox at the next login"
    write(done, "org.vinegarhq.Sober\norg.vinegarhq.Vinegar\n")
    run(PIN, env)
    assert os.path.exists(stamp), "Sober was handled (and removed): done for good"
    print("ok  pins: waits for apps still downloading, respects removed ones")


def test_studio_mcp(root, env):
    data = os.path.join(root, "vinegar")
    versions = os.path.join(data, "versions")
    wine, prefix = os.path.join(data, "kombucha/bin/wine"), os.path.join(data, "prefixes/studio")
    env = dict(env, PEANUTOS_VINEGAR_DATA=data)
    proc = run(STUDIO_MCP, env, check=False)
    assert proc.returncode == 1 and "Open Vinegar once" in proc.stderr, proc
    old = os.path.join(versions, "version-aaa/StudioMCP.exe")
    new = os.path.join(versions, "version-bbb/StudioMCP.exe")
    write(new, "new")
    write(old, "old")
    os.utime(old, (1_000_000_000, 1_000_000_000))
    proc = run(STUDIO_MCP, env)
    assert proc.stdout.splitlines() == ["run", f"--command={wine}", f"--env=WINEPREFIX={prefix}", "--env=WINEDEBUG=-all",
                                        "org.vinegarhq.Vinegar", new], proc.stdout
    # With Vinegar open, join its sandbox: never pass arguments to Vinegar itself, or it opens another Studio.
    proc = run(STUDIO_MCP, dict(env, FAKE_VINEGAR_INSTANCE="12345"))
    assert proc.stdout.splitlines() == ["enter", "12345", "env", f"WINEPREFIX={prefix}", "WINEDEBUG=-all", wine, new], proc.stdout
    print("ok  studio mcp: runs the newest StudioMCP.exe with Vinegar's Wine, without opening Studio")


def main():
    root = tempfile.mkdtemp(prefix="peanutos-apps-")
    try:
        env = dict(os.environ, PATH=fake_bin(root) + ":" + os.environ["PATH"], FAKE_LOG=os.path.join(root, "log"))
        open(env["FAKE_LOG"], "w").close()
        test_flatpaks(root, env)
        test_pins(root, env)
        test_studio_mcp(root, env)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("all app script tests passed")


if __name__ == "__main__":
    main()
