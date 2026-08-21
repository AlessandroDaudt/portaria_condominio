"""Prepare the host-mounted share directory, then drop to the app user."""

import grp
import os
import pwd
import sys


def prepare_share_directory():
    share_dir = os.path.abspath(os.getenv("SHARE_DIR", "/var/lib/portaria/share"))
    os.makedirs(share_dir, exist_ok=True)

    if os.geteuid() != 0:
        return

    portaria = pwd.getpwnam("portaria")
    portaria_group = grp.getgrnam("portaria")
    for root, directories, files in os.walk(share_dir):
        os.chown(root, portaria.pw_uid, portaria_group.gr_gid)
        for name in [*directories, *files]:
            os.chown(os.path.join(root, name), portaria.pw_uid, portaria_group.gr_gid)

    os.setgid(portaria_group.gr_gid)
    os.setuid(portaria.pw_uid)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("A command is required.")
    prepare_share_directory()
    os.execvpe(sys.argv[1], sys.argv[1:], os.environ)
