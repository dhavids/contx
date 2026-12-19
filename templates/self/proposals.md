# Proposals

A proposal is a change you want in contx's own tooling. Do not work around an contx problem in your project. File a proposal instead.


## Filing

1. Run `contx get proposal` to see the open proposals.
2. If one matches, add detail to it with `contx do proposal <id> note "<text>"`.
3. Otherwise run `contx get proposal template`, fill it in, save it to a file, and run `contx add proposal <file>`.

`contx add proposal` refuses a file that is missing a required section or that closely matches an open proposal. Pass `--force` only if the match is a different problem.


## Working

Only the session whose project is `contx` may work proposals. At the start of a session, run `contx get proposal` and take the open ones with `contx do proposal <id> claim`. When the change is made, run `contx do proposal <id> done "<what changed>"`. Run `contx do proposal <id> reject "<reason>"` for one that will not be done.

Other sessions may read proposals and add notes, but a `claim`, `done`, or `reject` from them is refused.


## Not proposals

Options you offer your user inside your own project are suggestions, not proposals. List them in your reply and wait for the user to choose.
