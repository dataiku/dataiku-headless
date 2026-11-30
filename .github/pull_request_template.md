<!--
Keep the PR small: one claim, one reviewable change. Fill every section; write
"n/a" with a reason rather than deleting one. Do not paste instance URLs,
project keys, credentials or customer names anywhere in this description.
-->

## Scope

- **Target branch:** <!-- Feature/fix: release/X.Y.Z; release: main. See RELEASE.md. -->
- **Issue / RFC:** #
- **Architecture fit:** <!-- How does this change fit the existing architecture and contribution guidelines? See CODING_STANDARDS_AND_STRUCTURE.md. -->

## Claim

<!-- One sentence: what a user or agent can do after this PR that they could not before, or what was wrong and is now right. -->

## Change

<!-- What changed and why, in a few bullets. Name added, removed or renamed tools. -->

## Proof

<!-- Live verification on a real Dataiku instance is required for changes affecting runtime behavior. Unit tests supplement live verification; they do not replace it. Changes that do not affect runtime behavior (e.g. documentation-only updates) may mark live verification "n/a" with a reason and describe the relevant checks instead. -->

- **Tests:** <!-- focused tests added or changed; each new regression test fails without the fix -->
- **Live verification:** <!-- verdict and checks in your own words, Dataiku version and node type only. No host, project key, object name, count or output from the instance. If required verification was not run, explain why. -->
- **Not exercised:** <!-- anything the claim covers that was not run live, with the reason -->

## Risk

<!-- What could break for existing users, tool-description size impact, and how to roll back. -->

## Checklist

- [ ] Follows the **PR Checklist** in `CODING_STANDARDS_AND_STRUCTURE.md`
- [ ] Title is a Conventional Commit (`type(scope): subject`)
- [ ] One claim; split anything unrelated into its own PR
