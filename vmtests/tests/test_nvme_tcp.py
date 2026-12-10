import subprocess

import pytest

from . import Firmware, GiB, MiB


def test_nvme_tcp(vmm):
    cc = """
      autoinstall:
        storage:
          layout:
            name: direct
    """
    

    target_cc = """
#cloud-config
autoinstall:
  version: 1
  source:
    id: ubuntu-server-minimal
  identity:
    hostname: nvmet
    realname: ubuntu
    username: ubuntu
    password: $6$VDuw.212hptHuNMP$id7Wzc0Lem9aUl9RqydBIehO.6J2Qud6jlhgLEgXa3cnql30XIGmP5c18FRZixH.6LsgFo336Azfce8Fht0t30
  packages:
    - qemu-guest-agent
  user-data:
    write_files:
      - content: |
          #!/bin/bash
          set -e
          subsystem=nqn.2024-06.ubuntu-nvmeotcp-poc-target
          nvmes=(/dev/nvme0n1)
          ipv4=0.0.0.0
          port=4420
          modprobe nvmet-tcp
          cd /sys/kernel/config/nvmet/subsystems
          mkdir -- "${subsystem}"
          cd -- "${subsystem}"
          echo 1 > attr_allow_any_host
          expose_nvme()
          {
              local namespace=$1
              local nvme=$2
              mkdir -- namespaces/"$namespace"
              cd namespaces/"$namespace"
              echo "${nvme}" > device_path
              echo 1 > enable
          }
          idx=0
          for nvme in "${nvmes[@]}"; do
              (expose_nvme "$((idx + 1))" "$nvme")
              let idx+=1
          done
          mkdir /sys/kernel/config/nvmet/ports/1
          cd /sys/kernel/config/nvmet/ports/1
          echo "${ipv4}" > addr_traddr
          echo tcp > addr_trtype
          echo "${port}" > addr_trsvcid
          echo ipv4 > addr_adrfam
          ln -s /sys/kernel/config/nvmet/subsystems/"${subsystem}" /sys/kernel/config/nvmet/ports/1/subsystems/
        path: /usr/local/bin/expose-nvme-drives
        permissions: '0755'

      - content: |
            [Unit]
            Wants=modprobe@nvmet_tcp.service
            After=modprobe@nvmet_tcp.service

            [Service]
            Type=oneshot
            RemainAfterExit=yes
            ExecStart=/usr/local/bin/expose-nvme-drives

            [Install]
            WantedBy=multi-user.target
        path: /etc/systemd/system/expose-nvme-drives.service
        permissions: '0644'
    runcmd:
      - [systemctl, enable, --now, expose-nvme-drives]
    """
    # Deploy target VM (any kind really)
    # Should this be a sort of fixture?
    # Target system has two disks, minimum 8GiB
    # One for the target OS, and one for target's shared NVME drive

    # sut is the initiator
    # Need support for:
    #   Custom UEFI
    #   NVME drives
    #   

    # self.disk = f"--qemu-commandline=-drive file={nvme_target_file},if=none,id=nvm","--qemu-commandline=-device nvme,drive=nvm,serial=nvme-1,addr=0x10",
    #

    
    # setup target
    nvme_volume_name = "nvme-shared"
    subprocess.run(["virsh", "--connect", "qemu:///session",
                        "vol-create-as",
                        "--pool", "ubuntu-nvmeotcp",
                        "--name", nvme_volume_name,
                        "--capacity", "8G",
                        "--format", "qcow2"])

    cmd = ["virsh", "--connect", "qemu:///session",
           "vol-path",
            "--pool", "ubuntu-nvmeotcp",
           "--vol", nvme_volume_name]
    nvme_target_file =  subprocess.check_output(cmd, text=True).rstrip()

    subprocess.run(["chmod", "go+rw", nvme_target_file])

    sut = vmm.install(
        firmware=Firmware.UEFI,
        disk_sizes_GiB=[10],
        cloud_config=target_cc,
        qemu_commandlines=[
            f"--qemu-commandline=-drive file={nvme_target_file},if=none,id=nvm",
            "--qemu-commandline=-device nvme,drive=nvm,serial=nvme-1,addr=0x10",
        ]
    )

    [vda] = sut.lsblk()["blockdevices"]
    [vda1, vda2] = vda["children"]
    assert vda1["size"] == MiB
    assert vda2["size"] == 10 * GiB - 3 * MiB
