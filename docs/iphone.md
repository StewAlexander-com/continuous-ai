# Open Aida on an iPhone

Aida runs on your Mac. The phone uses a stable address inside your Tailscale network, so a change to the Mac browser’s temporary address won’t break the Home Screen icon. The Mac must be awake, signed in and running Aida. All three options below are off by default.

## Pair one phone

1. [Set up the Mac Dock app](../README.md#aida-in-the-mac-dock) on macOS 14 or later. Install Tailscale in Applications and connect the Mac and iPhone under the same Tailscale account. Check that your network policy allows the phone to reach the Mac on TCP port 8765.
2. Find the **iPhone’s Tailscale IPv4 address** in the iPhone app. In Terminal, from your Aida folder, run `bash run.sh iphone pair IPHONE_IP`, replacing `IPHONE_IP` with that address. Pairing a different phone replaces the previous pairing.
3. Quit Aida from the Mac Dock and reopen it. In Safari on the iPhone, open the **Mac address printed by the command**, including `http://`, the port and the trailing slash. Use `bash run.sh iphone status` to see the configured address again.
4. Tap **Share → Add to Home Screen**. Choose **Open as Web App** if offered, name it **Aida**, and tap **Add**. [Apple’s directions](https://support.apple.com/guide/iphone/iphea86e5236/ios)

### What the phone can do

Chat, play eligible voice replies and attach documents. The Mac and phone share one session and its memories. Earlier messages do not automatically appear when you open a new tab. The paired device can ask about memories and affect them through conversation. The phone cannot use the desktop memory editor, transfers or model settings.

**End session on iPhone** saves the session and quits Aida on the Mac, releasing Aida’s sleep hold. Give the model time to save. If a review or download is busy, wait for it to finish and try again. To start again, click Aida in the Mac Dock or use the login option below. Return to the iPhone icon and tap **Retry connection** if needed. The phone cannot wake a sleeping Mac or start a stopped app. On the Mac, **End session** leaves Aida running.

### Privacy and removal

HTTP runs inside [Tailscale’s encrypted network](https://tailscale.com/docs/concepts/ip-and-dns-addresses). Keep Tailscale connected on both devices. Do not forward this port or expose it with Funnel. The listener binds to the Mac’s Tailscale IPv4 address and VPN interface. It checks the connecting address, paired device IDs and account. Any app on the paired phone can potentially use this access. Keep the phone locked when unattended.

Run `bash run.sh iphone off` on the Mac to revoke new connections. Quit Aida to end any in-flight request. The pairing is stored in the profile’s private launch directory under `~/.aida-launch`. A new installation folder, changed Tailscale address or re-enrolled device may require pairing again. If the phone cannot connect, check Tailscale, the profile and whether another app is using port 8765. Desktop chat still works when the phone listener is unavailable.

## Open at login

Run `bash run.sh iphone login on` to open the Dock app once at each Mac login. Use `bash run.sh iphone login off` to disable this. Quitting Aida deliberately keeps it stopped until you open it or log in again.

## Optional closed-lid mode

For a plugged-in MacBook on a hard, well-ventilated surface, run `bash run.sh iphone lid on`. Lock the Mac with **Control–Command–Q** before closing it. **Unplug and confirm sleep or shut down before packing the Mac.** [Apple’s ventilation guidance](https://support.apple.com/guide/macbook-pro/apd9b8f7aa11/mac)

This builds a separate helper using Apple’s Command Line Tools. It requests wakefulness while the Dock app runs on AC power. It releases its request on battery, when Aida quits or under critical thermal pressure. Other apps and external displays can affect sleep. The display can turn off. This helper uses a low-level macOS power interface that can change across OS updates. Test with the lid closed before relying on it.

To disable, open the lid and run `bash run.sh iphone lid off`. Check `~/Library/Application Support/Aida Launcher/Closed Lid/Status.txt`. If the helper is forcibly stopped and sleep does not return, restart the Mac. Both optional startup jobs use per-user property lists in `~/Library/LaunchAgents`. Disabling phone pairing leaves those independent options unchanged.
