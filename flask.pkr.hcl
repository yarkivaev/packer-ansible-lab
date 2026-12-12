packer {
  required_plugins {
    qemu = {
      source  = "github.com/hashicorp/qemu"
      version = "1.1.4"
    }
    ansible = {
      source  = "github.com/hashicorp/ansible"
      version = "1.1.4"
    }
  }
}

variable "ubuntu_image" {
  type    = string
  default = "https://cloud-images.ubuntu.com/releases/noble/release/ubuntu-24.04-server-cloudimg-arm64.img"
}

variable "ubuntu_checksum" {
  type    = string
  default = "file:https://cloud-images.ubuntu.com/releases/noble/release/SHA256SUMS"
}

variable "firmware_dir" {
  type    = string
  default = "/opt/homebrew/share/qemu"
}

variable "build_key" {
  type    = string
  default = ".work/keys/build"
}

source "qemu" "flask" {
  qemu_binary      = "qemu-system-aarch64"
  machine_type     = "virt"
  accelerator      = "hvf"
  cpus             = 2
  memory           = 2048
  headless         = true
  disable_vnc      = true
  disk_image       = true
  iso_url          = var.ubuntu_image
  iso_checksum     = var.ubuntu_checksum
  disk_interface   = "virtio"
  disk_size        = "8G"
  format           = "qcow2"
  output_directory = ".work/image"
  vm_name          = "flask-nginx-ubuntu-arm64.qcow2"

  efi_firmware_code = "${var.firmware_dir}/edk2-aarch64-code.fd"
  efi_firmware_vars = "${var.firmware_dir}/edk2-arm-vars.fd"
  efi_drop_efivars  = true

  cd_label = "cidata"
  cd_content = {
    "meta-data" = "instance-id: lab13-image-build\nlocal-hostname: lab13-image-build\n"
    "user-data" = format("#cloud-config\n%s", yamlencode({
      ssh_pwauth          = false
      ssh_authorized_keys = [trimspace(file("${var.build_key}.pub"))]
    }))
  }

  ssh_username         = "ubuntu"
  ssh_private_key_file = var.build_key
  ssh_timeout          = "5m"
  shutdown_command     = "sudo sh -ec 'cloud-init clean --logs --seed --machine-id; rm -f /home/ubuntu/.ssh/authorized_keys /etc/ssh/ssh_host_*; systemctl poweroff'"
  shutdown_timeout     = "2m"

  qemuargs = [["-cpu", "host"]]
}

build {
  sources = ["source.qemu.flask"]

  provisioner "ansible" {
    playbook_file = "playbooks/build-image.yml"
    user          = "ubuntu"
    use_proxy     = false
    extra_arguments = [
      "--extra-vars", "ansible_python_interpreter=/usr/bin/python3",
    ]
  }
}
