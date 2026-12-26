# The hardware we run

Everything in [STATUS.md](../STATUS.md) that says "one BC-250" means this machine, as of 26 December 2026.

| Part | |
|---|---|
| Board | ASRock AMD BC-250, BIOS P3.00 (9 December 2021) |
| Processor | AMD BC-250, 6 cores, 12 threads |
| Graphics | Cyan Skillfish, `1002:13fe`, running with all 40 compute units |
| Memory | 16 GB shared: 512 MB set aside for graphics in the BIOS, up to 14 GiB more on demand |
| Drives | SK hynix NVMe, 512 GB |
| Network | On the board: Realtek RTL8168 family gigabit Ethernet, `10ec:8168` |
| Wi-Fi and Bluetooth | Added USB adapter, Realtek `0bda:c820` (RTL8821CU family). The board has neither |
| System | Bazzite 45.20261217, kernel `7.3.9-ogc1.1.fc45` |

Controllers in use: Sony DualSense `054c:0ce6` (firmware `0x0110002a`), 8BitDo Ultimate 2C Wireless `2dc8:301b`, Nintendo Joy-Con (L)
`057e:2006`. All over Bluetooth.

## Waking with the PS button

Press PS once. The board wakes and the controller connects. The controller must be paired already. If nothing happens within 15 seconds,
wait until its light is off and press again.

The board only has suspend-to-idle (s2idle); its firmware offers no S3. Four things are needed, and the `bc250` and `ox-01` profiles set
them up, except the last one, which is in the image for everybody:

1. **The board's wake signal.** USB wake arrives on ACPI event (GPE) `0x0b`, which the firmware does not declare. The module
   `bc250_usb_wake` arms it.
2. **Permission.** `80-bc250-input-wake.rules` lets the adapter and the USB bus it is on (`0000:00:13.2`) wake the board. In a port on
   another bus it may not work.
3. **Bluetooth must survive going to sleep.** Wi-Fi and Bluetooth share the adapter's chip. The Wi-Fi driver `rtw88_8821cu` cannot sleep, so
   Linux detaches it on the way down, and it then resets the whole chip: Bluetooth is gone before the board sleeps, also while Wi-Fi is
   switched off. `omnix-bluetooth-wake.service` detaches Wi-Fi earlier, waits for Bluetooth and attaches Wi-Fi again after waking. Going to
   sleep takes about 3 seconds longer.
4. **Listening often enough.** By default the adapter listened for calls 11 ms of every 1280 ms, and presses of the PS button went unheard.
   `FastConnectable=true` makes that every 160 ms.

Known limits: a controller that is still on when the board goes to sleep may wake it again at once, so switch controllers off first. Wake on
LAN has not been tested.

Does it work with your adapter or controller? Please [tell us](https://github.com/setnev/omnix-os/issues/new/choose).
