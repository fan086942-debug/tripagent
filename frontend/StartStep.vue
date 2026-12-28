<script setup lang="ts">
import {onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowRight,ArrowUpRight,MapPin,Search,Pause,Play} from 'lucide-vue-next'
import {useJourney} from './useJourney'
import './home.css'
import {motion} from 'motion-v'

const {composer,parse,prompt,error}=useJourney()
const scenes=[
  {image:'palace-snow',title:'故宫博物院 · 北京',tag:'雪'},
  {image:'lujiazui-night',title:'陆家嘴 · 上海',tag:'夜景'},
  {image:'futian-dusk',title:'福田 · 深圳',tag:'天际线'}
]
const examples=[['成都','安顺廊桥','chengdu','锦江河畔 · 熊猫基地 · 杜甫草堂'],['东京','东京塔','tokyo','东京塔 · 浅草寺 · 明治神宫']]
const current=ref(0), requested=ref(0), failed=ref(new Set<number>())
const available=ref(new Set([0]))
const cases=ref<HTMLElement>()
const showCases=ref(false)
const broken=ref(new Set<string>())
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
const paused=ref(reduced.matches), inView=ref(true)
let timer:number, observer:IntersectionObserver|undefined
const syncMotion=()=>{paused.value=reduced.matches}
function schedule(){
  clearTimeout(timer)
  if(!paused.value && !document.hidden && inView.value && failed.value.size<scenes.length-1)
    timer=window.setTimeout(()=>select(current.value+1),8500)
}
function select(index:number){
  const id=(index+scenes.length)%scenes.length
  if(failed.value.has(id)){
    if(failed.value.size<scenes.length) select(id+1)
    return
  }
  requested.value=id
  if(available.value.has(id)) current.value=id
  else available.value.add(id)
  schedule()
}
function unavailable(id:number){
  failed.value.add(id)
  if(requested.value===id) select(id+1)
}
watch([paused,inView],schedule)
onMounted(()=>{
  reduced.addEventListener('change',syncMotion)
  document.addEventListener('visibilitychange',schedule)
  if('IntersectionObserver' in window && cases.value){
    observer=new IntersectionObserver(entries=>{
      for(const entry of entries){
        if(entry.target===cases.value){
          if(entry.isIntersecting) showCases.value=true
        }else inView.value=entry.isIntersecting
      }
    })
    observer.observe(cases.value.closest('.home-shell')!)
    observer.observe(cases.value)
  } else showCases.value=true
  schedule()
})
onUnmounted(()=>{
  observer?.disconnect()
  clearTimeout(timer)
  document.removeEventListener('visibilitychange',schedule)
  reduced.removeEventListener('change',syncMotion)
})

const ideas=[
  ['双城慢游','成都和重庆玩 6 天，2 个人，想吃当地小吃，慢游'],
  ['带父母出行','带父母去杭州 3 天，一共 3 人，总预算 5000 元，少走路'],
  ['还没想好','']
]
function inspire(text:string){
  if(!text){parse(true);return}
  prompt.value=text
  error.value=''
  composer.value?.focus()
}
// Perspective card interaction adapted from Inspira UI's CardContainer.
function tilt(event:PointerEvent){
  if(paused.value || event.pointerType!=='mouse') return
  const el=event.currentTarget as HTMLElement
  const rect=el.getBoundingClientRect()
  el.style.setProperty('--rx',((.5-(event.clientY-rect.top)/rect.height)*8)+'deg')
  el.style.setProperty('--ry',(((event.clientX-rect.left)/rect.width-.5)*9)+'deg')
}
function flatten(event:PointerEvent){
  const el=event.currentTarget as HTMLElement
  el.style.removeProperty('--rx')
  el.style.removeProperty('--ry')
}
</script>
<template>
  <div class="home-shell">
  <section class="horizon" :class="{paused}" aria-label="旅行目的地">
    <template v-for="(scene,i) in scenes" :key="scene.image">
      <div v-if="available.has(i) && !failed.has(i)" class="horizon-image" :class="{active:i===current}">
        <img :src="'/'+scene.image+'.webp'" :srcset="'/'+scene.image+'.webp 2048w, /'+scene.image+'-4k.webp 4096w'"
          sizes="(min-aspect-ratio: 16/9) 100vw, 178svh" alt="" :fetchpriority="i===0?'high':'low'" @load="requested===i && (current=i)" @error="unavailable(i)">
      </div>
    </template>
    <div v-if="current===0 && !paused" class="snowfall" aria-hidden="true">
      <i v-for="i in 56" :key="i" :style="{left:(i*43%101)+'%',width:(i%4+1)+'px',height:(i%4+1)+'px',animationDuration:(9+i%13)+'s',animationDelay:-(i*31%23)+'s'}"/>
    </div>
    <form class="explore" @submit.prevent="parse(!prompt.trim())">
      <motion.h1 tabindex="-1" :initial="paused?false:{opacity:0,y:16}" :animate="{opacity:1,y:0}" :transition="{duration:.65}">把世界<span>，</span>慢慢看</motion.h1>
      <p class="hero-note">一句话，规划你的旅程</p>
      <div class="idea">
        <Search/>
        <textarea ref="composer" aria-label="旅行想法" v-model="prompt" rows="1" maxlength="500" placeholder="想去哪里？说说你的旅行计划"
          @input="error=''" @keydown.enter="e=>{if(!e.isComposing && !e.shiftKey){e.preventDefault();parse(!prompt.trim())}}"/>
        <button class="primary">开始规划<ArrowRight/></button>
      </div>
      <div class="inspire">
        <button v-for="[label,text] in ideas" type="button" :key="label" @click="inspire(text)">{{label}}<ArrowUpRight v-if="!text"/></button>
      </div>
    </form>
    <footer class="carousel">
      <a href="/credits.html#home" target="_blank" rel="noopener" aria-label="查看背景图片来源">
        <MapPin/>{{failed.size===scenes.length?'照片加载失败':scenes[current].title}}
      </a>
      <button v-if="failed.size<scenes.length-1" class="pause-scene" :aria-label="paused?'播放背景':'暂停背景'" @click="paused=!paused"><Play v-if="paused"/><Pause v-else/></button>
    </footer>
  </section>
  <section ref="cases" class="cases">
    <header><h2>旅行案例</h2></header>
    <div>
      <RouterLink v-for="[city,place,src,highlights] in examples" :key="city" :to="{name:'result',params:{id:'sample-'+src}}"
        @pointermove="tilt" @pointerleave="flatten" :aria-label="'查看'+city+'三天两晚行程'">
        <img v-if="showCases && !broken.has(city)" :src="'/'+src+'-photo.jpg'" :alt="place" loading="lazy" @error="broken.add(city)">
        <div><strong>{{city}}</strong><span>{{src.toUpperCase()}} · 3天2晚</span><small>{{highlights}}</small><ArrowUpRight/></div>
      </RouterLink>
    </div>
  </section>
  </div>
</template>
