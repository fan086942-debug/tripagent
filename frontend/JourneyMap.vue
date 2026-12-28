<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ArrowUpRight, ChevronDown, ChevronUp, LocateFixed, Map as MapIcon } from 'lucide-vue-next'
import * as L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import './JourneyMap.css'
import type { MapDay, MapHotel, Point, TravelSettings } from './mapTypes'
import { dayMap, located } from './maps'
import { useMapProvider } from './useMapProvider'

const props = defineProps<{
  day: MapDay, city: Point, hotel?: MapHotel | null, dayIndex: number,
  days: number, settings: TravelSettings, activeKey: string
}>()
const emit = defineEmits<{ select: [key: string] }>()
const { mode, provider, providerLabel } = useMapProvider(() => props.city)
const route = computed(() => dayMap(props.day, props.hotel, props.dayIndex, props.days, props.settings, provider.value))
const chosen = ref(-1)
const selected = computed(() => {
  const entries = route.value.entries
  if (entries[chosen.value]?.key === props.activeKey) return chosen.value
  return Math.max(0, entries.findIndex(e => e.key === props.activeKey))
})
const current = computed(() => route.value.entries[selected.value])
const hasPins = computed(() => route.value.entries.some(entry => entry.point))

const media = window.matchMedia('(max-width: 910px)')
const mobile = ref(media.matches)
const level = ref(0)
const offset = ref(0)
const viewport = ref(window.innerHeight)
const heights = computed(() => [62, Math.max(280, viewport.value * .48), viewport.value * .87])
const expanded = computed(() => !mobile.value || level.value > 0 || offset.value > 0)
const height = computed(() => {
  if (!mobile.value) return undefined
  const h = heights.value
  return Math.max(h[0], Math.min(h[2], h[level.value] + offset.value)) + 'px'
})
let startY = 0
let dragged = false
function dragStart(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  startY = event.clientY
  dragged = false
}
function dragMove(event: PointerEvent) {
  if (!(event.currentTarget as HTMLElement).hasPointerCapture(event.pointerId)) return
  const distance = startY - event.clientY
  if (Math.abs(distance) > 5) dragged = true
  if (dragged) offset.value = distance
}
function dragEnd() {
  if (Math.abs(offset.value) > 32) {
    const h = heights.value
    const target = h[level.value] + offset.value
    const nearest = h.reduce((best, y, index) => Math.abs(target - y) < Math.abs(target - h[best]) ? index : best, 0)
    level.value = nearest === level.value ? Math.max(0, Math.min(2, level.value + Math.sign(offset.value))) : nearest
  }
  offset.value = 0
}
function resize() {
  viewport.value = window.innerHeight
  mobile.value = media.matches
}

const canvas = ref<HTMLDivElement>()
const failed = ref(false)
const loaded = ref(false)
let map: L.Map | undefined
let observer: ResizeObserver
let layer: L.LayerGroup
const markers = new Map<number, L.Marker>()
let needsFit = false
function choose(index: number) {
  chosen.value = index
  emit('select', route.value.entries[index].key)
  if (mobile.value && level.value === 2) level.value = 1
  highlight()
}
function highlight() {
  for (const [i, marker] of markers) {
    const active = i === selected.value
    marker.getElement()?.classList.toggle('selected', active)
    marker.setZIndexOffset(active ? 1000 : 0)
    if (active) map?.panInside(marker.getLatLng(), { padding: [36, 36], animate: false })
  }
}
function fit() {
  if (!map) return
  needsFit = !canvas.value?.clientHeight
  if (needsFit) return
  const points = Array.from(markers.values(), marker => marker.getLatLng())
  if (points.length) map.fitBounds(L.latLngBounds(points), { paddingTopLeft:[38,34], paddingBottomRight:[38,58], maxZoom: 15, animate: false })
  else if (located(props.city)) map.setView([props.city.latitude, props.city.longitude], 12)
}
// Keep nearby labels clickable without changing the route coordinates.
function separatePins() {
  if (!map || map.getZoom()===undefined) return
  const used:L.Point[]=[]
  const size=map.getSize()
  for(const marker of markers.values()){
    const node=marker.getElement()
    if(!node) continue
    const origin=map.latLngToContainerPoint(marker.getLatLng())
    let point=origin
    for(let radius=4;radius<=40 && used.some(p=>p.distanceTo(point)<33);radius+=4){
      for(let n=0;n<8;n++){
        const angle=n*Math.PI/4
        const candidate=origin.add(L.point(Math.cos(angle)*radius,Math.sin(angle)*radius))
        if(candidate.x<16 || candidate.x>size.x-16 || candidate.y<16 || candidate.y>size.y-16) continue
        if(used.every(p=>p.distanceTo(candidate)>=33)){point=candidate;break}
      }
    }
    used.push(point)

    node.style.translate=(point.x-origin.x)+'px '+(point.y-origin.y)+'px'
  }
  // Place the selected name on the side with room for the label and no neighbouring pins.
  let i=0
  for(const marker of markers.values()){
    const node=marker.getElement()
    if(!node) continue
    const point=used[i++]
    const free=(direction:number)=>used.every(other=>{
      const dx=(other.x-point.x)*direction
      return dx<=0 || dx>168 || Math.abs(other.y-point.y)>34
    })
    const right=point.x<size.x-166 && free(1)
    const left=point.x>166 && free(-1)
    node.classList.toggle('reverse',!right && left)
    node.classList.toggle('crowded',!right && !left)
  }
}
function draw() {
  if (!map) return
  layer.clearLayers()
  markers.clear()
  const line = route.value.stops.map(p => L.latLng(p.latitude, p.longitude))
  if (line.length > 1) {
    L.polyline(line, {color:'#fffaf4', opacity:.9, weight:6, interactive:false}).addTo(layer)
    L.polyline(line, {color:'#da5a18',weight:3.5,dashArray:'7 7',interactive:false,className:'itinerary-line'}).addTo(layer)
  }
  route.value.entries.forEach((entry, i) => {
    if (!entry.point) return
    const icon = L.divIcon({
      className: 'journey-pin' + (entry.optional ? ' alternative' : ''),
      iconSize: [30, 30], html: String(i + 1)
    })
    const marker = L.marker([entry.point.latitude, entry.point.longitude], {
      icon, title: entry.label + ' · ' + entry.name, keyboard: true
    })
    marker.on('add',()=>{
      const element = marker.getElement()
      element?.setAttribute('data-place',entry.name)
      element?.setAttribute('aria-label', (i + 1) + ' ' + entry.label + ' ' + entry.name)
      element?.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(i) }
      })
    }).addTo(layer)
    marker.on('click', () => choose(i))
    markers.set(i, marker)
  })
  fit()
  separatePins()
  highlight()
}
function syncSize() {
  if (!hasPins.value || !canvas.value?.clientHeight || !canvas.value.clientWidth) return
  if (map) {
    map.invalidateSize({ animate: false })
    if (needsFit) fit()
    highlight()
    return
  }
  map = L.map(canvas.value, { scrollWheelZoom: false, zoomControl: false })
  map.on('zoomend moveend resize',separatePins)
  map.attributionControl.setPrefix(false)
  L.control.zoom({ zoomInTitle: '放大地图', zoomOutTitle: '缩小地图' }).addTo(map)
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
    maxZoom: 19
  }).on('tileerror', () => { failed.value = true }).on('tileload', () => { loaded.value = true; failed.value = false }).addTo(map)
  layer = L.layerGroup().addTo(map)
  draw()
}
watch(() => props.activeKey, key => {
  if (route.value.entries[chosen.value]?.key !== key) chosen.value = -1
  highlight()
})
// Navigation links can change without changing the OSM geometry or camera.
watch([() => props.day, () => props.hotel, () => props.dayIndex], () => {
  chosen.value = -1
  draw()
})
onMounted(() => {
  window.addEventListener('resize', resize)
  observer = new ResizeObserver(syncSize)
  observer.observe(canvas.value!)
})
onUnmounted(() => {
  window.removeEventListener('resize', resize)
  observer.disconnect()
  map?.remove()
})
</script>

<template>
  <Teleport to="body" :disabled="!mobile">
    <aside class="journey-map" :class="{ sheet: mobile, dragging: offset }" :style="{ height }"
           aria-label="当天地图" @keydown.esc="level = 0">
      <button v-if="mobile" type="button" class="map-handle" :aria-expanded="expanded"
              @pointerdown="dragStart" @pointermove="dragMove" @pointerup="dragEnd" @pointercancel="offset = 0"
              @click="(!dragged || !$event.detail) && (level = level ? 0 : 1)"
              @keydown.up.prevent="level = Math.min(2, level+1)" @keydown.down.prevent="level = Math.max(0, level-1)">
        <MapIcon :size="18"/> 当天地图 <span>{{ current?.name }}</span>
        <ChevronDown v-if="expanded" :size="18"/><ChevronUp v-else :size="18"/>
      </button>
      <div v-show="expanded" class="map-body">
        <div class="map-viewport">
          <div v-show="hasPins" ref="canvas" class="map-canvas" :class="{schematic:!loaded}" aria-label="当日地点分布"></div>
          <template v-if="hasPins">
            <button type="button" class="map-fit" aria-label="查看全部地点" @click="fit"><LocateFixed :size="18"/></button>
            <span class="map-note">{{ failed ? '底图未载入 · ' : loaded ? '' : '正在加载底图 · ' }}连线表示游览顺序</span>
          </template>
          <p v-else role="status" class="map-empty">当天暂无可定位的地点，请核对景点信息。</p>
        </div>
        <div class="map-actions">
          <label class="navigation-target">外部导航
          <select v-model="mode" aria-label="导航地图">
            <option value="auto">自动 · {{ mode === 'auto' ? providerLabel : '按目的地' }}</option>
            <option value="amap">高德地图</option>
            <option value="google">Google 地图</option>
          </select>
          </label>
          <a v-if="current" :href="current.url" target="_blank" rel="noopener">
            <span>{{ current.name }}</span><ArrowUpRight :size="18"/>
          </a>
        </div>
        <div class="map-list">
          <a v-for="link in route.links" :key="link.url" :href="link.url" target="_blank" rel="noopener">
            {{ link.label }} <ArrowUpRight :size="16"/>
          </a>
          <ol>
            <li v-for="(entry,i) in route.entries" :key="i" :class="{ selected: i === selected }">
              <button type="button" @click="choose(i)">
                <b>{{ i+1 }}</b><span>{{ entry.label }}</span>{{ entry.name }}
              </button>
              <a :href="entry.url" target="_blank" rel="noopener" :aria-label="providerLabel + ' · ' + entry.name">
                <ArrowUpRight :size="18"/>
              </a>
            </li>
          </ol>
        </div>
      </div>
    </aside>
  </Teleport>
</template>
