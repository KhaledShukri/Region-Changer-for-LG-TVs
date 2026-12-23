# Changes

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
