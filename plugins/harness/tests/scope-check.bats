#!/usr/bin/env bats

setup() {
  SCRIPT="${BATS_TEST_DIRNAME}/../scripts/scope-check.py"
  REPO="${BATS_TEST_TMPDIR}/repo"
  mkdir -p "$REPO/src/app" "$REPO/docs"
  git -C "$REPO" init -q
  git -C "$REPO" config user.email test@example.com
  git -C "$REPO" config user.name Test
  printf 'a\n' > "$REPO/src/app/main.py"
  printf 'b\n' > "$REPO/docs/Guide.md"
  printf 'c\n' > "$REPO/README.md"
  git -C "$REPO" add -A
  git -C "$REPO" commit -qm base
  BASE="$(git -C "$REPO" rev-parse HEAD)"
}

@test "a commit that stays inside the allowed directory passes" {
  printf 'a2\n' > "$REPO/src/app/main.py"
  printf 'new\n' > "$REPO/src/app/util.py"
  git -C "$REPO" add -A
  git -C "$REPO" commit -qm work

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --target HEAD --allow src/app/

  [ "$status" -eq 0 ]
  [ "$output" = "SCOPE_STATE=inside" ]
}

@test "a stray edit, deletion, and untracked file are each named in the working tree" {
  printf 'a2\n' > "$REPO/src/app/main.py"
  printf 'c2\n' > "$REPO/README.md"
  rm "$REPO/docs/Guide.md"
  printf 'x\n' > "$REPO/notes.txt"

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow ./src/app

  [ "$status" -eq 1 ]
  [ "${lines[0]}" = "SCOPE_STATE=outside" ]
  [ "${lines[1]}" = "outside: README.md" ]
  [ "${lines[2]}" = "outside: docs/Guide.md" ]
  [ "${lines[3]}" = "outside: notes.txt" ]
  [ "${#lines[@]}" -eq 4 ]
}

@test "a rename out of the allowed path counts against both paths" {
  git -C "$REPO" mv docs/Guide.md src/app/Guide.md
  git -C "$REPO" commit -qm move

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --target HEAD --allow src/app

  [ "$status" -eq 1 ]
  [[ "$output" == *"outside: docs/Guide.md"* ]]
  [[ "$output" != *"outside: src/app/Guide.md"* ]]
}

@test "absolute paths, exact files, globs, and the repository root are accepted" {
  printf 'a2\n' > "$REPO/src/app/main.py"
  printf 'b2\n' > "$REPO/docs/Guide.md"
  printf 'c2\n' > "$REPO/README.md"

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow "$REPO/src" --allow README.md --allow 'docs/*.md'
  [ "$status" -eq 0 ]

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow .
  [ "$status" -eq 0 ]
}

@test "an allowed path outside the repository, a bad ref, or no allow list is a usage error" {
  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow "${BATS_TEST_TMPDIR}"
  [ "$status" -eq 2 ]
  [[ "$output" == *"outside the repository"* ]]

  run "$SCRIPT" --repo "$REPO" --base no-such-ref --allow src
  [ "$status" -eq 2 ]
  [[ "$output" == *"SCOPE_STATE=failed"* ]]

  run "$SCRIPT" --repo "$REPO" --base "$BASE"
  [ "$status" -eq 2 ]
}

@test "a single star stays within one path segment and a double star spans depth" {
  mkdir -p "$REPO/src/app/deep"
  printf 'x\n' > "$REPO/src/app/deep/secret.py"

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow 'src/*.py' --allow 'src/app/*.py'
  [ "$status" -eq 1 ]
  [ "${lines[1]}" = "outside: src/app/deep/secret.py" ]

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow 'src/**/*.py'
  [ "$status" -eq 0 ]
}

@test "an empty allowed path is refused instead of allowing everything" {
  printf 'c2\n' > "$REPO/README.md"

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow ''

  [ "$status" -eq 2 ]
  [[ "$output" == *"an allowed path is empty"* ]]
}

@test "a carriage return in a file name is kept, not turned into a newline" {
  name="$(printf 'docs/a\rb.md')"
  printf 'x\n' > "$REPO/$name"

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow "$(printf 'docs/a\nb.md')"

  [ "$status" -eq 1 ]
  [[ "$output" == *"SCOPE_STATE=outside"* ]]
}

@test "a relative allowed path with dot segments is normalized, and escaping the repository is refused" {
  printf 'a2\n' > "$REPO/src/app/main.py"

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow src/app/../app
  [ "$status" -eq 0 ]

  run "$SCRIPT" --repo "$REPO" --base "$BASE" --allow src/../../elsewhere
  [ "$status" -eq 2 ]
  [[ "$output" == *"outside the repository"* ]]
}

@test "a repository whose name ends in a newline is checked, not its sibling" {
  odd=$'odd\n'
  mkdir -p "${BATS_TEST_TMPDIR}/$odd" "${BATS_TEST_TMPDIR}/odd"
  git -C "${BATS_TEST_TMPDIR}/odd" init -q
  target="${BATS_TEST_TMPDIR}/$odd"
  git -C "$target" init -q
  git -C "$target" config user.email test@example.com
  git -C "$target" config user.name Test
  printf 'a\n' > "$target/kept.txt"
  git -C "$target" add -A
  git -C "$target" commit -qm base
  base="$(git -C "$target" rev-parse HEAD)"
  printf 'x\n' > "$target/stray.txt"

  run "$SCRIPT" --repo "$target" --base "$base" --allow kept.txt

  [ "$status" -eq 1 ]
  [[ "$output" == *"outside: stray.txt"* ]]
}
