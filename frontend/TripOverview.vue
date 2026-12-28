<script setup lang="ts">
import {computed, ref} from 'vue'
import {BedDouble,ChevronDown,Wallet,TrainFront,Ticket,Utensils,Bus,WalletCards,SlidersHorizontal} from 'lucide-vue-next'
import type {Stay,Settings,BudgetKey} from './types'
import type {City} from './useCover'
const props=defineProps<{stay:Stay,settings:Settings,city:City,overall?:Stay,busy:boolean}>()
defineEmits<{edit:[]}>()
const money=computed(()=>(props.overall || props.stay).allocation)
const parts=computed(()=>{
  const data=money.value
  const categories:[BudgetKey,string,string,typeof Bus][]=[
    ['stay','住宿 '+data.nights+'晚','#092d55',BedDouble],
    ['food','餐饮','#d85b23',Utensils],
    ['local','当地交通','#2679a6',Bus],
    ['fare',props.overall?'城际及往返':'往返交通','#8c72b2',TrainFront],
    ['tickets','景点门票','#33816f',Ticket],
    ['reserve','备用金','#ac8549',WalletCards]
  ]
  const total=categories.reduce((sum,[key])=>sum+data[key],0)
  return categories.filter(([key])=>data[key]>0).map(([key,label,color,icon])=>({
    key,label,color,icon,value:data[key],share:data[key]/total*100
  }))
})
const showBudget=ref(false)
const yuan=(value:number)=>'¥'+value.toLocaleString('zh-CN')
</script>
<template>
    <section class="allocation">
      <h2><Wallet/>预算总览 <span class="budget-days">{{settings.days}} 天 · {{settings.travelers}} 人总计</span></h2>
      <div class="budget-total">
        <strong>{{yuan(settings.budget)}}</strong>
        <span>/ 人均约 {{yuan(Math.round(settings.budget/settings.travelers))}}</span>
      </div>
      <div class="spending spending-labels">
        <div v-for="part in parts" :key="part.key" :style="{'--part':part.color}">
          <component :is="part.icon"/>{{part.label}}
          <span aria-hidden="true"><i :style="{width:part.share+'%'}"/></span>
          <b>{{yuan(part.value)}}</b><small>{{Math.round(part.share)}}%</small>
        </div>
      </div>
      <small v-if="money.intercity">含城际预留 {{yuan(money.intercity)}}，按各段合计。</small>
      <small>建议分配 · {{settings.fare==null?'往返另计':'已含往返'}} · 非实时报价</small>
      <small v-for="msg in money.warnings.filter((s:string)=>!s.includes('大交通另计'))" :key="msg" class="warning">{{msg}}</small>
      <div class="budget-actions">
        <button class="overview-toggle" :aria-expanded="showBudget" @click="showBudget=!showBudget">分配明细 <ChevronDown/></button>
        <button v-if="!city.demo" class="budget-edit" :disabled="busy" @click="$emit('edit')"><SlidersHorizontal/>调整预算</button>
      </div>
      <div v-if="showBudget" class="breakdown">
        <div>每人每天约可用 {{yuan(Math.floor(money.food/settings.travelers/settings.days))}} 吃饭，{{yuan(Math.floor(money.tickets/settings.travelers/settings.days))}} 游览景点。</div>
        <div v-if="money.stay && !overall">住宿按 {{money.rooms}} 间 × {{money.nights}} 晚 × {{yuan(money.per_room)}} 预留。</div>
        <div>按已知费用、出行人数、偏好和交通方式分配。</div>
      </div>
    </section>
</template>
