from .base import Harness


class Opencode(Harness):
    """
    opencode as an interactive harness: windows attach by run id; contx
    reads no transcript from it.
    """

    name = "opencode"
    env_var = "OPENCODE_RUN_ID"
    session_key = "opencode_run_id"
    instruction_file = "AGENTS.md"
    transcripts = False
