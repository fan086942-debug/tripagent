<script lang="ts">
import {inject, onScopeDispose, provide, type InjectionKey} from 'vue'

type Photo = {src:string; source:string; title:string; author?:string; license?:string}
type Lookup = (date:string,query:string)=>Promise<Photo[]>
const lookupKey:InjectionKey<Lookup>=Symbol('result photos')

// Thumbnail and large preview share the same in-flight lookup, including failures.
// A revision that changes the first stop must never inherit a different place's image.
export function provideDayPhotos(tripId:()=>string|undefined) {
  const requests=new Map<string,{query:string;photos:Promise<Photo[]>}>()
  const pending=new Set<AbortController>()
  onScopeDispose(()=>pending.forEach(controller=>controller.abort()))
  async function fetchPhotos(query:string):Promise<Photo[]> {
    const controller=new AbortController()
    pending.add(controller)
    const timer=window.setTimeout(()=>controller.abort(),9000)
    try {
      const response=await fetch('/api/place-photos?'+query,{signal:controller.signal})
      if(!response.ok) return []
      const data=await response.json()
      return Array.isArray(data)?data:[]
    } catch {
      return []
    } finally {
      clearTimeout(timer)
      pending.delete(controller)
    }
  }
  provide(lookupKey,(date:string,query:string)=>{
    const key=tripId()+'|'+date
    const existing=requests.get(key)
    if(existing) return existing.query===query ? existing.photos : Promise.resolve([])
    const photos=fetchPhotos(query)
    requests.set(key,{query,photos})
    return photos
  })
}
</script>
<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import {Image as ImageIcon} from 'lucide-vue-next'
import type {Item} from './types'

const props=defineProps<{place:Item['place']; country?:string; demo?:boolean;label?:string;date?:string;thumbnail?:boolean}>()
const lookup=inject(lookupKey,null)
const frame=ref<HTMLElement>()
const visible=ref(false)
const choices=ref<Photo[]>([])
const index=ref(0)
const current=computed<Photo|undefined>(()=>{
  if(props.demo && index.value===0){
    const title=props.place.name
    const file=title==='安顺廊桥'?'chengdu':title==='东京塔'?'tokyo':''
    if(props.place.id.startsWith('case-')){
      const key=props.place.id
      return {title,src:'/cases/'+key+'.webp',source:'/case-credits.html#'+key,author:title==='太古里'?'Baycrest - Wikipedia user - CC-BY-SA-2.5':'图片来源'}
    }
    if(file) return {title,src:'/'+file+'-photo.jpg',source:'/credits.html#cover'}
  }
  return choices.value[index.value]
})
const ready=ref(false)
const attribution=computed(()=>{
  const p=current.value
  return p && [p.title,p.author,p.license,'已裁切'].filter(Boolean).join(' · ')
})
watch(frame,(el,_,cleanup)=>{
  if(!el || props.demo || !props.date) return
  if(!('IntersectionObserver' in window)){
    visible.value=true
    return
  }
  const observer=new IntersectionObserver(entries=>{
    if(!entries.some(e=>e.isIntersecting)) return
    visible.value=true
    observer.disconnect()
  },{rootMargin:'180px'})
  observer.observe(el)
  cleanup(()=>observer.disconnect())
})
const query=computed(()=>{
  const {name,id,latitude,longitude,country_code}=props.place
  if(props.demo || !Number.isFinite(latitude) || !Number.isFinite(longitude)) return ''
  return new URLSearchParams({name,id,lat:String(latitude),lon:String(longitude),
    country:country_code || props.country || ''}).toString()
})
watch([visible,query,()=>props.date],async ([show,params,date],_,cleanup)=>{
  if(props.demo) return
  choices.value=[]
  index.value=0
  ready.value=false
  if(!show || !params || !date || !lookup) return
  let stale=false
  cleanup(()=>{stale=true})
  const photos=await lookup(date,params)
  if(!stale) choices.value=photos
})
</script>
<template>
  <div ref="frame" class="first-photo" :class="{ready,thumbnail}">
    <img v-if="current" :key="current.src" :src="current.src" :alt="place.name"
      :loading="demo?'eager':'lazy'" decoding="async" referrerpolicy="no-referrer" @load="ready=true" @error="ready=false;index++">
    <b v-if="label">{{label}}</b>
    <a v-if="current && ready" :href="current.source" :title="attribution"
      :aria-label="'图片来源 · '+attribution" target="_blank" rel="noopener noreferrer">
      <ImageIcon/><template v-if="!thumbnail">{{current.author || current.title}} {{current.license}}</template>
    </a>
  </div>
</template>
