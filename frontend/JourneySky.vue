<script setup lang="ts">
defineProps<{ scene: string }>()
</script>

<template>
  <Transition name="horizon">
    <div class="view" :key="scene" :data-land="scene" aria-hidden="true"></div>
  </Transition>
</template>

<style>
.view {
  position:fixed;
  inset:0;
  z-index:-1;
  pointer-events:none;
  overflow:hidden;
  background:var(--paper);
}
.view::before,.view::after { content:""; position:absolute; inset:0 }
.view::before {
  background:var(--art,none) var(--focus,center)/cover no-repeat;
  filter:var(--finish,none);
}
.view::after { background:var(--veil,none) }
.view[data-land=start] {
  --art:url('/coast.webp');
  --focus:57% center;
  --veil:linear-gradient(180deg,#fff9ebcc,#fff8ed91 35%,#f5eee34a 58%,transparent 85%),
    radial-gradient(ellipse 57% 37% at 50% 32%,#fff9e9bf,transparent);
}
.view[data-land=discover],.view[data-land=matches] {
  --art:url('/atlas.jpg');
  --finish:sepia(.18) saturate(.68);
  --wash:#faf7eef7;
}
.view:is([data-land=discover],[data-land=matches])::before { inset:-13% -5% -32% }
.view[data-land=style] {
  --art:url('/mist.jpg');
  --focus:center 60%;
  --wash:#f4f7f2f5;
}
.view[data-land=confirm] {
  --art:url('/dusk.jpg');
  --wash:#fcf7f1f5;
}
.view:not([data-land=start],[data-land=result])::before {
  opacity:.58;
  filter:var(--finish,saturate(.72));
}
.view:not([data-land=start],[data-land=result])::after {
  background:
    linear-gradient(90deg,transparent, var(--wash) max(15%,50% - 315px),var(--wash) min(85%,50% + 315px),transparent),
    linear-gradient(var(--wash),transparent 44%,#faf9f287);
}
.view[data-land=result] { background:#f5f5ee }
.horizon-enter-active { transition:opacity .48s ease-out }
.horizon-leave-active { z-index:-2; transition:opacity .48s ease-in }
.horizon-enter-from,.horizon-leave-to { opacity:0 }
@media(prefers-reduced-motion:no-preference) {
  .horizon-enter-active::before { animation:unfold .48s ease-out }
  @keyframes unfold { from { transform:scale(1.035) } }
}
@media(max-width:760px) {
  .view[data-land=start] { --focus:60% center }
  .view[data-land=discover] { --focus:23% center }
  .view:not([data-land=start],[data-land=result])::after {
    background:linear-gradient(180deg,#fffefa88,var(--wash) 19%,var(--wash) 87%,#fffefa99);
  }
}
</style>
