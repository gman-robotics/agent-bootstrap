#!/usr/bin/env bash
docker run --rm \
  -e "UB_GATES_MUTATOR_TEST_CMD=${UB_GATES_MUTATOR_TEST_CMD:-}" \
  rust:1.90 \
  bash -s
