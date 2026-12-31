---
layout: page
pageClass: flow-home
title: {{title}}
description: {{headline}}
diagrams: {{diagrams}}
---

<main class="product">
  <section class="hero frame">
    <div class="intro">
      <img class="wordmark" src="/flowdive.svg" alt="FlowDive">
      <h1>{{slogan}}</h1>
      <p>{{headline}}</p>
      <div class="actions">
        <a href="#install">{{quick}}</a>
        <a href="#demo"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path fill="currentColor" stroke="none" d="M9 7v10l8-5Z"/></svg>{{watch}}</a>
      </div>
      <div class="requirements">
        <span><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4m-5 0h10"/></svg>macOS 14+</span>
        <span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/></svg>Swift 5.10+</span>
        <span><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="4" width="20" height="16" rx="3"/><path d="m6 9 3 3-3 3m6 0h5"/></svg>Python 3.12+</span>
      </div>
    </div>
    <HeroDesktop />
  </section>

<div class="vp-doc">
<section class="band">
<div class="frame show">

## {{movieTitle}} {#demo}

{{demo}}

</div>
</section>

<section class="frame features">
<div>

{{what}}

[{{overview}} →](./overview.html)

</div>
<div>

{{why}}

</div>
</section>

<section class="band">
<div class="frame install">

## {{quick}} {#install}

{{setup}}

</div>
</section>

<section class="frame architecture">

{{design}}

<DiagramGallery />

</section>

<section class="band">
<div class="frame docs">

## {{docs}} {#docs}

<div class="directory">
{{links}}
</div>

<footer>

[{{contribute}}]({{guideURL}}) · [GitHub]({{project}}) · [Apache 2.0]({{license}})

</footer>
</div>
</section>
</div>
</main>
