import {ref, watch, type Ref} from 'vue'

type Photo = {
  src:string, title:string, source:string, author?:string,
  license?:string, taken?:number, position?:string, distance_km?:number
}
export type City = {name:string, retrieval?:{complete:boolean; failed_sources:string[]; missing?:string[]; skipped:number; timed_out:number; errors:number}, latitude?:number, longitude?:number, country_code?:string, region?:string, demo?:boolean}

function localPhoto(city:City, month:number): Photo | undefined {
  const name = city.name.replace(/市$/, '')
  const local = (file:string, title:string, position:string, taken?:number) => ({
    src:'/'+file+'.jpg', title, position, taken, source:'/credits.html#cover'
  })
  const winter = [12,1,2].includes(month)
  const summer = [6,7,8].includes(month)
  if (/^(香港(特别行政区|特別行政區)?|Hong Kong)$/i.test(name) &&
      (!city.country_code || ['HK','CN'].includes(city.country_code)))
    return local('hong-kong','香港 · 维多利亚港','65% 72%',12)
  if (!city.country_code || city.country_code==='CN') {
    if (winter && name==='渭南' && city.region?.includes('陕西') && city.latitude!=null && city.longitude!=null
        && Math.abs(city.latitude-34.50355)<.02 && Math.abs(city.longitude-109.50891)<.02)
      return {...local('huashan-winter','渭南 · 华山','50% 50%',12),distance_km:52.6}
    if (winter && name==='大同' && city.region?.includes('山西'))
      return local('datong-wall','大同 · 雪中古城墙','50% 26%',1)
    if (winter && name==='阿勒泰') return local('altay-city-winter','阿勒泰市 · 将军山','80% 52%',12)
    if (summer && name==='阿勒泰') return local('altay-city-summer','阿勒泰市 · 塘巴湖','50% 38%',6)
    if (winter && /^(禾木村?|禾木哈纳斯蒙古族乡|布尔津县?|阿勒泰地区)$/.test(name))
      return local('altay-winter','阿勒泰地区 · 禾木村','50% 60%',2)
    if (summer && /^(喀纳斯湖?|喀纳斯景区|布尔津县?|阿勒泰地区)$/.test(name))
      return local('kanas','阿勒泰地区 · 喀纳斯湖','65% 35%',7)
    if (summer && /^(那拉提(镇|草原|景区)?|新源县?)$/.test(name))
      return local('narat','那拉提草原','50% 76%')
    if (name==='太原') return local('taiyuan-night','太原夜景','64% 24%')
    if (name==='成都') return local('chengdu-photo','成都 · 安顺廊桥','50% 58%')
  }
  if (name==='东京' && (!city.country_code || city.country_code==='JP'))
    return local('tokyo-photo','东京塔','50% 42%')
  if (name==='巴黎' && (!city.country_code || city.country_code==='FR'))
    return local('paris-photo','埃菲尔铁塔','50% 48%')
}

async function preload(candidate:Photo,signal:AbortSignal) {
  signal.throwIfAborted()
  const image=new Image()
  image.fetchPriority='high'
  image.referrerPolicy='no-referrer'
  const stop=()=>image.removeAttribute('src')
  signal.addEventListener('abort',stop,{once:true})
  const timeout=window.setTimeout(stop,5500)
  try {
    image.src=candidate.src
    await image.decode()
    signal.throwIfAborted()
    return candidate
  } finally {
    clearTimeout(timeout)
    signal.removeEventListener('abort',stop)
  }
}

export function useCover(place:Ref<City | undefined>, date:Ref<string>) {
  const photo = ref<Photo>()
  const loading = ref(false)
  const attempt=ref(0)
  const retry=()=>{ attempt.value++ }
  const ready = new Map<string,Photo>()
  const identity=()=>{
    const city = place.value
    if (!city || city.demo || !date.value) return ''
    const location = Number.isFinite(city.latitude) && Number.isFinite(city.longitude)
      ? [city.latitude,city.longitude] : [city.name]
    return JSON.stringify([location,city.country_code,date.value.slice(5,7)])
  }
  watch([identity,attempt], async ([key], _, cleanup) => {
    photo.value = ready.get(key)
    loading.value = !!key && !photo.value
    if (!loading.value) return
    const controller = new AbortController()
    cleanup(()=>controller.abort())
    const city = place.value!
    const month = Number(date.value.slice(5,7))
    const local = localPhoto(city, month)
    const signal=controller.signal
    // Show the bundled landmark immediately, then look for a seasonal upgrade if needed.
    photo.value = local
    const gap = local?.taken ? Math.abs(month-local.taken) : 6
    if (local && !local.distance_km && Math.min(gap,12-gap)<=2) {
      loading.value=false
      return
    }
    if (!Number.isFinite(city.latitude) || !Number.isFinite(city.longitude)) {
      loading.value=false
      return
    }
    const params=new URLSearchParams({lat:String(city.latitude),lon:String(city.longitude),
      month:String(month),country:city.country_code || ''})
    try {
      for (let round=0; round<2; round++) {
        if (round) await new Promise(resolve=>setTimeout(resolve,1400))
        if (signal.aborted) return
        try {
          const response=await fetch('/api/covers?'+params,{signal,cache:round?'reload':'default'})
          if (response.status===429) return
          if (!response.ok) continue
          const photos:Photo[]=await response.json()
          const candidates=photos.filter(p=>!local || ((!local.distance_km || (p.distance_km||0)<local.distance_km) && p.taken && Math.min(
            Math.abs(month-p.taken),12-Math.abs(month-p.taken))<=2))
          if (!candidates.length) {
            if (local) return
            continue
          }
          // Start the top-ranked photo first. A slow host must not block alternatives.
          const winner=await Promise.any(candidates.slice(0,3).map(async (candidate,i)=>{
            if(i) await new Promise(resolve=>setTimeout(resolve,550*i))
            return preload(candidate,signal)
          }))
          if (signal.aborted) return
          if (ready.size>=24) ready.delete(ready.keys().next().value!)
          ready.set(key,winner)
          photo.value=winner
          loading.value=false
          controller.abort()
          return
        } catch {
          if (signal.aborted || local) return
        }
      }
    } finally {
      if (!signal.aborted) loading.value=false
    }
  }, {immediate:true})
  return {photo, loading, retry}
}
