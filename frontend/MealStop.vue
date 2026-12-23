<script setup lang="ts">
import {computed} from 'vue'
import {Utensils} from 'lucide-vue-next'
const props=defineProps<{food:any, title:string, start:number, end:number}>()
const pick=computed(()=>props.food.recommended)
const others=computed(()=>(props.food.matches || []).filter((row:any)=>row.name!==pick.value?.name))
function clock(t:number) {
  return String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0')
}
</script>

<template>
  <article class="meal-stop">
    <div class="meal-title"><Utensils/>{{title}} · {{clock(start)}} – {{clock(end)}}
      <span v-if="food.per_person!=null">{{food.per_person ? '建议每人 ¥'+food.per_person : '餐费额度不足'}}</span>
    </div>
    <strong>{{pick?.name || food.area}}</strong>
    <div v-if="pick?.dish">到店可问问有没有{{pick.dish}}</div>
    <div v-else-if="food.source_url">{{pick?'本地可尝 · ':'当地特色 · '}}{{food.dishes}}</div>
    <div v-else>{{food.dishes}}</div>
    <small v-if="pick?.walk">{{food.home_first?'先回住处。':''}}从{{food.from_name}}步行约 {{pick.walk}} 分钟<template v-if="food.towards">，餐后前往{{food.towards}}</template>。</small>
    <small v-else>{{food.tip}}</small>
    <small v-if="pick">菜品、营业时间和实际价格请向店家确认。</small>
    <details v-if="others.length || food.source_url" class="meal-more">
      <summary>{{others.length?(pick?'备选餐馆':'附近餐馆'):'菜品参考'}}</summary>
      <small v-for="row in others" :key="row.source_url">{{row.name}} · 距{{food.from_name}}直线 {{row.km}} km</small>
      <a v-if="food.source_url" :href="food.source_url" target="_blank" rel="noopener">查看地方美食资料</a>
    </details>
  </article>
</template>

<style scoped>
.meal-title {flex-wrap:wrap}
.meal-title span {margin-left:auto;font-weight:500}
.meal-more {border-top:1px solid #e7d4bd;padding-top:8px;margin-top:9px}
.meal-more summary {font-size:.85rem;color:#80501e;cursor:pointer}
.meal-more small {display:block}
</style>
