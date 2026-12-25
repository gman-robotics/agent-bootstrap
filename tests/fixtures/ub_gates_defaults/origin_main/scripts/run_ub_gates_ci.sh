#!/usr/bin/env bash
# Fixture copy of the origin/main e7b29872 mutator pass-through section only
# (scripts/run_ub_gates_ci.sh lines 462-466). The check must not flag the
# pass-through form: it defines no command.
append_mutator_test_command() {
  local -n _dest="$1"
  if [[ -n "${UB_GATES_MUTATOR_TEST_CMD:-}" ]]; then
    _dest+=(--test-command "${UB_GATES_MUTATOR_TEST_CMD}")
  fi
}
