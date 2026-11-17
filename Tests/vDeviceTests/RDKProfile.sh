#!/bin/sh
set -e

DEVICE_PROPS="/etc/device.properties"
PROFILE="$1"

# Validate argument
case "$PROFILE" in
    TV|STB)
        ;;
    *)
        echo "Usage: $0 {TV|STB}"
        exit 1
        ;;
esac

if [ -f "$DEVICE_PROPS" ]; then
    if grep -q '^RDK_PROFILE=' "$DEVICE_PROPS"; then
        sed -i "s/^RDK_PROFILE=.*/RDK_PROFILE=${PROFILE}/" "$DEVICE_PROPS"
    else
        printf '\nRDK_PROFILE=%s\n' "$PROFILE" >> "$DEVICE_PROPS"
    fi
else
    printf 'RDK_PROFILE=%s\n' "$PROFILE" > "$DEVICE_PROPS"
fi

echo "RDK_PROFILE set to ${PROFILE}"
