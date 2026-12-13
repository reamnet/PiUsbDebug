#!/usr/bin/env bash
set -euo pipefail

root=/sys/kernel/config/usb_gadget
gadget=$root/hwac_mouse
function_path=$gadget/functions/hid.usb0

stop() {
    [[ -d "$gadget" ]] || return 0
    if [[ -n $(cat "$gadget/UDC") ]]; then printf '\n' > "$gadget/UDC"; fi
    rm -f "$gadget/configs/c.1/hid.usb0"
    for directory in configs/c.1/strings/0x409 configs/c.1 functions/hid.usb0 strings/0x409; do
        if [[ -d "$gadget/$directory" ]]; then rmdir "$gadget/$directory"; fi
    done
    rmdir "$gadget"
}

if [[ ${1:-} == stop && $# == 1 ]]; then stop; exit; fi
if [[ ${1:-} != start || $# != 3 || ! $2 =~ ^0x[0-9a-fA-F]{4}$ || ! $3 =~ ^0x[0-9a-fA-F]{4}$ ]]; then
    echo "Usage: sudo bash gadget.sh start 0xVID 0xPID | sudo bash gadget.sh stop" >&2
    exit 2
fi
modprobe libcomposite
if ! mountpoint -q /sys/kernel/config; then mount -t configfs none /sys/kernel/config; fi
if [[ -d "$gadget" ]]; then
    echo 'The HWAC gadget already exists. Stop it before creating a new one.' >&2
    exit 1
fi
mapfile -t controllers < <(ls -1 /sys/class/udc)
if (( ${#controllers[@]} != 1 )); then
    echo 'Expected one USB device controller. Enable dwc2 in peripheral mode and check /sys/class/udc.' >&2
    exit 1
fi
mkdir "$gadget"
trap 'stop' ERR
printf '%s\n' "$2" > "$gadget/idVendor"
printf '%s\n' "$3" > "$gadget/idProduct"
mkdir -p "$gadget/strings/0x409" "$gadget/configs/c.1/strings/0x409" "$function_path"
printf '%s\n' 'HWAC' > "$gadget/strings/0x409/manufacturer"
printf '%s\n' 'HWAC USB Mouse' > "$gadget/strings/0x409/product"
# Give the bridge its own persistent USB serial.
install -d -m 700 /var/lib/hwac-pi
serial_path=/var/lib/hwac-pi/usb-serial
if [[ ! -s "$serial_path" ]]; then
    (umask 077; od -An -N8 -tx1 /dev/urandom | tr -d ' \n' > "$serial_path")
fi
cat "$serial_path" > "$gadget/strings/0x409/serialnumber"
printf '%s\n' 'Mouse' > "$gadget/configs/c.1/strings/0x409/configuration"
printf '0\n' > "$function_path/subclass"
printf '0\n' > "$function_path/protocol"
printf '5\n' > "$function_path/report_length"
# Eight buttons, signed relative X/Y, vertical wheel and horizontal AC Pan.
printf '%b' '\x05\x01\x09\x02\xa1\x01\x09\x01\xa1\x00\x05\x09\x19\x01\x29\x08\x15\x00\x25\x01\x75\x01\x95\x08\x81\x02\x05\x01\x09\x30\x09\x31\x09\x38\x15\x81\x25\x7f\x75\x08\x95\x03\x81\x06\x05\x0c\x0a\x38\x02\x95\x01\x81\x06\xc0\xc0' > "$function_path/report_desc"
ln -s "$function_path" "$gadget/configs/c.1"
printf '%s\n' "${controllers[0]}" > "$gadget/UDC"
trap - ERR
printf 'HWAC USB Mouse bound. HID gadget devices:\n'
ls -1 /dev/hidg*
