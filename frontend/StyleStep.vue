<script setup lang="ts">
import {ChevronDown} from 'lucide-vue-next'
import {ArrowRight} from 'lucide-vue-next'
import MultiRoute from './MultiRoute.vue'
import InputChips from './InputChips.vue'
import {useJourney} from './useJourney'
const {multi,sideTrips,choices, themeIcons, form, corrections, intro, checkPlaces, hasWishes, wishes, openWishes, reviewMust, replaceMust, toggleTheme}=useJourney()

</script>
<template>
<form @submit.prevent="reviewMust">
        <MultiRoute v-if="multi" :form="form" :side-trips="sideTrips"/>
        <InputChips v-else/>
        <small v-if="!multi && (form.origin || form.return_to)">{{form.origin ? '从'+form.origin+'出发' : ''}} {{form.return_to?'返回'+form.return_to:''}} · 只在{{form.destination}}游玩</small>
        <h1 tabindex="-1"><span class="sr-only">{{form.destination}} · </span>这趟想怎么玩？</h1>
        <div class="tags interests"><button type="button" v-for="(tag,i) in choices" :key="tag" :aria-pressed="form.themes.includes(tag)" @click="toggleTheme(tag)"><component :is="themeIcons[i]"/>{{tag}}</button></div>
        <p class="advice" aria-live="polite">{{intro}}</p>
        <h3>旅行节奏</h3>
        <div class="pace"><button type="button" v-for="p in ['慢游','适中','充实']" :key="p" :aria-pressed="form.pace===p" @click="form.pace=p">{{p}}</button></div>
        <p class="hint">{{form.pace==='慢游'?'晚些出发，多留时间休息。':form.pace==='充实'?'优先游览重点景点，顺路且时间充裕再加一站。':'上午和下午各有重点，晚餐后可就近散步。'}}</p>
        <details ref="wishes" :open="openWishes">
          <summary>地点与步行偏好<small>{{hasWishes?'已填写':'选填'}}</small><ChevronDown/></summary>
          <div v-if="checkPlaces" class="notice" role="alert">目的地已更换，还要保留之前的必去和避开地点吗？
            <div class="tags"><button type="button" @click="checkPlaces=false">保留地点</button>
            <button type="button" @click="form.must=form.avoid='';checkPlaces=false;corrections={}">清空地点</button></div>
          </div>
          <small v-if="multi">可写成「成都：杜甫草堂、重庆：洪崖洞」，分别指定城市。</small>
          <label>必去地点<input v-model="form.must" @input="corrections={}" placeholder="多个地点用顿号分隔"></label>
          <div v-for="(names,original) in corrections" :key="original">
            <small>「{{original}}」是否指下面的景点？也可以保留原名继续。</small>
            <div class="tags"><button type="button" v-for="name in names" :key="name" @click="replaceMust(String(original),name)">{{name}}</button></div>
          </div>
          <div class="fields">
            <label>避开地点<input v-model="form.avoid" placeholder="地点或关键词"></label>
            <label>每日步行上限（公里）<input type="number" min="0" max="40" step=".1" v-model.number="form.walk_limit" placeholder="不限"></label>
          </div>
        </details>
        <div class="actions"><button class="primary">{{checkPlaces?'核对旧地点':Object.keys(corrections).length?'保留原名并继续':'继续'}}<ArrowRight/></button></div>
      </form>
</template>
