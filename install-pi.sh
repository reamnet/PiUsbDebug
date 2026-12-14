#!/usr/bin/env bash
set -euo pipefail

repo=https://github.com/reamnet/PiUsbDebug.git
checkout=/root/PiUsbDebug
config_dir=/root/.config/hwac-pi
unit=hwac-native.service
unit_file=/etc/systemd/system/$unit

fail() {
    printf 'PiUsbDebug: %s\n' "$*" >&2
    exit 1
}

reboot_after_install=false
case ${1:-} in
    '') ;;
    --reboot) reboot_after_install=true ;;
    -h|--help)
        printf '%s\n' 'Usage: sudo bash install-pi.sh [--reboot]' \
            'Install or update the native Logitech bridge and enable startup on boot.' \
            'Use --reboot to reboot automatically if the USB device controller is unavailable.'
        exit 0
        ;;
    *) fail "Unknown option: $1" ;;
esac
(( $# <= 1 )) || fail 'Pass at most one option.'
(( EUID == 0 )) || fail 'Run this installer as root with sudo.'
[[ -d /run/systemd/system ]] || fail 'This installer needs a running systemd system.'
command -v apt-get >/dev/null || fail 'This installer uses Raspberry Pi OS or another Debian-based system with APT.'

exec 9>/run/lock/piusbdebug-install.lock
flock -n 9 || fail 'Another PiUsbDebug installer is running.'

model=''
if [[ -r /proc/device-tree/model ]]; then
    model=$(tr -d '\000' </proc/device-tree/model)
fi
controller_ready=false
if compgen -G '/sys/class/udc/*' >/dev/null; then
    controller_ready=true
fi

boot_config=''
if [[ $model == 'Raspberry Pi 4 Model B'* ]]; then
    for candidate in /boot/firmware/config.txt /boot/config.txt; do
        if [[ -f $candidate ]]; then
            boot_config=$candidate
            break
        fi
    done
    [[ -n $boot_config || $controller_ready == true ]] || fail 'Could not find the Raspberry Pi boot configuration.'
elif [[ $controller_ready == false ]]; then
    fail 'No USB device controller is available. This installer configures it on a Raspberry Pi 4 Model B. On other boards, enable USB peripheral mode first.'
fi

missing_packages=()
for package in ca-certificates git python3 python3-evdev libusb-1.0-0 kmod mount util-linux; do
    if [[ $(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) != installed ]]; then
        missing_packages+=("$package")
    fi
done
if (( ${#missing_packages[@]} )); then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing_packages[@]}"
fi
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || fail 'Python 3.10 or later is required.'

if [[ -e $checkout || -L $checkout ]]; then
    [[ -d $checkout/.git && ! -L $checkout ]] || fail "$checkout already exists and is not a PiUsbDebug checkout. Move it aside before installing."
    remote=$(git -C "$checkout" remote get-url origin) || fail 'The checkout has no origin remote.'
    case $remote in
        "$repo"|https://github.com/reamnet/PiUsbDebug|git@github.com:reamnet/PiUsbDebug.git) ;;
        *) fail "The existing checkout points to a different repository: $remote" ;;
    esac
    [[ $(git -C "$checkout" branch --show-current) == main ]] || fail 'Switch the PiUsbDebug checkout to main before updating.'
    worktree_status=$(git -C "$checkout" status --porcelain)
    [[ -z $worktree_status ]] || fail 'The PiUsbDebug checkout has local changes. Save them before updating.'
    git -C "$checkout" fetch "$repo" refs/heads/main
    git -C "$checkout" merge-base --is-ancestor HEAD FETCH_HEAD || fail 'The local checkout has commits outside GitHub main. They have been preserved.'
    git -C "$checkout" merge --ff-only FETCH_HEAD
else
    git clone --single-branch --branch main "$repo" "$checkout"
fi

if ! systemctl is-active --quiet "$unit"; then
    for gadget in hwac_mouse hwac_native hwac_custom; do
        udc=/sys/kernel/config/usb_gadget/$gadget/UDC
        if [[ -r $udc && -n $(<"$udc") ]]; then
            fail 'Stop the manual PiUsbDebug relay and release its USB gadget before running the installer.'
        fi
    done
fi

if [[ ! -d $config_dir ]]; then
    install -d -m 0700 "$config_dir"
fi
if [[ -n ${SUDO_USER:-} && $SUDO_USER != root ]]; then
    user_home=$(getent passwd "$SUDO_USER" | cut -d: -f6) || user_home=''
    if [[ $user_home == /* ]]; then
        for file in settings.json settings.native-repeat.json web-password; do
            source_file=$user_home/.config/hwac-pi/$file
            if [[ -f $source_file && ! -L $source_file && ! -e $config_dir/$file && ! -L $config_dir/$file ]]; then
                install -m 0600 "$source_file" "$config_dir/$file"
                printf 'Copied saved %s to the service profile.\n' "$file"
            fi
        done
    fi
fi

cd "$checkout"
/usr/bin/python3 - "$config_dir" <<'PY'
from pathlib import Path
import sys

from pi_bridge.native_repeat import lan_password

lan_password(Path(sys.argv[1]) / "web-password")
PY

if [[ -n $boot_config ]]; then
    /usr/bin/python3 - "$boot_config" <<'PY'
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import NamedTemporaryFile

path = Path(sys.argv[1]).resolve(strict=True)
original = path.read_text()
lines = original.splitlines(keepends=True)
active = True
overlay = otg = None
for index, line in enumerate(lines):
    directive = line.partition("#")[0].strip()
    if directive.startswith("[") and directive.endswith("]"):
        active = directive in ("[all]", "[pi4]")
    elif active and re.match(r"dtoverlay\s*=\s*dwc2\s*(?:,|$)", directive):
        overlay = index
    elif active and re.match(r"otg_mode\s*=", directive):
        otg = index

if overlay is None:
    lines.append("\n[all]\n# PiUsbDebug USB peripheral mode\ndtoverlay=dwc2,dr_mode=peripheral\n")
else:
    directive, separator, comment = lines[overlay].rstrip("\n").partition("#")
    overlay_name, *parameters = map(str.strip, directive.split(","))
    current_modes = [item for item in parameters if item.split("=", 1)[0].strip() == "dr_mode"]
    if current_modes != ["dr_mode=peripheral"]:
        parameters = [item for item in parameters if item and item not in current_modes]
        lines[overlay] = ",".join((overlay_name, *parameters, "dr_mode=peripheral")) + (
            f" {separator}{comment}" if separator else ""
        ) + "\n"
if otg is not None and re.match(r"\s*otg_mode\s*=\s*1\b", lines[otg]):
    lines[otg] = re.sub(r"^(\s*otg_mode\s*=\s*)1\b", r"\g<1>0", lines[otg])

updated = "".join(lines)
if updated != original:
    backup = path.with_name(path.name + ".pre-piusbdebug")
    if not backup.exists():
        shutil.copyfile(path, backup)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temporary:
        try:
            pending = Path(temporary.name)
            temporary.write(updated)
            temporary.flush()
            os.fsync(temporary.fileno())
            shutil.copymode(path, pending)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    print(f"Configured USB peripheral mode in {path}. Original backup: {backup}")
PY
fi

if [[ ! -e $unit_file && ! -L $unit_file ]]; then
    install -m 0644 "pi_bridge/$unit" "$unit_file"
elif ! cmp -s "pi_bridge/$unit" "$unit_file"; then
    printf 'Keeping the existing %s and its service settings.\n' "$unit_file"
fi
systemctl daemon-reload
systemctl enable "$unit"

if [[ $controller_ready == true ]]; then
    systemctl restart "$unit"
    printf 'Boot service enabled and start requested. Check it with: systemctl status %s\n' "$unit"
else
    printf 'Boot service enabled. Reboot the Pi once to activate USB peripheral mode.\n'
fi

printf '%s\n' 'Connect the C547 receiver to USB-A and the Pi USB-C data connection to the desktop.'
if cmp -s "pi_bridge/$unit" "$unit_file"; then
    addresses=$(hostname -I 2>/dev/null || true)
    read -r -a addresses <<<"$addresses"
    for address in "${addresses[@]}"; do
        if [[ $address =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
            printf 'Dashboard address: http://%s:8765\n' "$address"
        fi
    done
    printf 'Open http://<pi-ip>:8765 and sign in as hwac.\n'
else
    printf 'Use the dashboard address configured in your existing systemd unit.\n'
fi
printf 'Read the dashboard password with: sudo cat %s/web-password\n' "$config_dir"
if [[ $controller_ready == false && $reboot_after_install == true ]]; then
    systemctl reboot
fi
