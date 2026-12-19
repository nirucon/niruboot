#!/usr/bin/env python3
"""End-to-end test from a real live ISO, the way a person installs.

    tests/iso-test.py void|arch|debian laptop|desktop yes|no --iso FILE [options]

1. Starts the distribution's own live ISO in QEMU with UEFI firmware (OVMF,
   KVM), on a sparse disk image of its own: never a disk of this computer.
2. Gets a root shell on the serial line by typing on the live console, the
   way a person would (Void: logs in as root first), serves niruboot to the VM
   over HTTP and runs it interactively: the keyboard check, the disk, the
   computer type, the name, encryption, the passwords and the confirmation are
   answered as prompts.
3. Starts the installed system, types the disk password on the NIRUX splash,
   logs in on the serial line, answers the Tailscale question, checks the
   system and runs ~/install-nirux (the latest signed NIRUX release).
4. Starts it again, types the disk password, logs in at NIRU Login with the
   keyboard and checks the NIRUWM session: nirux doctor, sound devices, the
   NIRUX version against the latest release. Screenshots of every stage go to
   WORK/shots as PNG files.

Runs as a normal user: needs qemu-system-x86_64, OVMF, /dev/kvm and Python 3
(PIL for PNG screenshots, else PPM). Nothing on this computer is changed
outside WORK.

Options:
  --work DIR        working directory (default /var/tmp/niruboot-iso/DISTRO-FORM-ENC)
  --mirror URL      a package cache as the guest sees it, e.g. http://10.0.2.2:3142
                    serving /void/, /arch/, /debian/, /debian-security/, /tailscale/
  --niruboot FILE   the niruboot to test (default: the one in this checkout)
  --tailscale y|n   the answer at the first login (default n)
  --no-nirux        stop after the first start (no NIRUX)
  --keep            keep the disk image
  --mem MB          guest memory (default 4096)
"""
import argparse
import functools
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("distro", choices=["void", "arch", "debian"])
ap.add_argument("form", choices=["laptop", "desktop"])
ap.add_argument("encrypt", choices=["yes", "no"])
ap.add_argument("--iso", required=True)
ap.add_argument("--work")
ap.add_argument("--mirror", default="")
ap.add_argument("--niruboot", default=os.path.join(HERE, "niruboot"))
ap.add_argument("--tailscale", choices=["y", "n"], default="n")
ap.add_argument("--no-nirux", action="store_true")
ap.add_argument("--keep", action="store_true")
ap.add_argument("--mem", type=int, default=4096)
ap.add_argument("--disk-gb", type=int, default=40)
A = ap.parse_args()

NAME = f"{A.distro}-{A.form}-{'luks' if A.encrypt == 'yes' else 'plain'}"
W = os.path.abspath(A.work or f"/var/tmp/niruboot-iso/{NAME}")
SHOTS = os.path.join(W, "shots")
os.makedirs(SHOTS, exist_ok=True)
PASS = "test-Pass-1"     # throwaway, only in this VM
USER = "niru"
HOST = f"nb-{A.distro}"
T0 = time.time()
LOG = open(os.path.join(W, "drive.log"), "a", buffering=1)
STAGES = []


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')} +{int(time.time() - T0):5d}s] {msg}"
    print(line, flush=True)
    LOG.write(line + "\n")


def fail(msg):
    log(f"FAIL: {msg}")
    shot("fail")
    summary(False, msg)
    stop_vm()
    sys.exit(1)


def summary(ok, why=""):
    res = {"name": NAME, "ok": ok, "why": why, "seconds": int(time.time() - T0), "stages": STAGES}
    with open(os.path.join(W, "result.json"), "w") as f:
        json.dump(res, f, indent=1)
    print(("PASS" if ok else "FAIL") + f": {NAME} in {res['seconds'] // 60} min" + (f" ({why})" if why else ""), flush=True)


def stage(name):
    STAGES.append([name, int(time.time() - T0)])
    log(f"== {name}")


# ---- a small file server for the VM (10.0.2.2:PORT) -----------------------------
SERVE = os.path.join(W, "serve")
os.makedirs(SERVE, exist_ok=True)
shutil.copy(A.niruboot, os.path.join(SERVE, "niruboot"))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=SERVE))
PORT = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()

# ---- the VM -------------------------------------------------------------------
IMG = os.path.join(W, "disk.img")
VARS = os.path.join(W, "vars.fd")
QMP_PATH = os.path.join(W, "qmp")
SER_PATH = os.path.join(W, "serial")
PIDFILE = os.path.join(W, "qemu.pid")
OVMF = "/usr/share/OVMF/OVMF_CODE_4M.fd"


def vm_pid():
    try:
        pid = int(open(PIDFILE).read())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def start_vm(with_iso):
    for p in (QMP_PATH, SER_PATH):
        if os.path.exists(p):
            os.remove(p)
    cmd = ["qemu-system-x86_64", "-name", f"niruboot-{NAME}", "-machine", "q35,accel=kvm", "-cpu", "host",
           "-smp", "4", "-m", str(A.mem),
           "-drive", f"if=pflash,format=raw,readonly=on,file={OVMF}",
           "-drive", f"if=pflash,format=raw,file={VARS}",
           "-drive", f"file={IMG},format=raw,if=none,id=hd,cache=unsafe,discard=unmap",
           "-device", "virtio-blk-pci,drive=hd,bootindex=1",
           "-nic", "user,model=virtio-net-pci",
           "-audiodev", "none,id=snd", "-device", "intel-hda", "-device", "hda-duplex,audiodev=snd",
           "-device", "VGA,edid=on,xres=1280,yres=800",
           "-qmp", f"unix:{QMP_PATH},server=on,wait=off",
           "-chardev", f"socket,id=ser,path={SER_PATH},server=on,wait=off,logfile={W}/serial.log,logappend=on",
           "-serial", "chardev:ser", "-display", "none", "-daemonize", "-pidfile", PIDFILE]
    if with_iso:
        cmd += ["-drive", f"file={os.path.abspath(A.iso)},media=cdrom,readonly=on,if=none,id=cd",
                "-device", "ide-cd,drive=cd,bootindex=0"]
    subprocess.run(cmd, check=True)
    connect()


def stop_vm():
    pid = vm_pid()
    if pid:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def wait_off(limit):
    end = time.time() + limit
    while time.time() < end:
        if not vm_pid():
            return True
        time.sleep(1)
    return False


# ---- serial line ----------------------------------------------------------------
ser = None
buf = ""
buf_lock = threading.Lock()


def reader(sock):
    global buf
    while True:
        try:
            data = sock.recv(4096)
        except OSError:
            return
        if not data:
            return
        with buf_lock:
            buf += data.decode("utf-8", "replace")
            if len(buf) > 2_000_000:
                buf = buf[-1_000_000:]


qf = None
qmp_lock = threading.Lock()


def connect():
    global ser, qf, buf
    for path in (SER_PATH, QMP_PATH):
        for _ in range(100):
            if os.path.exists(path):
                break
            time.sleep(0.1)
    ser = socket.socket(socket.AF_UNIX)
    ser.connect(SER_PATH)
    with buf_lock:
        buf = ""
    threading.Thread(target=reader, args=(ser,), daemon=True).start()
    q = socket.socket(socket.AF_UNIX)
    q.connect(QMP_PATH)
    qf = q.makefile("rw")
    qf.readline()
    qmp("qmp_capabilities")


ANSI = re.compile(r"\x1b\[[0-9;?=]*[A-Za-z]|\x1b[()][A-Z0-9]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\r")


def clean(text):
    return ANSI.sub("", text)


def expect(pattern, limit, consume=True):
    """Wait for a regex in the serial output (escape codes removed); return the
    text up to and including it."""
    global buf
    rx = re.compile(pattern)
    end = time.time() + limit
    while time.time() < end:
        with buf_lock:
            text = clean(buf)
            m = rx.search(text)
            if m:
                if consume:
                    # Drop what was read; keep the rest (cleaned) for later.
                    buf = text[m.end():]
                return text[:m.end()]
        time.sleep(0.3)
    return None


def expect_any(patterns, limit):
    rx = "|".join(f"(?:{p})" for p in patterns)
    got = expect(rx, limit)
    if got is None:
        return None, None
    for p in patterns:
        if re.search(p, got[-400:]):
            return p, got
    return patterns[0], got


def send(text):
    ser.sendall(text.encode())


def drain():
    global buf
    with buf_lock:
        buf = ""


N = [0]


def run(cmd, limit=600, ok_rc=(0,)):
    """Run a command in the serial shell; returns (rc, output)."""
    N[0] += 1
    tag = f"NBR{N[0]}"
    drain()
    send(f"{cmd}; echo {tag}\"\"-RC=$?\r")
    got = expect(rf"{tag}-RC=(\d+)", limit)
    if got is None:
        return None, ""
    rc = int(re.search(rf"{tag}-RC=(\d+)", got).group(1))
    out = got.rsplit(f"{tag}-RC=", 1)[0]
    # The echoed command line comes first; the output follows it.
    if f'{tag}""-RC' in out:
        out = out.split(f'{tag}""-RC=$?', 1)[-1]
    return rc, out.strip("\n")


# ---- QMP: screenshots and keys --------------------------------------------------
def qmp(cmd, **args):
    with qmp_lock:
        qf.write(json.dumps({"execute": cmd, "arguments": args} if args else {"execute": cmd}) + "\n")
        qf.flush()
        while True:
            r = json.loads(qf.readline())
            if "return" in r or "error" in r:
                return r


def grab_ppm(path):
    if os.path.exists(path):
        os.remove(path)
    qmp("screendump", filename=path)
    for _ in range(40):
        if os.path.exists(path) and os.path.getsize(path) > 0:
            break
        time.sleep(0.05)
    time.sleep(0.1)
    return path


def ppm(path):
    data = open(path, "rb").read()
    parts, i = [], 0
    while len(parts) < 4:
        while data[i:i + 1].isspace():
            i += 1
        j = i
        while not data[j:j + 1].isspace():
            j += 1
        parts.append(data[i:j])
        i = j
    return int(parts[1]), int(parts[2]), data[i + 1:]


SHOT_N = [0]


def shot(name):
    """Keep a screenshot as WORK/shots/NN-name.png (PPM without PIL)."""
    try:
        SHOT_N[0] += 1
        raw = grab_ppm(os.path.join(W, "shot.ppm"))
        base = os.path.join(SHOTS, f"{SHOT_N[0]:02d}-{name}")
        try:
            from PIL import Image
            Image.open(raw).save(base + ".png")
            return base + ".png"
        except ImportError:
            shutil.copy(raw, base + ".ppm")
            return base + ".ppm"
    except Exception as e:  # a screenshot must never stop the test
        log(f"(no screenshot {name}: {e})")
        return None


NIRUX_BG = (0x0f, 0x0f, 0x10)
# The haxxrain-calm look (nirusplash 0.3.0): black, told from the plain
# console by the chrome logo's warm pixels. See serial-check.py.
CALM_BG = (0, 0, 0)


def near(a, b):
    return all(abs(x - y) <= 3 for x, y in zip(a, b))


def warm(px, w, h):
    n = 0
    for y in range(int(0.15 * h), int(0.45 * h), 4):
        row = px[y * w * 3:(y + 1) * w * 3]
        for x in range(0, w * 3, 12):
            r, g, b = row[x], row[x + 1], row[x + 2]
            if r > 120 and r - b > 60 and g > b:
                n += 1
    return n


def bands(path):
    """Lit pixels in the banner area, the prompt band and the bottom, when the
    screen is in a NIRUX look (else zeros). See serial-check.py."""
    w, h, px = ppm(path)
    bg = px[(w * 2 + 2) * 3:(w * 2 + 2) * 3 + 3]
    if near(bg, NIRUX_BG):
        top = 0.55
    elif near(bg, CALM_BG) and warm(px, w, h) > 150:
        top = 0.50
    else:
        return 0, 0, 0

    def lit(y0, y1):
        n = 0
        for y in range(int(y0 * h), int(y1 * h), 2):
            row = px[y * w * 3:(y + 1) * w * 3]
            for x in range(0, w * 3, 12):
                if abs(row[x] - bg[0]) + abs(row[x + 1] - bg[1]) + abs(row[x + 2] - bg[2]) > 60:
                    n += 1
        return n
    return lit(0.15, 0.45), lit(top, 0.75), lit(0.86, 1.0)


def screen_changes(path_a, path_b):
    a, b = open(path_a, "rb").read(), open(path_b, "rb").read()
    if len(a) != len(b):
        return 1 << 30
    return sum(1 for i in range(0, len(a), 997) if a[i] != b[i])


US = {c: (c, False) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
US.update({c.upper(): (c, True) for c in "abcdefghijklmnopqrstuvwxyz"})
US.update({" ": ("spc", False), "\n": ("ret", False), "-": ("minus", False), "_": ("minus", True),
           ".": ("dot", False), "/": ("slash", False), ":": ("semicolon", True), "=": ("equal", False),
           ";": ("semicolon", False), "'": ("apostrophe", False), '"': ("apostrophe", True),
           ">": ("dot", True), "&": ("7", True), "|": ("backslash", True), ",": ("comma", False)})
# The same characters on a Swedish keyboard (sv-latin1, X layout se), as the
# US key positions QEMU sends: "-" is where the US "/" is.
SV = dict(US)
SV.update({"-": ("slash", False), "_": ("slash", True), ":": ("dot", True), "/": ("7", True),
           "=": ("0", True), ";": ("comma", True), ">": ("less", True), "&": ("6", True)})


def type_keys(text, layout=US, hold=50, gap=0.07):
    for ch in text:
        code, shift = layout[ch]
        keys = ([{"type": "qcode", "data": "shift"}] if shift else []) + [{"type": "qcode", "data": code}]
        qmp("send-key", keys=keys, **{"hold-time": hold})
        time.sleep(gap)


def key(*combos):
    for combo in combos:
        qmp("send-key", keys=[{"type": "qcode", "data": k} for k in combo.split("-")])
        time.sleep(0.15)


# ---- stage 1: the live ISO ---------------------------------------------------------
def live_shell():
    """Type on the live console until a root shell answers on the serial line."""
    getty = "setsid -f agetty -n -l /bin/bash -L 115200 ttyS0 vt100\n"
    if A.distro == "debian":
        getty = "sudo " + getty
    if A.distro == "debian":
        # Debian's boot menu waits for Enter; the others start by themselves.
        time.sleep(8)
        shot("live-menu")
        key("ret")
    end = time.time() + 420
    attempt = 0
    time.sleep(25)
    while time.time() < end:
        attempt += 1
        if attempt == 1:
            shot("live-console")
        if A.distro == "void":
            type_keys("root\n")
            time.sleep(1.5)
            type_keys("voidlinux\n")
            time.sleep(3)
        type_keys(getty)
        time.sleep(3)
        for _ in range(3):
            send("\r")
            time.sleep(1)
            send('echo NB""READY\r')
            if expect("NBREADY", 6):
                log(f"live root shell on the serial line (attempt {attempt})")
                return
        time.sleep(12)
    fail("no root shell on the live system's serial line")


def live_install():
    stage("live ISO")
    shutil.copy(OVMF.replace("CODE", "VARS"), VARS)
    with open(IMG, "wb") as f:
        f.truncate(A.disk_gb << 30)
    start_vm(with_iso=True)
    live_shell()
    send("stty cols 200 rows 50; export TERM=vt100 PAGER=cat SYSTEMD_PAGER=cat\r")
    time.sleep(1)
    rc, out = run("ip -br a; ip route | head -3", 30)
    log("live network: " + " / ".join(l.strip() for l in out.splitlines()[-3:]))
    m = A.mirror
    env = ["NIRUBOOT_EXTRA_CMDLINE='console=tty0 console=ttyS0,115200 plymouth.ignore-serial-consoles'",
           "NIRUBOOT_SCREEN=1280x800"]
    if m:
        if A.distro == "void":
            run(f"mkdir -p /etc/xbps.d && echo repository={m}/void/current > /etc/xbps.d/00-repository-main.conf"
                f" && echo repository={m}/void/current/nonfree > /etc/xbps.d/10-repository-nonfree.conf", 20)
            env.append(f"NIRUBOOT_VOID_REPO={m}/void/current")
        elif A.distro == "arch":
            run("systemctl stop reflector.service 2>/dev/null; "
                f"echo 'Server = {m}/arch/$repo/os/$arch' > /etc/pacman.d/mirrorlist", 60)
        else:
            run(f"echo 'deb {m}/debian trixie main contrib non-free-firmware' > /etc/apt/sources.list; "
                "rm -f /etc/apt/sources.list.d/*", 20)
            env += [f"NIRUBOOT_DEBIAN_MIRROR={m}/debian", f"NIRUBOOT_DEBIAN_SECURITY_MIRROR={m}/debian-security",
                    f"NIRUBOOT_TAILSCALE_URL={m}/tailscale"]
    # Fetch niruboot the way the README says (Void live has no curl).
    url = f"http://10.0.2.2:{PORT}/niruboot"
    fetch = f"xbps-fetch -o niruboot {url}" if A.distro == "void" else f"curl -fsSL -o niruboot {url}"
    rc, out = run(f"cd /root 2>/dev/null || cd /tmp; {fetch} && bash niruboot --version", 60)
    if rc != 0:
        fail(f"niruboot could not be fetched: {out[-300:]}")
    log(out.splitlines()[-1].strip())
    stage("niruboot (interactive)")
    drain()
    send(" ".join(env) + " bash niruboot; echo NB\"\"-INSTALL-RC=$?\r")
    answers = [
        (r"type a colon and an at sign.*press Enter: $", ":@"),
        (r"Disk \(number or /dev/NAME\) \[1\]: $", "1"),
        (r"Laptop or desktop \[laptop\]: $", A.form),
        (r"Computer name \[[a-z-]+\]: $", HOST),
        (r"Encrypt the disk.*\]: $", A.encrypt),
        (r"Password: $", PASS),
        (r"Password again: $", PASS),
        (r"Use the same password for the disk encryption \[yes\]: $", "yes"),
        (r"Type vda to erase it and install: $", "vda"),
    ]
    pending = list(answers)
    while pending:
        pats = [p for p, _ in pending] + [r"NB-INSTALL-RC=\d+", r"niruboot stopped at line", r"\nniruboot: [^\n]*\n"]
        got = None
        end = time.time() + 1800
        while time.time() < end:
            with buf_lock:
                text = clean(buf)
            hit = None
            for p in pats:
                mm = re.search(p, text, re.S if "type a colon" in p else 0)
                if mm and (hit is None or mm.start() < hit[1].start()):
                    hit = (p, mm)
            if hit:
                got = hit
                break
            time.sleep(0.5)
        if got is None:
            fail("niruboot stopped answering (no prompt within 30 min)")
        p, mm = got
        with buf_lock:
            text = clean(buf)
            global_buf_rest = text[mm.end():]
        set_buf(global_buf_rest)
        if p in (r"NB-INSTALL-RC=\d+", r"niruboot stopped at line", r"\nniruboot: [^\n]*\n"):
            log("niruboot ended early: " + mm.group(0).strip())
            tail_log()
            fail("niruboot stopped before all questions: " + mm.group(0).strip())
        ans = dict(pending)[p]
        pending = [(q, a) for q, a in pending if q != p]
        if p.startswith("Use the same") or p.startswith("Type vda"):
            shot("live-questions")
        time.sleep(0.4)
        send(ans + "\r")
        log(f"answered {p.split('[')[0].split('(')[0].strip()[:40]!r}" + ("" if "assword" in p else f" with {ans!r}"))
        # The disk password question only comes with encryption.
        if p.startswith("Password again") and A.encrypt != "yes":
            pending = [(q, a) for q, a in pending if not q.startswith("Use the same")]
    got = expect(r"NB-INSTALL-RC=\d+", 5400)
    shot("live-done")
    if got is None:
        tail_log()
        fail("niruboot did not finish within 90 min")
    rc = int(re.search(r"NB-INSTALL-RC=(\d+)", got).group(1))
    for line in got.splitlines():
        if re.match(r"\s*(ok|!|==>)", line):
            LOG.write("   | " + line.strip() + "\n")
    if rc != 0 or "Done." not in got:
        tail_log()
        fail(f"niruboot exited with {rc}")
    log("niruboot finished: " + next((l.strip() for l in got.splitlines() if "Done." in l), "Done."))
    run("cp /tmp/niruboot.log /dev/null", 10)
    send("poweroff\r")
    if not wait_off(180):
        stop_vm()
        wait_off(30)


def set_buf(text):
    global buf
    with buf_lock:
        buf = text


def tail_log():
    rc, out = run("tail -n 40 /tmp/niruboot.log", 30)
    log("niruboot.log tail:\n" + out)


# ---- stage 2 and 3: the installed system ------------------------------------------
def boot_installed(label):
    """Start from the disk; pass GRUB and the disk password on the splash.
    Returns notes about the boot look."""
    start_vm(with_iso=False)
    notes = []
    seen_menu = False
    t0 = time.time()
    typed = False
    n = 0
    raw = os.path.join(W, "frame.ppm")
    while time.time() - t0 < 240:
        n += 1
        grab_ppm(raw)
        try:
            banner, band, bottom = bands(raw)
        except Exception:
            banner = band = bottom = 0
        if banner > 800 and bottom > 5 and not seen_menu:
            seen_menu = True
            notes.append("GRUB menu in the NIRUX look")
            shot(f"{label}-grub")
            key("ret")
            time.sleep(1)
            continue
        if A.encrypt == "yes" and not typed:
            ready = seen_menu and banner > 800 and band > 5 and bottom == 0
            late = time.time() - t0 > (75 if seen_menu else 100)
            if ready or late:
                shot(f"{label}-disk-password" + ("" if ready else "-unread"))
                notes.append("password prompt on the splash" if ready else "typed the password without seeing the prompt")
                time.sleep(1)
                type_keys(PASS, SV, hold=60, gap=0.12)
                time.sleep(0.4)
                key("ret")
                typed = True
                time.sleep(2)
                shot(f"{label}-unlocking")
                break
        if A.encrypt != "yes" and seen_menu:
            break
        if expect(r"login: $", 0.1, consume=False):
            break
        time.sleep(0.5)
    if not seen_menu:
        notes.append("no GRUB menu in the NIRUX look was seen")
    return notes


def serial_login():
    # Boot messages can land after the prompt (Void's zramen): once a prompt
    # has been seen, ask for a fresh one.
    if not expect(r"login: ", 300, consume=False):
        shot("no-login")
        fail("no login prompt on the serial line")
    for _ in range(5):
        time.sleep(3)
        drain()
        send("\r")
        if expect(r"login: $", 10):
            break
    else:
        fail("the login prompt did not come back on the serial line")
    time.sleep(1)
    send(f"{USER}\r")
    if not expect(r"assword: $", 30):
        fail("no password prompt at the login")
    send(PASS + "\r")


def first_start():
    stage("first start")
    notes = boot_installed("first")
    log("boot look: " + "; ".join(notes))
    serial_login()
    # The first login: the Tailscale question, then the NIRUX hint.
    p, got = expect_any([r"\[y/N\]: $", r"ready for NIRUX", r"\$ $"], 120)
    if p != r"\[y/N\]: $":
        fail("no Tailscale question at the first login")
    log(f"Tailscale question at the first login; answering {A.tailscale}")
    shot("first-login")
    send(A.tailscale + "\r")
    if A.tailscale == "y":
        p, got = expect_any([r"assword[^\n]*: $", r"login\.tailscale\.com/\S+", r"Not joined yet"], 60)
        if p and "assword" in p:
            send(PASS + "\r")
            p, got = expect_any([r"login\.tailscale\.com/\S+", r"Not joined yet"], 90)
        if p and "login" in p:
            log("Tailscale printed a login link; stopping it (no account in the test)")
            time.sleep(1)
            send("\x03")
        else:
            fail("tailscale up gave no login link")
    if not expect(r"ready for NIRUX", 60):
        fail("no NIRUX hint at the first login")
    time.sleep(2)
    send("stty cols 200 rows 50; export PAGER=cat SYSTEMD_PAGER=cat\r")
    time.sleep(1)
    checks = {
        "user": "id -Gn",
        "sudo": f"echo '{PASS}' | sudo -S -p '' true && echo SUDO-OK",
        "root": "findmnt -no FSTYPE,OPTIONS /",
        "home": "findmnt -no FSTYPE /home",
        "host": "cat /etc/hostname",
        "swap": "awk 'NR > 1 {print $1}' /proc/swaps | tr '\\n' ,",
        "net": "curl -fsS -o /dev/null -w %{http_code} --max-time 20 https://github.com",
        "enc": "lsblk -no TYPE | grep -c crypt || true",
        "lang": "echo $LANG",
        "tailscale": "command -v tailscale && (sudo -n tailscale version 2>/dev/null | head -1 || tailscale version | head -1)",
        "tsanswer": "cat ~/.config/niruboot/tailscale",
        "splash": "sudo -n /usr/local/sbin/nirusplash doctor >/dev/null 2>&1 && echo ok || echo bad",
        "rootlock": "sudo -n passwd -S root | awk '{print $2}'",
        "kernel": "uname -r",
    }
    res = {}
    for k, c in checks.items():
        rc, out = run(c, 60)
        res[k] = (out or "").strip().splitlines()[-1].strip() if (out or "").strip() else ""
    log("first start checks: " + json.dumps(res))
    fails = []
    if "wheel" not in res["user"]:
        fails.append("user not in wheel")
    if res["sudo"] != "SUDO-OK":
        fails.append("sudo")
    if not res["root"].startswith("btrfs") or "subvol=/@" not in res["root"]:
        fails.append("root mount " + res["root"])
    if res["host"] != HOST:
        fails.append("hostname " + res["host"])
    if "zram" not in res["swap"]:
        fails.append("no zram")
    if A.form == "laptop" and "swapfile" not in res["swap"]:
        fails.append("no swap file")
    if not res["net"].startswith(("200", "30")):
        fails.append("no network " + res["net"])
    if (A.encrypt == "yes") != (res["enc"] not in ("", "0")):
        fails.append("encryption " + res["enc"])
    if "en_US.UTF-8" not in res["lang"]:
        fails.append("LANG " + res["lang"])
    if not res["tailscale"]:
        fails.append("tailscale not installed")
    if res["tsanswer"] != ("yes" if A.tailscale == "y" else "no"):
        fails.append("tailscale answer not kept: " + res["tsanswer"])
    if res["splash"] != "ok":
        fails.append("nirusplash doctor")
    if res["rootlock"] not in ("L", "LK", "PL"):
        fails.append("root not locked: " + res["rootlock"])
    if not any("GRUB menu" in x for x in notes):
        fails.append("no GRUB menu in the NIRUX look")
    if fails:
        fail("first start: " + "; ".join(fails))
    if A.no_nirux:
        return
    stage("install-nirux")
    drain()
    send(f"NIRUX_SUDO_PASSWORD='{PASS}' ~/install-nirux --browser none --localsend no --opencode no "
         "</dev/null > /tmp/nx.log 2>&1; echo NX\"\"-RC=$?\r")
    got = expect(r"NX-RC=\d+", 5400)
    if got is None:
        fail("install-nirux did not finish within 90 min")
    rc = int(re.search(r"NX-RC=(\d+)", got).group(1))
    _, head = run("grep -m3 -E 'signature and checksum|Downloading NIRUX|install-nirux:' /tmp/nx.log", 20)
    log("install-nirux: " + " | ".join(l.strip() for l in head.splitlines()))
    _, tail = run("tail -n 25 /tmp/nx.log", 20)
    LOG.write(tail + "\n")
    if rc != 0:
        log(tail)
        fail(f"install-nirux exited with {rc}")
    log("install-nirux finished: " + " | ".join(tail.splitlines()[-3:]))
    send(f"echo '{PASS}' | sudo -S -p '' poweroff\r")
    if not wait_off(240):
        stop_vm()
        wait_off(30)


def latest_nirux():
    try:
        req = urllib.request.Request("https://github.com/nirucon/nirux/releases/latest", method="HEAD")
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.geturl().rsplit("/tag/", 1)[-1].lstrip("v")
    except Exception:
        return ""


def nirux_session():
    stage("NIRUX start")
    notes = boot_installed("nirux")
    log("boot look: " + "; ".join(notes))
    # NIRU Login on the screen: wait until the picture settles, then log in
    # with the keyboard (Swedish layout in X).
    t0 = time.time()
    prev = None
    still = 0
    while time.time() - t0 < 240:
        cur = grab_ppm(os.path.join(W, f"g{int(time.time() * 10) % 2}.ppm"))
        if prev and screen_changes(prev, cur) < 20:
            still += 1
            if still >= 3 and time.time() - t0 > 30:
                break
        else:
            still = 0
        prev = cur
        time.sleep(2)
    shot("greeter")
    # The greeter process, seen from the serial line.
    serial_login()
    time.sleep(3)
    send("stty cols 200 rows 50; export PAGER=cat SYSTEMD_PAGER=cat\r")
    time.sleep(1)
    rc, greeter = run("ps -eo user,comm | grep -iE 'nirulogin|Xorg|X$' | sort -u | tr '\\n' ' '", 30)
    log("greeter processes: " + greeter.strip())
    if "nirulogin" not in greeter:
        fail("NIRU Login is not running")
    type_keys(PASS, SV, hold=60, gap=0.12)
    time.sleep(0.5)
    shot("greeter-typed")
    key("ret")
    # The session: niruwm as the user.
    ok = False
    for _ in range(40):
        time.sleep(3)
        rc, out = run(f"pgrep -u {USER} -x niruwm", 15)
        if rc == 0:
            ok = True
            break
    time.sleep(15)
    shot("session")
    if not ok:
        fail("no NIRUWM session after logging in at NIRU Login")
    stage("session checks")
    env = ("pid=$(pgrep -u niru -x niruwm | head -n1); "
           "for v in DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR XDG_SESSION_ID; do "
           "x=$(tr '\\0' '\\n' < /proc/$pid/environ | grep \"^$v=\"); [ -n \"$x\" ] && export \"$x\"; done; "
           "export PATH=$HOME/.local/bin:$PATH")
    run(env, 20)
    rc_doc, doc = run("nirux doctor 2>&1 | tail -n 40", 300)
    rc_doc2, _ = run("nirux doctor >/dev/null 2>&1", 300)
    rc, ver = run("nirux version 2>/dev/null || nirux --version", 30)
    rc, procs = run("ps -u niru -o comm= | sort -u | grep -E '^niru|nirubar|pipewire|wireplumber' | tr '\\n' ' '", 30)
    rc_snd, snd = run("(pactl list short sinks 2>/dev/null; wpctl status 2>/dev/null | sed -n '/Sinks:/,/Sources:/p') | head -20", 60)
    rc, cards = run("cat /proc/asound/cards", 20)
    run(f"echo '{PASS}' | sudo -S -p '' true", 20)
    extra = {
        "sleep": "nirux sleep --help >/dev/null 2>&1 && echo ok || echo bad",
        "polkit": "sudo -n test -f /etc/polkit-1/rules.d/49-nirux-power.rules && echo ok || echo missing",
        "fonts": "fc-list | grep -ci nirufont",
        "niruwm": "pgrep -u niru -x niruwm >/dev/null && echo ok || echo down",
    }
    xres = {}
    for k, c in extra.items():
        _, out = run(c, 60)
        xres[k] = (out or "").strip().splitlines()[-1].strip() if (out or "").strip() else ""
    log("extra session checks: " + json.dumps(xres))
    LOG.write("nirux doctor:\n" + doc + "\n")
    want = latest_nirux()
    have = re.search(r"(\d+\.\d+\.\d+)", ver or "")
    have = have.group(1) if have else ""
    log(f"nirux version {have} (latest release {want or 'unknown'}); doctor rc {rc_doc2}")
    log("session processes: " + procs.strip())
    log("sound: " + " | ".join(l.strip() for l in snd.splitlines() if l.strip())[:400])
    fails = []
    if rc_doc2 != 0:
        fails.append("nirux doctor rc %s: %s" % (rc_doc2, " | ".join(l.strip() for l in doc.splitlines()
                                                                     if re.search(r"fail|FAIL|error|missing|!", l))[:600]))
    if want and have != want:
        fails.append(f"nirux {have} is not the latest release {want}")
    sinks = [l for l in snd.splitlines() if l.strip() and "auto_null" not in l and "Dummy" not in l]
    if "HDA" not in cards and "Intel" not in cards:
        fails.append("no sound card in /proc/asound/cards")
    if not sinks:
        fails.append("no sound output device in PipeWire")
    if "nirubar" not in procs:
        fails.append("nirubar is not running")
    if xres["sleep"] != "ok":
        fails.append("nirux sleep --help failed")
    if xres["polkit"] != "ok":
        fails.append("polkit rule 49-nirux-power.rules missing")
    if not xres["fonts"].isdigit() or int(xres["fonts"]) == 0:
        fails.append("nirufont not installed")
    if xres["niruwm"] != "ok":
        fails.append("niruwm is not running")
    run(f"echo '{PASS}' | sudo -S -p '' true", 20)
    send("sudo -n poweroff\r")
    wait_off(120)
    stop_vm()
    if fails:
        fail("session: " + "; ".join(fails))


def main():
    log(f"{NAME}: ISO {os.path.basename(A.iso)}, mirror {A.mirror or 'none'}, work {W}")
    try:
        live_install()
        first_start()
        if not A.no_nirux:
            nirux_session()
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        LOG.write(traceback.format_exc())
        fail(f"test error: {e!r}")
    finally:
        stop_vm()
    summary(True)
    if not A.keep:
        for f in (IMG, VARS):
            if os.path.exists(f):
                os.remove(f)


main()
