#!/usr/bin/env bash
# Tell search engines which public pages differ between two releases in the
# site bucket. Used after the live switch by deploy-to-aws.yml and rollback.yml.
#
# Usage: announce_changes.sh <old-origin-path> <new-origin-path>
# Origin paths look like /releases/<sha>. Needs S3_BUCKET_NAME.
set -euo pipefail

old_path="$1"
new_path="$2"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
mkdir "${work}/old" "${work}/new"

fetch() {
  aws s3 sync "s3://${S3_BUCKET_NAME}$1" "$2" --exclude "*" --include "*.html" --include "*.txt" --only-show-errors
}

fetch "${new_path}" "${work}/new"
if [ -n "${old_path}" ]; then
  fetch "${old_path}" "${work}/old"
fi
python3 src/indexnow.py "${work}/new" "${work}/old"
