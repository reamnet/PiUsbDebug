#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p artifacts/tests
"${CXX:-g++}" -std=c++17 -Wall -Wextra -Werror -Itests/firmware/fakes tests/firmware/test.cpp -o artifacts/tests/firmware-tests
artifacts/tests/firmware-tests
