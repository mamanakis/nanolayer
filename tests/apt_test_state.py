"""Small package-state fake for APT command and cleanup tests."""

import shlex


class FakeAptState:
    def __init__(self) -> None:
        self.installed: set[str] = set()
        self.auto_removable: set[str] = set()

    def observe_success(self, command: str) -> None:
        args = shlex.split(command)
        if args[:2] == ["apt-get", "install"] and "--mark-auto" in args:
            self.installed.add(args[-1])
            self.auto_removable.add(args[-1])
        if args[:3] == ["apt-get", "-y", "-o"] and args[4:5] == ["purge"]:
            self.installed.difference_update(args[5:])
            self.auto_removable.difference_update(args[5:])

    def output(self, *argv: str) -> str:
        if argv[0] == "dpkg-query":
            return "".join(f"installed\t{name}\n" for name in sorted(self.installed))
        if argv[:3] == ("apt-get", "-s", "autoremove"):
            return "".join(f"Purg {name} [1]\n" for name in sorted(self.auto_removable))
        if argv[:3] == ("apt-get", "-s", "-o") and argv[4:5] == ("purge",):
            return "".join(f"Purg {name} [1]\n" for name in argv[5:])
        raise AssertionError(f"Unexpected query: {argv}")
