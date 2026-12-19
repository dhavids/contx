#!/bin/bash
###############################################################################
# Auto Completion for contx CLI
# This script is meant to be sourced from ~/.bashrc. The words come from
# `contx complete`, which reads the kinds, actions and config keys, so nothing
# here needs editing when one is added.
###############################################################################

_contx_complete() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local words=("${COMP_WORDS[@]:1:COMP_CWORD}")
    local found
    found="$("${COMP_WORDS[0]}" complete "${words[@]}" 2>/dev/null)"
    if [ -n "$found" ]; then
        COMPREPLY=( $(compgen -W "$found" -- "$cur") )
    else
        COMPREPLY=( $(compgen -f -- "$cur") )
    fi
    return 0
}

complete -F _contx_complete contx contx-dev

return 0
