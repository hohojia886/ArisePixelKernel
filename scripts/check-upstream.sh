#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Resolve the target GrapheneOS Pixel 6.1 commit, its locked common/ack commit,
# and the exact Linux kernel version from Makefile for automated releases.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UPSTREAM_ENV="$SCRIPT_DIR/../upstream.env"

MODE="latest_tag"
BRANCH_OVERRIDE=""
OUTPUT_JSON=0

usage() {
  cat >&2 <<EOF
Usage: $(basename "$0") [--mode <latest_tag|pinned|branch_head>] [--branch <branch>] [--json]

Options:
  --mode <mode>      Source resolution mode (default: latest_tag)
                       latest_tag  - newest tagged YYYYMMDDNN commit on branch (earliest tag if duplicated)
                       pinned      - exact SHAs/tag recorded in upstream.env
                       branch_head - latest commit on branch HEAD (tagged or UTC date + short SHA)
  --branch <branch>  Override PIXEL_KERNEL_BRANCH from upstream.env
  --json             Print resolved metadata as a single JSON object
  -h, --help         Show this help message
EOF
  exit 2
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --mode)   MODE="${2:-}"; shift 2 ;;
    --branch) BRANCH_OVERRIDE="${2:-}"; shift 2 ;;
    --json)   OUTPUT_JSON=1; shift ;;
    -h|--help) usage ;;
    *) echo "ERROR: Unknown argument: $1" >&2; usage ;;
  esac
done

case "$MODE" in
  latest_tag|pinned|branch_head) ;;
  *) echo "ERROR: Invalid --mode '$MODE' (expected latest_tag, pinned, or branch_head)" >&2; exit 2 ;;
esac

if [ ! -f "$UPSTREAM_ENV" ]; then
  echo "ERROR: Missing upstream manifest at $UPSTREAM_ENV" >&2
  exit 1
fi
# shellcheck source=upstream.env
source "$UPSTREAM_ENV"

TARGET_BRANCH="${BRANCH_OVERRIDE:-$PIXEL_KERNEL_BRANCH}"

RESULT_JSON="$(
  python3 - \
    "$MODE" \
    "$PIXEL_KERNEL_PROJECT" \
    "$TARGET_BRANCH" \
    "$PIXEL_KERNEL_TAG" \
    "$PIXEL_KERNEL_SHA" \
    "$COMMON_KERNEL_OWNER_REPO" \
    "$COMMON_KERNEL_SHA" \
    "$ANDROID_RELEASE_LABEL" \
    "$KMI_VERSION" <<'PY'
import datetime
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict

(
    mode,
    pixel_project,
    branch,
    pinned_tag,
    pinned_pixel_sha,
    common_owner_repo,
    pinned_common_sha,
    android_label,
    kmi_version,
) = sys.argv[1:]

TAG_RE = re.compile(r"^(20\d{6})(\d{2})$")
UA = "ArisePixelKernel-CI/1.0"


def http_get_text_with_headers(url: str) -> tuple[str, dict[str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last_exc = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                headers = {k.lower(): v for k, v in resp.headers.items()}
                return resp.read().decode("utf-8"), headers
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(1 << attempt)
                continue
            raise
        except urllib.error.URLError as exc:
            last_exc = exc
            if attempt < 3:
                time.sleep(1 << attempt)
                continue
            raise
    raise SystemExit(f"ERROR: Failed fetching {url}: {last_exc}")


def http_get_text(url: str) -> str:
    body, _ = http_get_text_with_headers(url)
    return body


def http_get_json_with_headers(url: str) -> tuple[object, dict[str, str]]:
    body, headers = http_get_text_with_headers(url)
    return json.loads(body), headers


def http_get_json(url: str):
    return json.loads(http_get_text(url))


def fetch_all_tags(encoded_project: str, max_pages: int = 20) -> list[dict]:
    all_tags: list[dict] = []
    page = 1
    while page <= max_pages:
        tags_url = (
            f"https://gitlab.com/api/v4/projects/{encoded_project}"
            f"/repository/tags?per_page=100&page={page}"
        )
        batch, headers = http_get_json_with_headers(tags_url)
        if not isinstance(batch, list):
            raise SystemExit(f"ERROR: Unexpected tags response payload on page {page}")
        all_tags.extend(batch)
        next_page_raw = headers.get("x-next-page", "").strip()
        if not next_page_raw:
            break
        if not next_page_raw.isdigit():
            raise SystemExit(f"ERROR: Invalid X-Next-Page header: {next_page_raw!r}")
        next_page = int(next_page_raw)
        if next_page <= page:
            break
        page = next_page
    return all_tags


def canonical_date_tag(tag_name: str) -> tuple[str, str]:
    m = TAG_RE.match(tag_name)
    if not m:
        raise SystemExit(f"ERROR: Unexpected upstream tag format: {tag_name!r}")
    yyyymmdd, seq = m.group(1), m.group(2)
    date_tag = yyyymmdd if seq == "00" else f"{yyyymmdd}{seq}"
    display_date = f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"
    return date_tag, display_date


def resolve_common_sha(encoded_project: str, pixel_sha: str) -> str:
    tree_url = (
        f"https://gitlab.com/api/v4/projects/{encoded_project}"
        f"/repository/tree?ref={urllib.parse.quote(pixel_sha, safe='')}&path=common"
    )
    entries = http_get_json(tree_url)
    for entry in entries:
        if entry.get("name") == "ack" and entry.get("type") == "commit":
            sha = entry.get("id", "")
            if re.fullmatch(r"[0-9a-f]{40}", sha):
                return sha
    raise SystemExit(f"ERROR: Could not resolve common/ack submodule commit for {pixel_sha}")


def fetch_kver(owner_repo: str, common_sha: str) -> tuple[str, str]:
    makefile_url = f"https://raw.githubusercontent.com/{owner_repo}/{common_sha}/Makefile"
    txt = http_get_text(makefile_url)
    vals: dict[str, str] = {}
    for line in txt.splitlines():
        for key in ("VERSION", "PATCHLEVEL", "SUBLEVEL"):
            m = re.match(rf"^{key}\s*=\s*(\d+)\s*$", line)
            if m:
                vals[key] = m.group(1)
    if not all(k in vals for k in ("VERSION", "PATCHLEVEL", "SUBLEVEL")):
        raise SystemExit(f"ERROR: Failed parsing kernel version from Makefile at {common_sha}")
    kver = f"{vals['VERSION']}.{vals['PATCHLEVEL']}.{vals['SUBLEVEL']}"
    kmajor = f"{vals['VERSION']}.{vals['PATCHLEVEL']}"
    return kver, kmajor


encoded_project = urllib.parse.quote(pixel_project, safe="")
encoded_branch = urllib.parse.quote(branch, safe="")

if mode == "pinned":
    pixel_sha = pinned_pixel_sha
    common_sha = pinned_common_sha
    upstream_tag = pinned_tag
    date_tag, display_date = canonical_date_tag(upstream_tag)
else:
    commits_url = (
        f"https://gitlab.com/api/v4/projects/{encoded_project}"
        f"/repository/commits?ref_name={encoded_branch}&per_page=50"
    )
    commits = http_get_json(commits_url)
    tags = fetch_all_tags(encoded_project)
    if not commits:
        raise SystemExit(f"ERROR: No commits returned for branch '{branch}' on {pixel_project}")

    tags_by_commit: dict[str, list[str]] = defaultdict(list)
    for t in tags:
        name = t.get("name", "")
        cid = (t.get("commit") or {}).get("id", "")
        if cid and TAG_RE.match(name):
            tags_by_commit[cid].append(name)

    if mode == "latest_tag":
        pixel_sha = ""
        upstream_tag = ""
        for c in commits:
            cid = c.get("id", "")
            if cid in tags_by_commit:
                pixel_sha = cid
                # Pick the earliest tag pointing to this exact commit so OS-only re-tags
                # that keep the same kernel commit do not trigger duplicate builds.
                upstream_tag = sorted(tags_by_commit[cid])[0]
                break
        if not pixel_sha:
            raise SystemExit(
                f"ERROR: No tagged YYYYMMDDNN commit found in the latest 50 commits of '{branch}'"
            )
        date_tag, display_date = canonical_date_tag(upstream_tag)
    else:
        head_commit = commits[0]
        pixel_sha = head_commit["id"]
        if pixel_sha in tags_by_commit:
            upstream_tag = sorted(tags_by_commit[pixel_sha])[0]
            date_tag, display_date = canonical_date_tag(upstream_tag)
        else:
            raw_date = head_commit.get("committed_date", "")
            dt = datetime.datetime.fromisoformat(raw_date.replace("Z", "+00:00")).astimezone(datetime.timezone.utc)
            yyyymmdd = dt.strftime("%Y%m%d")
            display_date = dt.strftime("%Y-%m-%d")
            date_tag = f"{yyyymmdd}-g{pixel_sha[:7]}"
            upstream_tag = pixel_sha[:12]

    common_sha = resolve_common_sha(encoded_project, pixel_sha)

kver, kmajor = fetch_kver(common_owner_repo, common_sha)
release_tag = f"v{kver}-{branch}-{date_tag}"
result = {
    "mode": mode,
    "branch": branch,
    "android_release_label": android_label,
    "kmi_version": kmi_version,
    "upstream_tag": upstream_tag,
    "date_tag": date_tag,
    "display_date": display_date,
    "pixel_sha": pixel_sha,
    "pixel_short": pixel_sha[:12],
    "common_sha": common_sha,
    "common_short": common_sha[:12],
    "kver": kver,
    "kmajor": kmajor,
    "release_tag": release_tag,
    "shusky_zip": f"arise-pixel-kernel-shusky-{branch}-{kver}-{date_tag}.zip",
    "caimito_zip": f"arise-pixel-kernel-caimito-{branch}-{kver}-{date_tag}.zip",
}
print(json.dumps(result))
PY
)"

if [ "$OUTPUT_JSON" -eq 1 ]; then
  printf '%s\n' "$RESULT_JSON"
  exit 0
fi

python3 - "$RESULT_JSON" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
for k, v in data.items():
    print(f"{k}={v}")
PY
