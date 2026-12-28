#!/usr/bin/env bash
# Clean-install check: takes lab as a stranger would (fresh HOME, empty folder, bare PATH, nothing from this
# checkout). lab is a docs repo with no release: what a stranger gets is the default branch, so that is what
# this fetches. It proves the README's clone line names this repo, every relative link in every Markdown file
# resolves, every experiment is listed in the README table and has its own README, every folded repo says where
# it came from and carries a licence, and the first run the README names works. A repo that cannot be fetched
# is a failure, never a skip.
set -euo pipefail

repo=Egoushka/lab
name=lab

if [[ -z "${OUTSIDER_CLEAN:-}" ]]; then
  self="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
  work=$(mktemp -d)
  mkdir -p "$work/home" "$work/cwd" "$work/tmp"
  cd "$work/cwd"
  exec env -i HOME="$work/home" TMPDIR="$work/tmp" PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin \
    OUTSIDER_CLEAN=1 OUTSIDER_WORK="$work" bash "$self"
fi
trap 'rm -rf "$OUTSIDER_WORK"' EXIT

step() { printf '\n== %s\n' "$*"; }
die() { printf 'OUTSIDER-FAIL: %s\n' "$*" >&2; exit 1; }
command -v curl >/dev/null || die "curl is not on the bare PATH"
command -v tar >/dev/null || die "tar is not on the bare PATH"

step "fetch the default branch of $repo"
mkdir -p "$HOME/src"
curl -fsSL "https://github.com/$repo/archive/HEAD.tar.gz" -o "$HOME/archive.tar.gz" || die "cannot download $repo: a stranger could not either"
tar -xzf "$HOME/archive.tar.gz" -C "$HOME/src" --strip-components=1
cd "$HOME/src"

step "README names the clone line and a licence"
grep -Eq "git clone (--[a-z-]+(=| )([0-9]+ )?)*https://github.com/$repo" README.md || die "README has no 'git clone https://github.com/$repo' line"
[[ -f LICENSE ]] || die "no LICENSE"

step "every relative Markdown link resolves"
checked=0
while IFS= read -r file; do
  dir=$(dirname "$file")
  while IFS= read -r target; do
    path=${target%%#*}
    [[ -n "$path" ]] || continue
    [[ -e "$dir/$path" ]] || die "$file links $target, which is not in the repo"
    checked=$((checked + 1))
  done < <(grep -o ']([^)]*)' "$file" | sed 's/^](\(.*\))$/\1/' | grep -v -E '^(https?:|mailto:|#)' || true)
done < <(find . -name '*.md' -not -path './node_modules/*' -not -path '*/node_modules/*' | sort)
echo "$checked links"

step "every experiment is in the README table and has its own README"
for dir in experiments/*/; do
  exp=$(basename "$dir")
  [[ -f "$dir/README.md" ]] || die "$exp has no README.md"
  grep -q "(experiments/$exp/)" README.md || die "README does not list experiments/$exp"
  echo "ok   $exp"
done

step "every folded repo says where it came from"
for dir in $(grep -o '(\([a-z0-9-]*\)/)' README.md | tr -d '()/' | grep -v '^experiments$' | sort -u); do
  [[ -d "$dir" ]] || continue
  [[ -f "$dir/FOLDED-FROM.md" ]] || die "$dir has no FOLDED-FROM.md"
  [[ -f "$dir/LICENSE" ]] || die "$dir has no LICENSE"
  [[ -f "$dir/README.md" ]] || die "$dir has no README.md"
  echo "ok   $dir"
done

step "first run from the README"
command -v python3 >/dev/null || die "python3 is not on the bare PATH, and the README's first run needs it"
grep -q 'python3 joules/joules.py --help' README.md || die "README does not name the first run 'python3 joules/joules.py --help'"
python3 joules/joules.py --help >/dev/null || die "python3 joules/joules.py --help failed"
echo "joules --help ok"
if command -v cargo >/dev/null; then
  grep -q 'cargo run -- check examples/retry.plan' README.md || die "README does not name 'cargo run -- check examples/retry.plan'"
  (cd plans && cargo run -q -- check examples/retry.plan) || die "plans check examples/retry.plan failed"
  echo "plans check ok"
else
  echo "plans check not run: cargo is not on the bare PATH"
fi

echo
echo "OUTSIDER-OK: $name: clone, links, experiments and first run work from the default branch"
