Real Bitbucket Cloud payloads, fetched 2026-12-15 with the provider's own
transport from a merged pull request, cut to the fields the provider reads. The
workspace, repository and PR title are replaced by placeholders (`ws/repo`,
`[TT-0000] ...`): the structure, the state values and the commit hashes are real.
Worth knowing: the PR payload carries 12-character commit hashes
(`source.commit.hash`, `merge_commit.hash`), not full SHAs.
