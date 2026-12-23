# Changes

## 1.0.4

- The result line belongs to one TV. After connecting another TV it no longer shows the result of the one before.
- When the connection drops during a change, the program still knows which TV it was, so the check after the restart is not lost. The script on the TV is no longer copied again while the change may still be running.
- After a short connection failure the program tries again by itself. A wrong passphrase is still tried only once.
- VPN sharing waits until the VPN's country has settled, and gets past sharing left over on the cable from before.
- Errors behind buttons are written to the log, old downloaded installers are removed, and a sleeping TV is found also when the shared cable uses another network range.

## 1.0.3

- The original code of a TV is now remembered by its network card, not only by its key. A factory reset can no longer make the program save the new code as the original, and two TVs can never share one original code. Codes saved by older versions are kept.
- VPN sharing no longer stops when one country service gives a different country, as happens with some Russian servers.
- After **Reboot TV** the program connects again by itself and checks the code, also while Key Server is still off.
- The program itself now says: network cable for the TV, a router instead of a phone hotspot, scan before the passphrase, and which region the LG account must belong to.

## 1.0.2

- New code in the list: `3637`, Russia / CIS. It is the original code of the Russian C6, G6 and MRGB TVs named in the guide. `3640` stays in the list.
- The guide now names the real TV models and the TV software the method was used on.

## 1.0.1

- The project moved to its final address, https://github.com/KhaledShukri/Region-Changer-for-LG-TVs. The guide button and the update check use it. Nothing else changed.

## 1.0.0

- First version: find the TV, read its code, choose one of 26 codes or type one, read the result back, restore the original, restart the TV. English and Arabic.
- Finds the TV by itself, checks every service after a change, checks again after the restart, and can be cancelled. One line always says what to do next.
- Optional VPN step, off until it is switched on: installs Windscribe from its official release, connects it, and shares it with the TV over a network cable. The person signs in inside Windscribe; the tool handles no user name or password.
