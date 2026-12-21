#!/bin/sh
# Coast Engineering Standards: the checks Xcode Cloud runs before it builds.
#
# Save as ci_scripts/ci_post_clone.sh in the project (Xcode Cloud runs a script of this name
# after it clones the repository) and make it executable: chmod +x ci_scripts/ci_post_clone.sh
#
# It runs the seats of the push gate that need no Xcode build: lint, format, the rules scan and
# the duplicated-code check, over the whole tree. A nonzero exit fails the Xcode Cloud build.
# The build and the tests are the workflow's own Build and Test actions: set them up in the
# workflow, not here.
set -e

cd "$CI_PRIMARY_REPOSITORY_PATH"

# The linters the seats call, from Homebrew when the build machine lacks them.
command -v swiftlint >/dev/null 2>&1 || brew install swiftlint
command -v swift-format >/dev/null 2>&1 || brew install swift-format
# The duplicated-code check: jscpd at the version enforcement/TOOLCHAIN.md pins.
if ! command -v jscpd >/dev/null 2>&1; then
  command -v npm >/dev/null 2>&1 || brew install node
  npm install -g jscpd@5.1.2
fi

# No ref lines on stdin: the seats judge HEAD against an empty upstream, which is the whole tree.
sh .githooks/pre-push --seat lint,format,rules-scan,jscpd < /dev/null
