#!/usr/bin/env bash
UB_GATES_IMAGE=${UB_GATES_IMAGE}
docker run --rm -e "UB_GATES_IMAGE=${UB_GATES_IMAGE}" "${UB_GATES_IMAGE}" true
