<script setup lang="ts">
import {ArrowRight, MapPin, Route} from 'lucide-vue-next'
import {useJourney} from './useJourney'
const {choices, themeIcons, form, suggestions, choose, toggleTheme, region, comparison, acceptRegionRoute}=useJourney()

</script>
<template>
<section>
        <template v-if="comparison.length">
          <h1 tabindex="-1">比较一下，哪座城更适合你？</h1>
          <p>看看各地的玩法，点选一座城市继续规划。</p>
        </template>
        <template v-else-if="region">
          <h1 tabindex="-1">{{region}}，想去哪座城？</h1>
          <p>选一座城市，规划时会一起考虑周边景点。</p>
          <button v-if="suggestions.length>=2" class="combined" type="button" @click="acceptRegionRoute()">
            <Route/><span>一起游览{{suggestions.slice(0,2).map(s=>s.city).join('和')}}</span><ArrowRight/>
          </button>
        </template>
        <template v-else>
          <h1 tabindex="-1">想把时间花在哪儿？</h1>
          <p>挑几个感兴趣的方向，看看哪座城市更合适。</p>
          <div class="tags interests"><button v-for="(tag,i) in choices" :key="tag" :aria-pressed="form.themes.includes(tag)" @click="toggleTheme(tag)"><component :is="themeIcons[i]"/>{{tag}}</button></div>
        </template>
        <div class="suggestions">
          <button v-for="option in suggestions" :key="option.city" @click="choose(option.city)">
            <MapPin/><span class="place-name"><strong>{{option.city}}</strong><small v-if="option.description">{{option.description}}</small></span><ArrowRight/>
          </button>
        </div>
        <form class="manual" @submit.prevent="choose(form.destination)">
          <input id="city" aria-label="自己选城市" placeholder="也可以输入城市、乡镇或村庄" v-model.trim="form.destination" minlength="2" maxlength="100" required>
          <button class="secondary">选这里</button>
        </form>
      </section>
</template>

<style scoped>
.combined { width:100%; text-align:left; padding:12px 14px; margin-bottom:14px; color:var(--teal); background:var(--fog); border-radius:10px }
.combined span { flex:1; overflow-wrap:anywhere }
.combined:is(:hover,:focus-visible) { background:var(--tint) }
</style>
