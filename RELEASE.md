# Maintaining the 5ur fork

## Install or roll back

Choose a [published release](https://github.com/5ur/secops-wrapper/releases).
In an empty directory, with the intended virtual environment active, download
its wheel and checksum. Use the same steps with an earlier tag to roll back.

```sh
gh release download 'v0.44.2+5ur.1' --repo 5ur/secops-wrapper --pattern '*.whl' --pattern SHA256SUMS &&
shasum -a 256 -c SHA256SUMS &&
python -m pip install ./*.whl &&
python -m pip check &&
secops --version
```

Stop on any error. Keep the existing environment until the candidate works.
The checksum verifies download integrity. Use the release commit for source
verification. A fresh checkout of that commit and Python 3.13 can rebuild
the wheel using the [build steps](.github/workflows/fork.yml) and the hashed
[build dependencies](.github/build.txt).

## Bring in Google changes

[Google upstream](https://github.com/5ur/secops-wrapper/actions/workflows/upstream.yml)
checks daily for commits missing from this fork. It only compares history.
New commits produce a warning and a review link in the run summary. Check
the summary even on green runs. A failed comparison needs investigation.
Review the linked changes and any new dependencies, permissions and workflows
before pushing code. Keep fork automation and the downstream version policy.

From a clean checkout with `origin` pointing to 5ur and `upstream` to
`https://github.com/google/secops-wrapper.git`, fetch both main branches.
Start a short-lived branch at `origin/main`. Preview conflicts with
`git merge-tree --write-tree HEAD upstream/main`. Merge the reviewed Google
tip with `git merge --no-ff --no-commit upstream/main` and inspect the
result before committing. Preserve both parents. Avoid squash, rebase or
a mirror sync on the maintained branch.

## Publish

Set `version` in `pyproject.toml` to the Google base version plus
`+5ur.N`. Increment N for each release of that base. Push the candidate branch.
[CI](.github/workflows/fork.yml) builds one wheel and tests that wheel
without live credentials. After **Verified wheel** passes, fast-forward
main to the tested commit. If main moved, merge it into the candidate and
test again.

On main, CI publishes a new version to GitHub Releases and leaves published
versions unchanged. It never uploads to PyPI. Verify the release tag targets
the intended commit and the downloaded wheel matches the tested artifact.
If a draft or tag is left by an interrupted upload, inspect it before retrying.
