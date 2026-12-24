# Region Changer for LG TVs

**English** · [العربية](README.ar.md)

A Windows program that changes the area code (region) of an LG webOS TV. You pick a country group from a list, or type any code, and one button puts the TV's original code back.

![The program connected to a TV](docs/window-en.png)

It is for TVs that were bought in one country and are used in another: apps missing from the store, services that will not open, the wrong country list.

## The idea in short

The problem: an LG TV bought in one country keeps that country's region, so its store offers the wrong apps and some services will not open in your country.

To change the region you first need LG's **Developer Mode** app, and the store only offers it when the TV looks as if it is still in its **original** country. So the program:

1. **Connects through a VPN set to the TV's original country** (optional, only when the store will not open). The TV is shared this connection over a LAN cable, so to the store it looks as if it is back home and lets you in.
2. You install **Developer Mode** from the store and turn on its **Key Server**. Developer Mode opens a developer connection on the TV (an SSH port, with the passphrase it shows on screen).
3. Over that developer connection the program **writes the new region code**, then reads it back to confirm. The VPN can be switched off afterwards.

Nothing is forced open: it uses LG's own Developer Mode, the same way app developers do.

> [!WARNING]
> Unofficial tool, not affiliated with LG. Changing the region is at your own risk. It can affect apps, TV channels, Wi-Fi channels and the warranty. If your TV already works well in its region, leave it alone.
>
> The method has worked on **141 real TVs**, changed by the author with an earlier tool of their own. This public edition uses the same method and has also worked on real TVs. It is new, so reports are very welcome.

> [!CAUTION]
> ### 🔴 (IMPORTANT: a direct network cable is required)
> - **Connect the computer and the TV with a network cable (LAN).**
> - **Plug it straight into the LAN port of the laptop or computer. Do not use an adapter or converter, such as USB to LAN.**

## Tested on real TVs: 141 changed successfully

The author has changed the region of 141 real LG TVs successfully. Among them are these models, changed from `3637` (Russia / CIS) to `4971` (Middle East & Africa), with TV software `43.11.78.01`. The author did this with their own earlier tool, which uses the same method as this public edition.

**This public edition too:** the author ran it from another computer on the same models listed below, and changed them from Russia / CIS to Middle East & Africa successfully. They followed the steps of this guide exactly, including the program's VPN step.

| Series | Models |
|---|---|
| OLED C6 | `OLED48C6RLA`, `OLED55C6RLA`, `OLED65C6RLA`, `OLED77C6RLA`, `OLED83C6RLA` |
| OLED G6 | `OLED65G6RLA`, `OLED77G6RLA` |
| MRGB | `65MRGB86B6A` |

![Two laptops with the author's earlier tool](docs/earlier-tool.jpg)

*The author's earlier tool, set to 4971, during the work on real TVs. It is a private tool; this public edition looks similar.*

**The new code stays.** The author reports that the new area code, which is stored in the TV's NVRAM, was still there after:

- a factory reset,
- an In-Stop from the service menu,
- a TV software update from `43.11.78` to `43.22.38`.

The TV did not go back to the old code.

Other models and software versions may behave differently. If you try one, please [tell us how it went](../../issues).

## What it does

- Finds the TV on your network and reads its code.
- Saves the TV's **original code** on your computer before anything is written. **Restore Original** puts it back.
- Changes to any region in the list below, or to a code you type.
- Reads the code back after writing, checks the TV's other services too, and tells you honestly: changed, waiting for a restart, refused, or unclear. It never writes twice by itself.
- After the restart it checks the code once more when you connect again.
- One line at the bottom always says why it is waiting and what to do next. Every step has **Cancel**.
- English and Arabic.
- Optional VPN, off until you switch it on, for TVs whose store does not open: it gets Windscribe from its makers, connects it and shares it with the TV over a network cable.

**Privacy.** No telemetry, and it never asks for a password other than the TV's own six-letter passphrase, which stays in memory. While it is open and not connected, it looks for the TV on your local network every few seconds. When it opens it asks GitHub whether a newer version of this program exists; nothing is installed until you agree. It talks to nobody else unless you switch the VPN on. Then it gets the Windscribe installer from GitHub, and asks Cloudflare, ipwho.is, country.is and ipinfo.io which country your connection appears to be in; while the VPN is shared, the TV asks ipinfo.io the same. A log of the last 30 days is kept only on your computer, without the passphrase.

## Install

1. Download `Region-Changer-for-LG-TVs-Setup.exe` from the [**Releases**](../../releases/latest) page of this project.
2. Run it. It installs for your user only and needs no administrator rights. Windows may show a blue SmartScreen window because the file is not signed: choose **More info**, then **Run anyway**.

Prefer to run it from the source? See [Run from source](#run-from-source).

## Prepare the TV (once)

1. Create a free account on [LG's developer site](https://webostv.developer.lge.com/).
2. On the TV, open the content store and install the **Developer Mode** app. Sign in with that account.
3. Turn **Dev Mode Status** on. The TV restarts.
4. Open the app again and turn **Key Server** on. A six-letter **passphrase** is shown on the screen.
5. Connect the TV with a **network cable (LAN)** and choose **Wired** with an automatic address on it. **Do not use Wi-Fi on the TV**; it did not work for us. 🔴 **The cable goes straight from the TV to the LAN port of the laptop or computer (no adapter or converter)**, and the computer itself stays on Wi-Fi.
6. Connect the computer to a **router**, **not to a phone's hotspot**. This is important: it did not work for us over a hotspot.

> [!IMPORTANT]
> The LG account and the developer account must belong to the TV's **original region**, the same country the VPN is set to. For example, a TV from Russia needs a Russian account and a Russian VPN connection. Otherwise the TV may not let you sign in.

**The store does not open, or says it is not available in your country?** The TV has to look as if it is in its original region until Developer Mode is installed. Switch on **Use a VPN** and follow the step below, or use a VPN on your router. You can turn it off afterwards.

### VPN step (only if the store does not open)

> [!IMPORTANT]
> **You must download and install Windscribe for this step.** It is not included in this program. Button **1. Install VPN** downloads it for you from its makers (internet needed, once only), or get it yourself from [windscribe.com](https://windscribe.com/download). Then sign in with your own Windscribe account.

You need: this computer on the **Wi-Fi of a router** (not a phone's hotspot), a **network cable** from the TV straight to the computer's own LAN port (**no adapter or converter**), and your own account with [Windscribe](https://windscribe.com/), a separate VPN program. Its free plan covers some countries; the others are marked **(Pro)** in the list.

![The VPN card switched on](docs/vpn-en.png)

1. Switch on **Use a VPN**, then press **1. Install VPN**. The installer comes from Windscribe's own releases on GitHub. Its checksum and signature are checked before it opens.
2. Press **2. Login** and sign in inside the Windscribe window. This tool never asks for, sees or stores your user name or password. In Windscribe's settings, turn on **Allow LAN Traffic**.
3. Choose the TV's original country, then press **3. Connect VPN + Share**. Windows asks for administrator permission, because it allows only administrators to share a connection.
4. On the TV choose **Wired** with an automatic address, open the store and install **Developer Mode**.
5. When you are done, press **Stop sharing and VPN**. Until then Windows keeps the sharing, also after a restart of the computer.

If the TV gets no address, press **Restart LAN**, or unplug the cable, wait ten seconds and plug it in again. Sharing uses Windows' own Internet Connection Sharing; the tool refuses to start if another connection is already shared, and puts everything back if a step fails.

## Change the region

1. **First get the TV's IP address:** press **Auto-Scan** and wait until the address appears (the program also looks for the TV by itself). If nothing is found, type the address shown in the TV's network settings.
2. **Only then** type the passphrase exactly as shown. It connects by itself, or press **Test Connection & Read Current Code**. The current code appears, and the original is saved.
3. Choose the new region, or type a code. Press **Apply & Verify Region** and read the question before you agree.
4. Press **Reboot TV**. When it is back, the program connects again by itself and checks that the code held. If it does not, turn Key Server on and connect.
5. On the TV: **Settings > General > System > Location**, and choose your country. If the TV shows "Others", pick the country under **LG Services Country**.
6. Once the program has confirmed the new code, reset the TV from its own settings: **Settings > General > System > Reset to Initial Settings**. This erases the apps, accounts and settings on the TV; the new area code stays.
7. Set the TV up again and sign in with an LG account of the **new region**. The account of the old region belongs to the old store.

![A real TV offering the Middle East countries](docs/tv-location.jpg)

*A real TV after the change: Middle East countries and Kuwait City are offered during the setup.*

If the old region is still there after the restart, unplug the TV for a few minutes.

To go back at any time: connect, then **Restore Original**, then reboot.

## Which code is which

| Mark | Meaning |
|---|---|
| ✔ Tested | Used on real TVs by the makers of this tool or of the original script |
| ● Reported | A user published that this exact code worked |
| ▲ Listed | Copied from the original table. Nobody has confirmed it to us yet |

<!-- codes -->
| Code | Region | Hardware group | Status |
|---|---|---|---|
| `4971` | Middle East & Africa (Gulf, Kuwait) | AJ JA IL | ✔ Tested |
| `17211` | Middle East & Africa (other hardware) | KR | ▲ Listed |
| `22282` | United States | US | ✔ Tested |
| `3637` | Russia / CIS (original code of C6, G6) | EU | ● Reported |
| `3640` | Russia / CIS | EU | ● Reported |
| `3122` | European Union | EU | ● Reported |
| `19461` | European Union (other hardware) | KR | ▲ Listed |
| `18362` | Canada | KR | ▲ Listed |
| `18456` | Mexico | KR | ▲ Listed |
| `18789` | Brazil | KR | ▲ Listed |
| `19123` | Argentina | KR | ▲ Listed |
| `18876` | Chile | KR | ▲ Listed |
| `17560` | Colombia | KR | ▲ Listed |
| `19251` | Ecuador | KR | ▲ Listed |
| `19033` | Peru | KR | ▲ Listed |
| `17679` | Panama | KR | ▲ Listed |
| `18584` | Honduras (1) | KR | ▲ Listed |
| `18618` | Honduras (2) | KR | ▲ Listed |
| `13741` | China | CN HK | ▲ Listed |
| `17816` | China (other hardware) | KR | ▲ Listed |
| `13869` | Hong Kong | CN HK | ▲ Listed |
| `17930` | Hong Kong (other hardware 1) | KR | ▲ Listed |
| `17935` | Hong Kong (other hardware 2) | KR | ▲ Listed |
| `17432` | Taiwan | KR | ▲ Listed |
| `19345` | Japan | KR | ▲ Listed |
| `15670` | Philippines | CN HK | ▲ Listed |
| `4837` | Singapore | AJ JA IL | ▲ Listed |
<!-- /codes -->

**Other hardware** means the same country group on a different kind of board. Look at your TV's present code first. The program tells you whether the new code has the same hardware group as your TV; stay in the same group when you can.

**Moving to the European Union?** People report that a TV set to the EU cannot leave it from its own service menu. This tool may then be the only way back, so keep your original code.

### How a code is built

The code is one 16-bit number called `contiArea2All`:

| Bits | Meaning | Example: 4971 |
|---|---|---|
| 0 to 6 | Continent index | 107 |
| 7 to 11 | Language and country group | 6 = Middle East & Africa |
| 12 to 15 | Hardware group | 1 = Asia, Middle East & Africa |

`code = continent + group × 128 + hardware × 4096`

## Problems and fixes

**What happened to us on real TVs:**

| Problem | Fix |
|---|---|
| The passphrase is typed, but the code is still not read | On the TV open **Developer Mode**, turn **Key Server** off and on again, and keep that screen open. Type the passphrase shown now, then press **Test Connection & Read Current Code**. |
| The program does not connect to the TV | Press **Auto-Scan** first and wait for the TV's IP address. Type the passphrase only after that. |
| The TV is on Wi-Fi and it does not work | Use a **network cable (LAN)** for the TV, and choose **Wired** with an automatic address on it. Wi-Fi did not work for us. |
| The cable goes through an adapter or converter (such as USB to LAN) | Plug the cable **straight into the LAN port** of the laptop or computer. |
| The computer is on a phone's hotspot and it does not work | Connect the computer to a **router** instead. A hotspot did not work for us. |
| Developer Mode turned itself off | Open the app on the TV, turn **Dev Mode Status** on again, let the TV restart, then turn **Key Server** on. |
| The code is written, but a warning says other settings are not confirmed | Usually the TV only needs a restart. Press **Reboot TV**, connect again and let the program check. Do not press Apply again just for this. |
| **Reboot TV** does not restart the TV | Use the remote, or unplug the TV for a minute. |
| The same error keeps coming back on one TV | Try another TV if you can. For us it was once the TV itself, not the program. |

**Other messages you may see:**

| Message | Fix |
|---|---|
| No TV was found | TV on, cable in, **Developer Mode** and **Key Server** on, and **Allow LAN Traffic** on in Windscribe. Then **Restart LAN** and **Auto-Scan**. |
| The passphrase is wrong | Copy it again, minding capital and small letters. It may have changed. |
| The TV rejected the login key, or the connection dropped | Turn **Key Server** off and on, copy the new passphrase and connect again. |
| The TV refused the change, or the script could not be copied | Restart the TV, turn Developer Mode on again and retry. |
| The TV gets no address or no internet over the cable | Press **Restart LAN**, or unplug the cable for ten seconds. If that fails, restart the computer and press button 3. |
| The cable brings the internet to this computer | Get the internet over Wi-Fi and keep the cable only for the TV. |
| Another connection is already shared | In Windows' Network Connections turn Sharing off on every connection, then press button 3. |
| Windscribe is not installed | It is not included in this program. Press **1. Install VPN** to download it, finish its installer, then press **2. Login**. |
| The VPN did not connect | Check the internet and the message inside Windscribe, or try another place. |

Still stuck? Press **Save Log** and [open an issue](../../issues).

## Did it work on your TV?

Please [open an "It worked" report](../../issues/new?template=worked.yml) with the model, the webOS version and the two codes. That is how a ▲ becomes a ●, and it helps the next person more than anything else. If the tool helped you, a ⭐ makes it easier for others to find.

## Questions

**Does it need root?** No. It uses LG's own Developer Mode.

**Will an update from LG undo it?** Not reported so far. A future update may also close this method.

**Where is my original code kept?** In `%LOCALAPPDATA%\Region Changer for LG TVs\original-codes.json`. Write it on paper too.

**"The TV refused the change".** Nothing was changed. Your version probably blocks this method. Please report the model and version.

**"The connection to the TV dropped" or "The TV rejected the login key".** Developer Mode may have expired: open the app on the TV, extend the session, turn Key Server off and on, and connect again.

**Channels or Wi-Fi changed after the switch.** Tuners and Wi-Fi channels depend on the region. Use **Restore Original**.

**Mac or Linux?** There is no installer, but the source may run there. Not tested.

## Run from source

Python 3.12 on Windows:

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Tests use a pretend TV on your own computer (they need Git Bash and Node.js): `.venv\Scripts\python -m unittest discover -s tests`. To build the installer: `powershell -ExecutionPolicy Bypass -File build.ps1` (needs [Inno Setup 6](https://jrsoftware.org/isinfo.php)).

## Credits and licence

The method and the script `change_region.sh` come from [lennylxx/lg-geolock-bypass](https://github.com/lennylxx/lg-geolock-bypass) (MIT). Please star that project too. This program adds the window, the checks, the saved original code and the Arabic text. [MIT licence](LICENSE).

LG and webOS are trademarks of LG Electronics. They are named here only to say which TVs the tool works with.
