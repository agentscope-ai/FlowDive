# Open-source launch checklist

Track release work here. The [product roadmap](../ROADMAP.md) covers correctness issues. See [desktop experiments](../ROADMAP.md#desktop-experiments) for individual results.

## What to adapt from ReMe

The comparison uses the local ReMe checkout at `d7805534` and FlowDive at `3636d16` before release preparation.

| Area | ReMe | FlowDive before preparation | Decision |
| --- | --- | --- | --- |
| First visit | Bilingual landing pages, animated overview, project links | Two READMEs and a screenshot | Show one concrete task across the desktop, background work and memory. Keep the first run short. |
| Documentation | VitePress, content generation, search, link validation | Chinese engineering notes in the repository | Publish a bilingual user guide from Markdown. Keep detailed implementation and experimental evidence accessible separately. |
| Distribution | Several independent packages and releases | A Mac development bundle and an optional Linux plugin | Verify source installation and the bundle first. Do not promise an installer or publish packages yet. |
| Automation | Separate workflows for docs, packages, CI, deployment and updates | Local Make targets | Run offline tests and build the site on pull requests. Restrict deployment to the public default branch. |
| Contributions | Contributor guides, issue forms, pull request template | No standard intake | Collect reproducible examples without private screens, keys or transcripts. |

## Before publishing the repository

- [x] Provide English and Chinese entry points, a transparent animated overview, and a text-only first task.
- [x] Verify installation from a clean Python environment with no sibling checkouts. Make local model imports explicit.
- [x] Provide bilingual documentation, search, project-relative links, mobile layouts and a local preview command.
- [x] Check the agent, optional plugin, native Mac loop and documentation on a clean candidate.
- [x] Add issue forms, a pull request checklist, contributor guides, a private reporting process and dependency updates.
- [ ] Resolve the [P0 issues](../ROADMAP.md) and rerun the stale-result and failed-summary scenarios.
- [ ] Review the entire Git history, including old revisions, examples, model replies, logs, screenshots and author metadata. Remove private material before changing visibility. Rotate any exposed credentials. A clean current checkout alone is insufficient.
- [ ] Review third-party notices, sample data permissions, product names, icons and speech-model redistribution terms. Keep weights out of source archives.
- [ ] Confirm a monitored private reporting channel, repository permissions, branch rules, required checks and Actions spending limits.
- [ ] Repeat first-run tests on a clean Mac, including denied permissions, a display change, stopping input and reopening a session.

### Local verification on 2026-12-30

A clean checkout with a fresh Python 3.12 environment passed 753 Python tests and the application build. Of 72 Swift tests, 69 passed and three skipped. The documentation build checked 11 HTML files including the error page. Browser checks covered English and Chinese search, widths from 320 to 1250 pixels, dark mode and reduced motion. The [Word and purchase form recordings](../scripts/README.md) used DeepSeek V4.1 Flash in the foreground and Qwen3.8 Max in the background. Verification read the saved Word file and checked the original text and table. The purchase form recorded one save and zero submissions. Public deployment and unrestricted desktop and voice checks remain pending.

## At launch

- [ ] Obtain explicit approval to make the repository public. Verify the default branch and inspect the anonymous clone.
- [ ] Follow the [Pages launch procedure](../github-pages/README.md). Check the project URL, both languages, search, images, deep links and a phone viewport.
- [ ] Set the repository homepage to the verified site. Use “A native macOS assistant that controls the desktop one step at a time while background agents work on longer tasks” as the description.
- [ ] Add relevant topics such as `macos`, `swift`, `python`, `computer-use`, `voice-assistant` and `context-management`. Enable private vulnerability reporting and check issue forms as a new contributor.
- [ ] Review the [release notes](../CHANGELOG.md), agree on a tag and publish only tested artifacts. Document known limitations and rollback instructions.

## After launch

- [ ] Triage initial installation reports, assign maintainers and set a dependency update cadence.
- [ ] Decide whether to distribute a signed, notarized universal Mac build. Verify the Python runtime, bundled licenses, checksums, clean installation, updates and removal before offering a download.
- [ ] Evaluate package publication, release provenance, static analysis and accessibility testing as separate follow-ups. Keep chargeable live tests opt-in.
