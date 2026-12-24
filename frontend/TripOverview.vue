<script setup lang="ts">
import {computed, ref} from 'vue'
import {mapLink,searchLink} from './maps'
import {BedDouble,ArrowLeftRight,MapPin,ChevronDown,Wallet,Check} from 'lucide-vue-next'
import type {Stay,Settings,BudgetKey} from './types'
import type {City} from './useCover'
import {useMapProvider} from './useMapProvider'
const {provider,providerLabel}=useMapProvider(()=>props.city)
const props=defineProps<{stay:Stay,settings:Settings,city:City,day:number,overall?:Stay,busy:boolean}>()
defineEmits<{select:[index:number]}>()
const money=computed(()=>(props.overall || props.stay).allocation)
const localMoney=computed(()=>props.stay.allocation)
const current=computed(()=>props.stay.options[props.stay.selected])
const night=computed(()=>Math.min(props.day,localMoney.value.nights-1))
const parts=computed(()=>([
  ['stay','住宿','#28736e'],['food','餐饮','#df7948'],['tickets','景点','#d8aa43'],
  ['local','当地交通','#527aa0'],['fare',props.overall?'城际及往返':'往返','#8d7298'],['reserve','备用金','#a4ad96']
] as [BudgetKey,string,string][]).filter(([key])=>money.value[key]>0))
const bars=computed(()=>{
  const total=parts.value.reduce((sum,[key])=>sum+money.value[key],0)
  let offset=0
  return parts.value.map(([key,,background])=>{
    const share=money.value[key]/total
    const transform='translateX('+offset*100+'%) scaleX('+share+')'
    offset+=share
    return {key,background,transform}
  })
})
const showBudget=ref(false), compare=ref(false)
const yuan=(value:number)=>'¥'+value.toLocaleString('zh-CN')
</script>
<template>
  <aside class="summary-pane">
    <section class="allocation">
      <button class="overview-toggle" :aria-expanded="showBudget" @click="showBudget=!showBudget">
        <Wallet/>全团预算 <strong>{{yuan(settings.budget)}}</strong><ChevronDown/>
      </button>
      <div class="spending" aria-hidden="true"><span v-for="bar in bars" :key="bar.key" :style="{background:bar.background,transform:bar.transform}"/></div>
      <div class="spending-labels">
        <span v-for="[key,label,color] in parts" :key="key"><i :style="{background:color}"/>{{label}} <b>{{yuan(money[key])}}</b></span>
      </div>
      <small v-if="money.intercity">含城际预留 {{yuan(money.intercity)}}，按各段合计。</small>
      <small>建议分配 · {{settings.fare==null?'往返另计':'已含往返'}} · 不是实时报价</small>
      <div v-if="showBudget" class="breakdown">
        <div>每人每天约可用 {{yuan(Math.floor(money.food/settings.travelers/settings.days))}} 吃饭，{{yuan(Math.floor(money.tickets/settings.travelers/settings.days))}} 游览景点。</div>
        <div v-if="money.stay && !overall">住宿按 {{money.rooms}} 间 × {{money.nights}} 晚 × {{yuan(money.per_room)}} 预留。</div>
        <div>按已知费用、出行人数、偏好和交通方式分配。</div>
      </div>
      <small v-for="msg in money.warnings.filter((s:string)=>!s.includes('大交通另计'))" :key="msg" class="warning">{{msg}}</small>
    </section>
    <section class="stay-panel">
      <div class="stay-title"><BedDouble/>{{overall ? city.name+'住宿' : money.nights?'住宿安排':'当日往返'}}<small v-if="localMoney.nights">{{localMoney.rooms}} 间 · {{localMoney.nights}} 晚</small></div>
      <template v-if="current">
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
      <small v-else>{{!localMoney.nights?'当天结束行程，无需预留住宿费。':settings.stay==='已安排'?'住宿已自行安排，房费另计。':'暂未查到住宿位置。'}}</small>
      <div class="travel-modes"><ArrowLeftRight/><div>去程 · {{stay.incoming}}<br>返程 · {{stay.outgoing}}<template v-if="settings.mobility"><br>当地 · {{settings.mobility}}</template></div></div>
    </section>
  </aside>
</template>
