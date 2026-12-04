#!/usr/bin/env bash
# The wheel in dist/ must ship exactly the tracked files of the package, minus
# the paths excluded on purpose below: this catches missing package data and
# stray files (caches, untracked files) alike.
# Used by `make build-check` and by .github/workflows/release.yml.
set -euo pipefail

pkg=codenerix_payments

# Tracked but not shipped, as in every release so far; keep in step with the
# wheel `exclude` in pyproject.toml
excluded=(
    codenerix_payments/redsys_real.wsdl
    codenerix_payments/redsys_test.wsdl
)

# Without its tools the comparison below would see two empty lists and pass
for tool in git unzip; do
    command -v "$tool" >/dev/null 2>&1 || { echo "ERROR: $tool not found" >&2; exit 1; }
done

shopt -s nullglob
wheels=(dist/*.whl)
if [[ "${#wheels[@]}" -ne 1 ]]; then
    echo "ERROR: expected one wheel in dist/, found ${#wheels[@]}" >&2
    exit 1
fi

tracked=$(git ls-files "$pkg") || { echo "ERROR: git ls-files failed" >&2; exit 1; }
if [[ -z "$tracked" ]]; then
    echo "ERROR: git ls-files lists no file under $pkg" >&2
    exit 1
fi

# A stale exclusion would hide nothing and mean this list no longer matches
# pyproject.toml, so each excluded path must still be tracked
for path in "${excluded[@]}"; do
    if ! printf '%s\n' "$tracked" | grep -qxF -- "$path"; then
        echo "ERROR: excluded path $path is not tracked; update this script and pyproject.toml" >&2
        exit 1
    fi
done
expected=$(printf '%s\n' "$tracked" | grep -vxF -f <(printf '%s\n' "${excluded[@]}"))

listing=$(unzip -Z1 "${wheels[0]}") || { echo "ERROR: could not list ${wheels[0]}" >&2; exit 1; }
# grep exits 1 when it selects nothing (an empty listing, caught by the diff);
# any other status is an error
shipped=$(printf '%s\n' "$listing" | LC_ALL=C grep -a -v '\.dist-info/') || {
    rc=$?
    if [[ "$rc" -ne 1 ]]; then
        echo "ERROR: grep failed with status $rc" >&2
        exit 1
    fi
}

# "-" lines: expected but missing from the wheel; "+" lines: in the wheel but not expected
if ! diff -u --label "git ls-files $pkg (minus exclusions)" --label "${wheels[0]}" \
    <(printf '%s\n' "$expected" | LC_ALL=C sort) \
    <(printf '%s\n' "${shipped:-}" | LC_ALL=C sort); then
    echo "ERROR: the wheel does not ship exactly the tracked files of $pkg" >&2
    exit 1
fi

echo "OK: the wheel ships the $(printf '%s\n' "$expected" | wc -l) tracked files of $pkg (${#excluded[@]} excluded on purpose)"
