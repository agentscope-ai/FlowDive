# FlowDive documentation site

VitePress builds the [English](https://agentscope-ai.github.io/FlowDive/) and [Chinese](https://agentscope-ai.github.io/FlowDive/zh/) sites. Each language includes a homepage, a full project overview and ten guides. Search runs locally in the browser.

## Preview locally

Use Node 22.13+ and npm. From the repository root run the following.

```bash
make docs
npm --prefix github-pages run preview
```

Open the displayed localhost URL with the `/FlowDive/` prefix. For a working preview run `npm --prefix github-pages run dev`. Restart after changing source files to regenerate the staged pages.

## Update the site

- Edit [README.md](../README.md) and [README_ZH.md](../README_ZH.md) together. They supply the overviews and the shared content in [home.md.tpl](home.md.tpl), including What, Why, Quick Start and the technical walkthrough. Keep the three Quick Start command blocks identical to those in each language’s installation guide. Keep the same section order in both languages.
- Both READMEs use the same GitHub attachment URL on a line of its own. GitHub renders it as an inline player. The documentation site inserts [DemoPlayer.vue](theme/DemoPlayer.vue) at the `<!-- demo:player -->` marker and serves the video and poster from [docs/demo](../docs/demo/). When the edit changes, update the attachment in both languages, the site assets and the chapter times together.
- The illustrated sections use standalone SVGs in [docs/figure](../docs/figure/). Use the same SVGs in the guides and keep the asset list in [prepare.mjs](prepare.mjs) in sync. Homepage readers can click each diagram to enlarge it.
- Add pages in [routes.mjs](routes.mjs). This inventory drives navigation, the list of published guides, the bilingual `llms.txt` index and the build checks.
- Edit the [English](../docs/guide/en/) and [Chinese](../docs/guide/zh/) Markdown together. Use relative links between guide pages. Links to files at the repository root start with `../../../` and are rewritten to GitHub.
- [prepare.mjs](prepare.mjs) rebuilds the ignored `site/` directory from an explicit selection of sources. Do not place original files in that directory. The site uses a local search index.
- [verify.mjs](verify.mjs) checks the rendered languages, page links, anchors, repository files and assets after each build. Only `site/.vitepress/dist/` is a deployment artifact.

## First public deployment

The [workflow](../.github/workflows/pages.yml) checks builds on pull requests and pushes to main. Upload and deployment require all three conditions below.

1. The repository is public.
2. The event is a push to main or a manual run on main.
3. The repository Actions variable `PAGES_ENABLED` is set to `true`.

After the [launch review](../docs/open-source-todo.md), choose **Settings → Pages → Build and deployment → GitHub Actions**. Restrict the `github-pages` environment to main. Set the variable under **Settings → Secrets and variables → Actions → Variables**. Run **Actions → Documentation → Run workflow** on main.

Use the URL reported by the deployment. Check both languages, local search, the animation, mobile navigation and a direct load of `/FlowDive/zh/workflow.html`. Confirm that the repository homepage and documentation badges resolve to the deployed site.

## Rollback

Set `PAGES_ENABLED` to `false` to stop future deployments. The last site remains live. To restore a known good build, revert the documentation change on main through review, re-enable the variable and run the workflow. If content must disappear immediately, unpublish the site from Pages settings.
