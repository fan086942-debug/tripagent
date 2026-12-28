<script setup lang="ts">
import {computed, ref} from 'vue'
import {mapLink,searchLink} from './maps'
import {BedDouble,ArrowLeftRight,MapPin,ChevronDown,Check} from 'lucide-vue-next'
import type {Stay,Settings} from './types'
import type {City} from './useCover'
import {useMapProvider} from './useMapProvider'

const props=defineProps<{stay:Stay,settings:Settings,city:City,day:number,overall?:Stay,busy:boolean}>()
defineEmits<{select:[index:number]}>()
const {provider,providerLabel}=useMapProvider(()=>props.city)
const localMoney=computed(()=>props.stay.allocation)
const current=computed(()=>props.stay.options[props.stay.selected])
const night=computed(()=>Math.min(props.day,localMoney.value.nights-1))
const compare=ref(false)
const yuan=(value:number)=>'¥'+value.toLocaleString('zh-CN')
</script>
<template>
    <section class="stay-panel">
      <div class="stay-title"><BedDouble/>{{overall ? city.name+'住宿' : localMoney.nights?'住宿安排':'当日往返'}}<small v-if="localMoney.nights">{{localMoney.rooms}} 间 · {{localMoney.nights}} 晚</small></div>
      <template v-if="current && current.links[night]">
        <div class="stay-pref">{{stay.target}} · 每间每晚建议不超过 {{yuan(localMoney.per_room)}}</div>
        <strong>{{current.name}}</strong>
        <small>{{current.area_only?'仅为找房范围，未查到具体住宿':current.kind}}</small>
        <a v-if="stay.search && !current.area_only" class="pref-search" :href="searchLink(stay.search,city.name+' '+stay.target,provider)" target="_blank" rel="noopener">未找到同类房源，去{{providerLabel}}搜{{stay.target}} ↗</a>
        <div class="stay-path" :key="current.name+night">
          <span>{{current.links[night].last}} → 住处 · {{current.links[night].back}} km</span>
          <span>住处 → {{current.links[night].next}} · {{current.links[night].out}} km</span>
        </div>
        <small>第 {{night+1}} 晚 · 直线距离，实际交通以地图为准</small>
        <div class="stay-actions">
          <a :href="current.area_only ? searchLink(current.source_url,city.name+' '+stay.target,provider) : mapLink(current,provider)" target="_blank" rel="noopener"><MapPin/>{{providerLabel}}{{current.area_only?'找住宿':''}}</a>
          <button v-if="!overall && stay.options.length>1" :aria-expanded="compare" @click="compare=!compare">{{compare?'收起':'比较住宿'}} <ChevronDown/></button>
        </div>
        <div v-if="compare" class="comparison">
          <button v-for="(o,i) in stay.options" :key="o.name" :disabled="busy" :aria-pressed="i===stay.selected" @click="$emit('select',Number(i))">
            <span>{{o.name}}<small>{{o.area_only?'搜索区域':o.kind}} · 晚间 {{o.links[night].back}} km / 早上 {{o.links[night].out}} km</small></span>
            <Check v-if="i===stay.selected"/>
          </button>
          <small>选择会保存到此版本，不会提交预订。</small>
        </div>
      </template>
      <template v-else-if="city.demo && stay.target && localMoney.nights">
        <strong>{{stay.target}}</strong>
        <small>{{settings.stay}} · 每间每晚预留 {{yuan(localMoney.per_room)}}</small>
      </template>
      <small v-else>{{!localMoney.nights?'当天结束行程，无需预留住宿费。':settings.stay==='已安排'?'住宿已自行安排，房费另计。':'暂未查到住宿位置。'}}</small>
      <div class="travel-modes"><ArrowLeftRight/><div>去程 · {{stay.incoming}}<br>返程 · {{stay.outgoing}}<template v-if="settings.mobility"><br>当地 · {{settings.mobility}}</template></div></div>
    </section>
</template>
