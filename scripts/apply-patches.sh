#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Apply all *.patch files in lexicographical order onto a git repository using
# `git am --3way`. Pass --allow-empty when a patch directory may legitimately be empty.
set -euo pipefail

ALLOW_EMPTY=0
if [ "${1:-}" = "--allow-empty" ]; then
  ALLOW_EMPTY=1
  shift
fi

if [ "$#" -ne 2 ]; then
  echo "Usage: $(basename "$0") [--allow-empty] <repo-dir> <patches-dir>" >&2
  exit 2
fi

REPO_DIR="$(cd "$1" && pwd)"
PATCHES_DIR="$(cd "$2" && pwd)"

if [ ! -d "$REPO_DIR/.git" ] && [ ! -f "$REPO_DIR/.git" ]; then
  echo "ERROR: '$REPO_DIR' is not a git repository or worktree" >&2
  exit 1
fi

mapfile -t PATCHES < <(LC_ALL=C find "$PATCHES_DIR" -maxdepth 1 -type f -name '*.patch' | LC_ALL=C sort)
if [ "${#PATCHES[@]}" -eq 0 ]; then
  if [ "$ALLOW_EMPTY" -eq 1 ]; then
    echo "INFO: No .patch files found in '$PATCHES_DIR'; skipping (--allow-empty)."
    exit 0
  fi
  echo "ERROR: No .patch files found in '$PATCHES_DIR'" >&2
  exit 1
fi

if ! git -C "$REPO_DIR" config user.name >/dev/null 2>&1; then
  git -C "$REPO_DIR" config user.name "ArisePixelKernel Builder"
fi
if ! git -C "$REPO_DIR" config user.email >/dev/null 2>&1; then
  git -C "$REPO_DIR" config user.email "builder@localhost"
fi

_ci_error() {
  local msg="$*"
  msg="${msg//$'\r'/}"
  msg="${msg//%/%25}"
  msg="${msg//$'\n'/%0A}"
  if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
    echo "::error::${msg}"
  fi
  echo "ERROR: $*" >&2
}

echo "Applying ${#PATCHES[@]} patches to $REPO_DIR ..."
for patch in "${PATCHES[@]}"; do
  echo "  -> $(basename "$patch")"
  if ! git -C "$REPO_DIR" am --3way "$patch"; then
    _ci_error "Failed to apply patch: $(basename "$patch") in $REPO_DIR"
    git -C "$REPO_DIR" am --abort || true
    exit 1
  fi
done

# Use --ignore-submodules=all because patches/common advances the nested common/ack
# submodule gitlink inside kernel_pixel_6.1; without this flag, the outer repo
# would falsely report dirty after applying patches/pixel.
DIRTY="$(git -C "$REPO_DIR" status --porcelain --ignore-submodules=all)"
if [ -n "$DIRTY" ]; then
  _ci_error "Working tree dirty after applying patches in $REPO_DIR: $DIRTY"
  exit 1
fi

echo "Applied patches successfully:"
git -C "$REPO_DIR" log -n "${#PATCHES[@]}" --oneline
