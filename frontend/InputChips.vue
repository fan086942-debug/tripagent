<script setup lang="ts">
import {ref} from 'vue'
import {Pencil} from 'lucide-vue-next'
import {useJourney} from './useJourney'
const {form,minDate,refreshDate,explore,region}=useJourney()
const fields=[
  {key:'days',label:'旅行天数',unit:'天',max:15},
  {key:'travelers',label:'同行人数',unit:'人',max:12},
  {key:'budget',label:'全团预算',unit:'',max:1000000}
] as const
const editing=ref('')
function edit(key:string){editing.value=editing.value===key?'':key}
</script>
<template>
  <section class="input-chips" aria-label="修改出行信息">
    <div class="quick">
      <button type="button" @click="explore(region)">{{form.destination}} <Pencil/></button>
      <button type="button" v-for="f in fields" :key="f.key" :aria-expanded="editing===f.key" @click="edit(f.key)">{{form[f.key]?(f.key==='budget'?'¥':'')+form[f.key]+f.unit:f.label}}</button>
      <button type="button" :aria-expanded="editing==='start'" @click="edit('start')">{{form.start||'出发日期'}}</button>
    </div>
    <template v-for="f in fields" :key="f.key">
      <label v-if="editing===f.key">{{f.label}}<input type="number" min="1" :max="f.max" v-model.number="form[f.key]" @change="f.key==='travelers' && (form.rooms=Math.ceil(form.travelers/2))"></label>
    </template>
    <label v-if="editing==='start'">出发日期<input type="date" :min="minDate" @focus="refreshDate" v-model="form.start"></label>
  </section>
</template>
