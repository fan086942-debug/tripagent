<script setup lang="ts">
import {ArrowRight} from 'lucide-vue-next'
import {useJourney} from './useJourney'
const {matchingLabel, matches, matchFilter, visibleMatches, ambiguous, acceptName}=useJourney()

</script>
<template>
<section v-if="matches.length">
        <h1 tabindex="-1">{{ambiguous?'你想去哪个地方？':'你想去的是这里吗？'}}</h1>
        <p>你输入了「{{matchingLabel}}」。{{ambiguous?'有多个同名地区，选一个再安排路线。':'以下地名读音或写法相近。'}}</p>
        <input v-if="matches.length>3" aria-label="筛选地区" placeholder="按省、市或县筛选" v-model="matchFilter">
        <div class="suggestions match-list">
          <button v-for="m in visibleMatches" :key="m.name" @click="acceptName(m.name)">
            <span><strong>{{m.label}}</strong><small>{{m.area}}</small></span><ArrowRight/>
          </button>
          <p v-if="!visibleMatches.length">未找到匹配地区，请换个关键词。</p>
        </div>
        <button v-if="!ambiguous" class="textlink" @click="acceptName(matchingLabel)">保留原地名</button>
      </section>
</template>
