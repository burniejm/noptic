#!/usr/bin/env bash
# Set up a Raspberry Pi (Raspberry Pi OS, Bookworm or later) to run the NOPTIC handheld.
#   sudo ./deploy/install.sh            install packages, USB permissions and the service
#   sudo ./deploy/install.sh --enable   ...and start the viewer at every boot
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run with sudo" >&2; exit 1; }
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
USER_NAME="${SUDO_USER:?run via sudo from the user account that will own the viewer}"
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"

echo "==> packages (from apt: these builds include KMS/DRM display and touch support)"
apt-get update
apt-get install -y libusb-1.0-0 python3-usb python3-numpy python3-opencv python3-pygame

echo "==> USB permissions for 0403:7de0"
install -m 0644 "$REPO/deploy/99-noptic.rules" /etc/udev/rules.d/99-noptic.rules
udevadm control --reload-rules
udevadm trigger --subsystem-match=usb
usermod -aG plugdev,video,render,input "$USER_NAME"

echo "==> systemd service"
sed -e "s|@USER@|$USER_NAME|g" -e "s|@HOME@|$USER_HOME|g" -e "s|@REPO@|$REPO|g" \
    "$REPO/deploy/noptic.service" > /etc/systemd/system/noptic.service
systemctl daemon-reload

if [[ "${1:-}" == "--enable" ]]; then
    systemctl enable --now noptic.service
    echo "noptic.service enabled and started"
else
    echo "service installed but not enabled; enable with: sudo systemctl enable --now noptic"
fi

cat <<MSG

Next steps:
  1. Log out and back in (or reboot) so the new group membership applies.
  2. Headless check with the ECU attached:  cd $REPO && python3 -m tools.probe --seconds 10
  3. Try the UI on the screen:              SDL_VIDEODRIVER=kmsdrm python3 -m noptic.handheld --fullscreen
The kmsdrm display needs the screen free: use Raspberry Pi OS Lite, or boot to the console
(raspi-config > System > Boot) rather than the desktop.
MSG
