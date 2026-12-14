#!/usr/bin/env bash
set -euo pipefail

root=/sys/kernel/config/usb_gadget
gadget_name=${HWAC_GADGET:-hwac_mouse}
case $gadget_name in
    hwac_mouse|hwac_custom) ;;
    *) printf 'Unknown HWAC gadget: %s\n' "$gadget_name" >&2; exit 2 ;;
esac
gadget=$root/$gadget_name
function_path=$gadget/functions/hid.usb0

mouse_descriptor() {
    local profile=$1
    # Mouse application and pointer collection.
    printf '%b' '\x05\x01\x09\x02\xa1\x01\x09\x01\xa1\x00'
    # Add one usage per button and pad the standard report to a full byte.
    printf '%b' '\x05\x09\x09\x01\x09\x02\x09\x03\x09\x04\x09\x05'
    if [[ "$profile" == extended ]]; then
        printf '%b' '\x09\x06\x09\x07\x09\x08\x95\x08'
    else
        printf '%b' '\x95\x05'
    fi
    printf '%b' '\x15\x00\x25\x01\x75\x01\x81\x02'
    if [[ "$profile" == standard ]]; then
        printf '%b' '\x95\x01\x75\x03\x81\x03'
    fi
    # X/Y and vertical wheel have separate Input items.
    printf '%b' '\x05\x01\x09\x30\x09\x31\x15\x81\x25\x7f\x75\x08\x95\x02\x81\x06'
    printf '%b' '\x09\x38\x95\x01\x81\x06'
    if [[ "$profile" == extended ]]; then
        printf '%b' '\x05\x0c\x0a\x38\x02\x95\x01\x81\x06'
    fi
    printf '%b' '\xc0\xc0'
}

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
if [[ ${1:-} == descriptor && $# == 2 && ( $2 == standard || $2 == extended ) ]]; then
    mouse_descriptor "$2"
    exit
fi
if [[ ${1:-} != start || $# -lt 3 || $# -gt 4 || ! $2 =~ ^0x[0-9a-fA-F]{4}$ || ! $3 =~ ^0x[0-9a-fA-F]{4}$ || ( $# == 4 && $4 != --extended ) ]]; then
    echo "Usage: sudo bash gadget.sh start 0xVID 0xPID [--extended] | sudo bash gadget.sh stop" >&2
    exit 2
fi
profile=standard
revision=0x0101
report_size=4
if [[ ${4:-} == --extended ]]; then
    profile=extended
    revision=0x0102
    report_size=5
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
printf '%s\n' "$revision" > "$gadget/bcdDevice"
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
printf '%s\n' "$report_size" > "$function_path/report_length"
if [[ -e "$function_path/no_out_endpoint" ]]; then
    printf '1\n' > "$function_path/no_out_endpoint"
fi
# ConfigFS takes the descriptor in one write. Capture the raw bytes in a
# regular file first so neither shell string handling nor split writes alter it.
descriptor_file=$(mktemp)
trap 'rm -f "$descriptor_file"' EXIT
mouse_descriptor "$profile" > "$descriptor_file"
cat "$descriptor_file" > "$function_path/report_desc"
cmp "$descriptor_file" "$function_path/report_desc"
ln -s "$function_path" "$gadget/configs/c.1"
printf '%s\n' "${controllers[0]}" > "$gadget/UDC"
printf 'HWAC USB Mouse bound. HID gadget devices:\n'
ls -1 /dev/hidg*
trap - ERR
