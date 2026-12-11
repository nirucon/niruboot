# NIRUBOOT

A clean Void, Arch or Debian installation from the live USB in about ten
minutes: btrfs, optional disk encryption, your user with sudo and Wi-Fi.
Ready for [NIRUX](https://github.com/nirucon/nirux), or anything else.

**Status: beta** · Works without NIRUX · [MIT License](LICENSE)

## About

The installers of Void, Arch and Debian all differ, and none of them sets up
btrfs subvolumes, zram and the rest the same way on every machine. NIRUBOOT
is one script that does the same thing on all three. You start the
distribution's own live USB, run the script and answer five questions. When
the computer restarts, it is installed, online and ready for the desktop you
want: `~/install-nirux` installs NIRUX with one command.

## What you get

- **Disk** (everything on the chosen disk is erased):
  - EFI partition (1 GiB, FAT32), `/boot` (1 GiB, ext4), and the rest as btrfs
  - btrfs subvolumes `@` (root), `@home`, `@snapshots`, `@var_log`, `@var_cache`,
    and on laptops `@swap` with a swap file
  - `compress=zstd:1,noatime`, zram swap on every machine
  - optional LUKS2 encryption of the root, asked for (default yes on laptops)
- **System:** kernel, firmware (with the sound firmware Intel laptops need
  for their speakers and microphones), CPU microcode and graphics drivers for
  the hardware it finds (Intel, AMD), GRUB, NetworkManager, sudo, SSH, time
  sync, git and curl.
- **Settings:** English (`en_US.UTF-8`), Swedish keyboard on the console, in
  X and when you type the disk password, Europe/Stockholm time.
- **User:** `niru` with sudo (group wheel); root is locked.
- **Network:** the Wi-Fi network you used for the installation is saved, so
  the first start is online.
- **The NIRUX boot look:** the GRUB menu in the NIRUX style with every kernel
  in it, and the disk password asked on the NIRUX boot splash, made by
  [NIRUSPLASH](https://github.com/nirucon/nirusplash). If it cannot be made,
  the plain boot is kept and the install goes on. `NIRUBOOT_SPLASH=no` leaves
  it out.
- **Tailscale:** installed on all three (on Debian from Tailscale's own
  package repository). The first login asks whether to join your Tailscale
  network now: yes shows a login link to open on any device, no skips it.
  No auth key is ever asked for or stored. `NIRUBOOT_TAILSCALE=no` leaves
  Tailscale out.
- **Next step:** `~/install-nirux` installs the latest **signed** NIRUX
  release. It downloads the release's installer and `SHA256SUMS`, checks the
  minisign signature with the NIRUX release key (with `minisign`, or OpenSSL
  when minisign is missing) and that it names that very release, checks the
  installer's checksum, and only then runs `nirux install`. Anything that does
  not match stops it before a file is installed. `NIRUX_VERSION=X.Y.Z
  ~/install-nirux` picks a release; `~/install-nirux --main` installs the
  development branch from git instead (unreleased and unsigned, for testing
  NIRUX itself).

## Requirements

- A 64-bit (x86_64) computer that starts in **UEFI** mode (all recent
  laptops do; turn off legacy/CSM boot if it is on).
- A disk of at least 24 GiB that may be erased (40 GiB or more with NIRUX).
- Intel or AMD graphics. **NVIDIA is not supported** (see below).
- Wi-Fi or a network cable during the installation.
- A USB stick with the live system of the distribution you want (below).

## Step by step

### 1. Make the USB stick

Download the live image and write it to a USB stick (this erases the stick).

| Distribution | Live image |
|---|---|
| Void | [voidlinux.org/download](https://voidlinux.org/download/): **x86_64 live image, glibc** (base or xfce) |
| Arch | [archlinux.org/download](https://archlinux.org/download/): the monthly ISO |
| Debian | [debian.org/CD/live](https://www.debian.org/CD/live/): **debian-live, amd64**, any edition (standard is smallest) |

On Linux, with the stick as `/dev/sdX` (check with `lsblk`; the wrong letter
erases another disk):

```sh
sudo dd if=IMAGE.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

On Windows or macOS, use [balenaEtcher](https://etcher.balena.io/) or Rufus.

### 2. Start the computer from the stick

Plug in the stick, start the computer and open the boot menu (often `F12`,
`F9`, `F10` or `Esc` while the logo shows). Choose the USB stick, in UEFI mode.

### 3. Get online

The installation needs internet, and the script must be downloaded first, so
connect before step 4. A network cable is the easiest: it connects by itself.
If Wi-Fi does not show up on the live system (some cards lack firmware
there), use a cable or USB tethering from your phone and run `sudo dhcpcd`.
To connect Wi-Fi:

| Live system | Connect Wi-Fi |
|---|---|
| Void | `sudo wpa_passphrase "NAME" "PASSWORD" > /tmp/w.conf && sudo wpa_supplicant -B -i wlan0 -c /tmp/w.conf && sudo dhcpcd wlan0` (or the network icon on xfce) |
| Arch | `iwctl station wlan0 connect "NAME"` |
| Debian | the network icon on the desktop editions, or `nmcli device wifi connect "NAME" password "PASSWORD"` |

### 4. Run NIRUBOOT

Open a terminal (on Arch you are already in one), download the latest
release and check it:

```sh
B=https://github.com/nirucon/niruboot/releases/latest/download
curl -fsSLO $B/niruboot
curl -fsSLO $B/SHA256SUMS
sha256sum -c --ignore-missing SHA256SUMS
sudo bash niruboot
```

`sha256sum -c` must print `niruboot: OK`. Void live has no curl; download with
its own `xbps-fetch` instead (the rest is the same):

```sh
B=https://github.com/nirucon/niruboot/releases/latest/download
xbps-fetch $B/niruboot $B/SHA256SUMS
sha256sum -c --ignore-missing SHA256SUMS
sudo bash niruboot
```

The checksum proves the download is whole. Every release's `SHA256SUMS` is
also signed (`SHA256SUMS.minisig`, the same key as NIRUX releases). Where
`minisign` is installed, this proves it comes from the author:

```sh
curl -fsSLO $B/SHA256SUMS.minisig
minisign -Vm SHA256SUMS -P RWT7TCSW92jNNjVh3oqwgGI+Vp81AP2/nVKU9IMlSkb+jwOhdZXWK3pW
```

The newest code, not yet released, is always on the main branch (a fallback
if a release has a problem):

```sh
curl -fsSL https://raw.githubusercontent.com/nirucon/niruboot/main/niruboot -o niruboot
```

On the Arch ISO you are root already, so `bash niruboot` is enough. On Void
live, log in as `anon` (or `root`); the password (also for sudo) is
`voidlinux`. Debian live logs in as `user`, who has sudo without a password.

It first switches the live system to the Swedish keyboard and asks you to type
`:@` as a check. The passwords are typed here but used later with a Swedish
keyboard, so a live system still on a US layout would store `>` where you
typed `:`, and the password would not work at the first start. If the check
fails, run `loadkeys sv-latin1` (text console) or `setxkbmap se` (desktop) and
try again.

Then it asks:

1. **Disk:** pick it from the list (number or `/dev/NAME`).
2. **Laptop or desktop:** laptop is the default (adds a swap file and suggests
   encryption).
3. **Computer name:** for example `void-laptop`.
4. **Encrypt the disk:** yes means a password at every start.
5. **Password** for `niru` (twice), and whether the disk uses the same one.

If it finds NVIDIA graphics, it says so first and asks whether to go on (see
the questions below).

It then shows a summary. Type the disk's name (for example `nvme0n1`) to erase
it and install; anything else cancels without changing anything. The
installation takes about 5 to 15 minutes, depending on the network.

### 5. Restart and install NIRUX

```sh
reboot
```

Remove the stick. Type the disk password if you chose encryption (Swedish
keyboard) at `$ unlock disk` on the NIRUX splash (Esc shows the plain text
prompt) and log in as `niru` on the text console. The first login asks
whether to join your Tailscale network (`y` shows a link to open on any
device; Enter skips it). Then run:

```sh
~/install-nirux
```

That is all: NIRUX checks the release signature, installs its desktop, the
NIRU Login screen and everything else, and the next start ends at NIRU Login.
Without NIRUX, the system is a clean base to build on.

## Questions

**Can I keep Windows or another system on the same disk?** No, NIRUBOOT always
uses the whole disk. Install to an empty disk, or use the distribution's own
installer for dual boot.

**Another user name?** Set `NIRUBOOT_USER=name` before the command:
`sudo NIRUBOOT_USER=anna bash niruboot`.

**No Wi-Fi on the live USB?** Some Wi-Fi cards lack a driver or firmware on
the live system. Use a network cable, or connect your phone with a USB cable
and turn on USB tethering, then run `sudo dhcpcd`. If NIRUBOOT finds no
network, it shows the Wi-Fi card and its driver and waits while you connect
another way. The installed system gets full firmware, so Wi-Fi usually works
after the restart; connect with `nmtui` after the first login.

**Something went wrong.** Nothing is changed before you type the disk name.
After that, the log is in `/tmp/niruboot.log` on the live system; run the
script again to start over. On the installed system the log is
`/var/log/niruboot.log` (no passwords are written to it).

**NVIDIA graphics?** Not supported. NIRUBOOT never installs the proprietary
NVIDIA driver; the open nouveau driver (with X's modesetting driver) is used,
with the NVIDIA firmware it needs. That works on many older cards, gives slow
3D, and on some (mostly newer) cards ends in a black screen after the start.
Laptops with Intel or AMD graphics next to the NVIDIA chip normally show the
desktop on the Intel or AMD one. If the screen stays black, press
`Ctrl+Alt+F2` for a text login, or press `e` at the GRUB menu and add
`nomodeset` to the `linux` line for a basic mode.

**Snapshots?** The `@snapshots` subvolume is ready for snapper or
`btrfs subvolume snapshot`; NIRUBOOT does not schedule any.

## Unattended use and testing

Every answer can come from the environment or from an answer file
(`sudo bash niruboot --answers FILE`, lines like `NIRUBOOT_FORM=desktop`, read
as data and never run; the environment wins): `NIRUBOOT_DISK`,
`NIRUBOOT_FORM=laptop|desktop`, `NIRUBOOT_HOSTNAME`, `NIRUBOOT_ENCRYPT=yes|no`,
`NIRUBOOT_PASSWORD_FILE` and `NIRUBOOT_LUKS_PASSWORD_FILE` (passwords only
from files), `NIRUBOOT_TAILSCALE=yes|no`, and `NIRUBOOT_YES=1` to skip the
confirmation. `NIRUBOOT_SPLASH=no` skips the boot look,
`NIRUBOOT_SCREEN=WIDTHxHEIGHT` sets the screen it is made for, and
`NIRUBOOT_NIRUSPLASH_FILE` uses a local nirusplash instead of the latest
release. A nearer package mirror or a local cache: `NIRUBOOT_VOID_REPO`
(kept as the system's repository), `NIRUBOOT_DEBIAN_MIRROR`,
`NIRUBOOT_DEBIAN_SECURITY_MIRROR` and `NIRUBOOT_TAILSCALE_URL`; on Arch, the
live system's `/etc/pacman.d/mirrorlist` is copied to the new system.

**The real live ISOs.** `tests/iso-test.py void|arch|debian laptop|desktop
yes|no --iso FILE` does what a person does, in QEMU with UEFI firmware and KVM,
as a normal user and on a disk image of its own: it starts the distribution's
own live ISO, types on the live console to get a root shell on the serial
line, downloads niruboot into it and answers every question as a prompt.
Then it starts the installed system, types the disk password on the NIRUX
splash, logs in, answers the Tailscale question, checks the system and runs
`~/install-nirux`. It starts once more, logs in at NIRU Login with the
keyboard and checks the session: NIRUWM and NIRUBAR run, `nirux doctor`
passes, PipeWire has a sound output (QEMU's HDA card) and `nirux --version` is
the latest release. Screenshots of every stage go to `WORK/shots`. The
keyboard check is answered on the serial line, where no keymap applies; the
Swedish layout itself is tested by typing the disk password on the splash and
the password at NIRU Login with Swedish key positions.
`--mirror URL` points the live system and the new one at a package cache.
`tests/iso-matrix.sh ISO_DIR` runs all six (each distribution as a laptop
with encryption and a desktop without), two at a time.

**The container path.**
`tests/vm-test.sh void|arch|debian yes|no [laptop|desktop]` installs into a
32 GiB disk image from a container of the distribution, starts it in QEMU with
UEFI firmware and checks the result over the serial console: login, sudo,
btrfs layout, encryption, swap, network and `~/install-nirux`. It needs root,
docker, QEMU, OVMF and KVM, and never touches the host's firmware boot list.
`NIRUBOOT_TEST_SPLASH=path/to/nirusplash` also installs the boot look, takes
screenshots of the GRUB menu and the splash (`/var/tmp/niruboot-shots`), types
the disk password on the splash with the Swedish keyboard, and checks that
`nirusplash doctor` passes and that the splash has quit before the login.
`tests/run-all.sh yes|no laptop|desktop void arch debian` runs several at once;
run encrypted tests one distribution at a time (they share the host's
`cryptroot` device name).

## Status, disclaimer and how it's made

**Status: beta.** It erases disks: read the summary before you confirm,
and keep backups of anything that matters.

Release 0.2.0 was tested end to end from the real live ISOs (Void
20250202 base, Arch 2026.12.01, Debian 13.8.0 live standard) in QEMU with
UEFI firmware: each distribution as a laptop with encryption and as a desktop
without, from the live console to a NIRUWM session at NIRU Login with NIRUX
0.15.12 (`nirux doctor` passing, sound present). All six passed, and so did
runs straight against the distributions' own mirrors. Real hardware differs
from a VM: Wi-Fi cards, firmware and graphics are the usual trouble spots,
NVIDIA is not supported, and Wi-Fi was not part of the VM tests.

NIRUX and every niru* project are made by me, Nicklas Rudolfsson
([@nirucon](https://github.com/nirucon)), for me. They are tailored to my own
needs, preferences and workflows, on my own machines. If they fit yours too,
that's a nice bonus.

- **Free and open source.** Anyone is free to use, study, change and share
  it under the [MIT License](LICENSE).
- **No guarantees.** There is no warranty of any kind. Use it at your own
  risk, read what you install and keep backups of anything that matters.
- **How it's made.** Some of these projects I built from scratch by hand. In
  more recent releases I have used Claude, Anthropic's AI, to do much of the
  heavy lifting under my direction: I decide what to build and how it should
  behave, and I test it on my own machines. It saves me a lot of time, and
  the result is quite OK.
- **Alpha, beta, dev, and maybe forever.** Most things here are alpha, beta
  or dev, and may stay that way. Maybe one day there will be a real stable
  release, but given how fast development moves, and how I am as a person,
  maybe never :)

| Label | Meaning |
|---|---|
| dev | Under active construction; may not build, install or work yet. |
| alpha | Works on my machines, but incomplete or rough; expect breaking changes. |
| beta | In daily use on my machines and mostly complete; rough edges remain. |

## License

MIT License, see [LICENSE](LICENSE). Copyright (c) 2026 Nicklas Rudolfsson.
