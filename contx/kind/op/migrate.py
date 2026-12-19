from . import Op
from ...utils.migrate import import_owrap, owrap_home


class Import(Op):
    """
    Copy an owrap home's workspace configs, sessions and window pointers
    into contx. owrap keeps working; run `contx sync` in a workspace to
    switch it over.
    """

    kind = "import"
    bare_args = True

    usage = {
        "do": {
            "usage": "[<owrap_home>] [--check]",
            "args": [
                ("owrap_home", "owrap home to read; defaults to $OWRAP_HOME, "
                               "~/.owrap_home, then ~/.owrap"),
                ("check", "report what would be imported, change nothing"),
            ],
            "examples": ["", "--check", "~/.owrap"],
            "purpose": "Import an owrap home's configs and sessions",
            "group": "session",
        },
    }

    messages = {"do": "{message}"}


    # Public Methods

    def do(self, path: str = None, check: bool = False) -> None:
        """
        Import the owrap home, or with `check` only report what would be.
        """
        try:
            lines = import_owrap(owrap_home(path), check=check)
        except (OSError, ValueError) as exc:
            self._fail(str(exc))
        lines.append("")
        lines.append(
            "check only: nothing changed" if check else
            "done. In each workspace, `contx sync` switches it from owrap to "
            "contx (it removes owrap's instruction blocks and hooks there)."
        )
        self._ok("do", message="\n".join(lines))
