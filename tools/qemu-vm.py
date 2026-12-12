"""Manage the single local QEMU guest used by the deployment playbook."""

import argparse
import fcntl
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time

NAME = "flask-lab13"


def run(*args, capture=False):
    return subprocess.run(
        args, check=True, text=True, timeout=60, stdout=subprocess.PIPE if capture else subprocess.DEVNULL
    ).stdout


def qmp(address, commands):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(4)
        try:
            connection.connect(str(address))
        except (FileNotFoundError, ConnectionRefusedError):
            return None
        with connection.makefile("rwb") as stream:
            greeting = json.loads(stream.readline())
            if "QMP" not in greeting:
                raise RuntimeError(f"No QMP greeting from {address}")
            output = []
            for name in ("qmp_capabilities", *commands):
                stream.write((json.dumps({"execute": name}) + "\n").encode())
                stream.flush()
                while message := stream.readline():
                    reply = json.loads(message)
                    if "error" in reply:
                        raise RuntimeError(f"QMP {name}: {reply['error']}")
                    if "return" in reply:
                        output.append(reply["return"])
                        break
                else:
                    raise RuntimeError(f"No response to QMP {name}")
            return output[1:]


def vm_running(sock):
    identity = qmp(sock, ["query-name"])
    if identity is None:
        return False
    if identity[0].get("name") != NAME:
        raise RuntimeError(f"Unexpected VM at {sock}: {identity[0]}")
    return True


def seed_disk(destination, key):
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        temp = Path(temp)
        public_key = key.read_text().strip()
        (temp / "user-data").write_text(
            "#cloud-config\nssh_pwauth: false\nssh_authorized_keys:\n"
            f"  - {json.dumps(public_key)}\n"
        )
        (temp / "meta-data").write_text(f"instance-id: {NAME}\nlocal-hostname: {NAME}\n")
        iso = temp / "seed.iso"
        run("xorriso", "-as", "mkisofs", "-quiet", "-V", "cidata", "-J", "-R",
            "-o", str(iso), str(temp / "user-data"), str(temp / "meta-data"))
        iso.replace(destination)


def create_disk(overlay, image):
    with tempfile.TemporaryDirectory(dir=overlay.parent) as temp:
        disk = Path(temp) / overlay.name
        run("qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b", str(image), str(disk))
        disk.replace(overlay)


def ensure(args, state, sock):
    image = args.image.resolve(strict=True)
    pidfile = state / "pid"
    overlay = state / "disk.qcow2"
    seed = state / "seed.iso"
    vars_file = state / "efi-vars.fd"
    running = vm_running(sock)
    if not overlay.exists():
        if running:
            raise RuntimeError(f"Running VM is missing its disk at {overlay}")
        create_disk(overlay, image)
    info = json.loads(run("qemu-img", "info", "--force-share", "--output=json", str(overlay), capture=True))
    if Path(info.get("full-backing-filename", "")).resolve() != image:
        raise RuntimeError(f"{overlay} already belongs to a different Packer image")
    if not running:
        sock.unlink(missing_ok=True)
        seed_disk(seed, args.key)
        if not vars_file.exists():
            shutil.copyfile(args.firmware / "edk2-arm-vars.fd", vars_file)
        code = (args.firmware / "edk2-aarch64-code.fd").resolve(strict=True)
        run(
            "qemu-system-aarch64", "-name", NAME, "-machine", "virt,accel=hvf",
            "-cpu", "host", "-smp", "2", "-m", "2048",
            "-display", "none", "-monitor", "none",
            "-serial", f"file:{state / 'console.log'}",
            "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
            "-drive", f"if=pflash,format=raw,file={vars_file}",
            "-drive", f"if=virtio,format=qcow2,file={overlay}",
            "-drive", f"if=none,id=seed,format=raw,readonly=on,file={seed}",
            "-device", "virtio-scsi-pci", "-device", "scsi-cd,drive=seed",
            "-netdev", f"user,id=lan,hostfwd=tcp:127.0.0.1:{args.ssh_port}-:22,"
            f"hostfwd=tcp:127.0.0.1:{args.http_port}-:80",
            "-device", "virtio-net-pci,netdev=lan",
            "-qmp", f"unix:{sock},server=on,wait=off", "-pidfile", str(pidfile), "-daemonize",
        )
        if not vm_running(sock):
            raise RuntimeError(f"QEMU did not open {sock}. See {state / 'console.log'}")
    return {
        "changed": not running,
        "vm": NAME,
        "pid": int(pidfile.read_text()),
        "disk": str(overlay),
        "backing_image": str(image),
    }


def stop(state, sock):
    if not vm_running(sock):
        return {"changed": False, "vm": NAME}
    qmp(sock, ["system_powerdown"])
    for _ in range(60):
        time.sleep(1)
        if not vm_running(sock):
            return {"changed": True, "vm": NAME}
    raise RuntimeError(f"Guest did not shut down. See {state / 'console.log'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ensure", "stop"])
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--firmware", type=Path, default=Path("/opt/homebrew/share/qemu"))
    parser.add_argument("--ssh-port", type=int, default=22113)
    parser.add_argument("--http-port", type=int, default=18113)
    args = parser.parse_args()
    if args.action == "ensure" and (args.image is None or args.key is None):
        parser.error("ensure requires --image and --key")
    state = args.state.resolve()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    sock = state / "qmp.sock"
    with (state / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = ensure(args, state, sock) if args.action == "ensure" else stop(state, sock)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
