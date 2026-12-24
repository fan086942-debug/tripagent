import mainland from './mainland.json' with { type: 'json' }
import type { Located, MapDay, MapEntry, MapHotel, Point, Provider, TravelSettings } from './mapTypes'

export function located(p?: Point | null): p is Located {
  return typeof p?.latitude==='number' && typeof p.longitude==='number'
    && Math.abs(p.latitude)<=90 && Math.abs(p.longitude)<=180
}

// Same CN rings and 1e-5° integer scale as boundaries.py's Natural Earth data.
// A rectangular China check alone would shift locations in neighbouring countries.
export function mainlandPoint(p: Point) {
  if (p.country_code && p.country_code.toUpperCase()!=='CN') return false
  if (!located(p)) return p.country_code?.toUpperCase()==='CN'
  const x=p.longitude*1e5, y=p.latitude*1e5
  if (x<7300000 || x>13600000 || y<300000 || y>5400000) return false
  let inside=false
  for (const ring of mainland) {
    for(let i=0,j=ring.length-2; i<ring.length; j=i,i+=2) {
      const ay=ring[i+1], by=ring[j+1]
      if ((ay>y)!==(by>y) && x<ring[i]+(y-ay)*(ring[j]-ring[i])/(by-ay)) inside=!inside
    }
  }
  return inside
}

export function defaultProvider(point: Point): Provider {
  return mainlandPoint(point) ? 'amap' : 'google'
}

// Approximate GCJ-02 only when exporting a mainland pin to Amap.
// Stored trip positions, Google links and the OSM preview stay in WGS-84.
export function gcj02(p: Located): Located {
  if (!mainlandPoint(p)) return p
  const x=p.longitude-105, y=p.latitude-35
  const wave=(v:number)=>Math.sin(Math.PI*v)
  const common=20*(wave(x*6)+wave(x*2))
  const r=Math.sqrt(Math.abs(x))
  const north=-100+2*x+3*y+y*y/5+x*y/10+r/5
    +(common+20*wave(y)+40*wave(y/3)+160*wave(y/12)+320*wave(y/30))*2/3
  const east=300+x+2*y+x*x/10+x*y/10+r/10
    +(common+20*wave(x)+40*wave(x/3)+150*wave(x/12)+300*wave(x/30))*2/3
  const rad=p.latitude*Math.PI/180
  const e2=0.006693421622965943, q=1-e2*Math.sin(rad)**2
  const scale=180*Math.sqrt(q)/(6378245*Math.PI)
  return {...p,latitude:p.latitude+north*scale*q/(1-e2),longitude:p.longitude+east*scale/Math.cos(rad)}
}

function amapPosition(p: Located) {
  const {longitude,latitude}=gcj02(p)
  return longitude.toFixed(6)+','+latitude.toFixed(6)
}
const googlePosition=(p:Located)=>p.latitude+','+p.longitude
const providerParams={src:'TripAgent',callnative:'0'}
function search(query:string,provider:Provider) {
  return provider==='amap'
    ? 'https://uri.amap.com/search?'+new URLSearchParams({keyword:query,view:'map',...providerParams})
    : 'https://www.google.com/maps/search/?'+new URLSearchParams({api:'1',query})
}

export function mapLink(point:Point,provider:Provider=defaultProvider(point)) {
  if (!located(point)) return search(point.name || '',provider)
  if(provider==='google') return search(googlePosition(point),provider)
  return 'https://uri.amap.com/marker?'+new URLSearchParams({
    position:amapPosition(point),name:point.name || '',coordinate:'gaode',...providerParams
  })
}

// Rebuild from a query, never follow arbitrary URLs from a saved itinerary.
export function searchLink(url:string | undefined,fallback:string,provider:Provider='google') {
  const params=new URLSearchParams(url?.split('?')[1])
  return search(params.get('query') || params.get('keyword') || fallback,provider)
}

function routeLinks(stops:Located[],settings:TravelSettings,provider:Provider) {
  const links:{url:string,label:string}[]=[]
  const transit=settings.mobility==='公共交通'
  const driving=['自驾','打车'].includes(settings.mobility || '') ||
    (settings.mobility==='智能推荐' && [settings.arrival,settings.departure].includes('自驾'))
  // Amap URI supports one driving via, Google Maps mobile accepts three.
  // Transit has no intermediate waypoints and uses one link per leg.
  const size=transit ? 1 : provider==='amap' ? 2 : 4
  for (let i=0;i<stops.length-1;i+=size) {
    const part=stops.slice(i,i+size+1)
    const first=part[0], last=part[part.length-1]
    let url:string
    if (provider==='amap') {
      const pin=(p:Located)=>amapPosition(p)+','+(p.name || '').replaceAll(',','，')
      const params=new URLSearchParams({from:pin(first),to:pin(last),mode:transit?'bus':'car',...providerParams})
      if(part.length===3) params.set('via',pin(part[1]))
      url='https://uri.amap.com/navigation?'+params
    } else {
      const params=new URLSearchParams({api:'1',origin:googlePosition(first),destination:googlePosition(last)})
      if(transit || driving) params.set('travelmode',transit?'transit':'driving')
      if(part.length>2) params.set('waypoints',part.slice(1,-1).map(googlePosition).join('|'))
      url='https://www.google.com/maps/dir/?'+params
    }
    const label=stops.length<=size+1 ? '打开整段路线' : first.name+' → '+last.name
    links.push({url,label})
  }
  return links
}

export function dayMap(day:MapDay,hotel:MapHotel | null | undefined,dayIndex:number,days:number,
                       settings:TravelSettings={},provider:Provider=defaultProvider(day.items[0]?.place || {})) {
  const entries:MapEntry[]=[]
  const stops:Located[]=[]
  function add(key:string,label:string,point?:Point | null,optional=false) {
    if(!located(point) || !point.name) return false
    entries.push({key,label,name:point.name,url:mapLink(point,provider),point,optional})
    const prev=stops.at(-1)
    if(!optional && (!prev || prev.longitude!==point.longitude || prev.latitude!==point.latitude)) stops.push(point)
    return true
  }
  function meal(key:string,label:string,food?:MapDay['lunch'],venue?:Point) {
    if(!food) return
    const routed=add(key,label,food.recommended) || add(key,label,venue)
    if(!routed) {
      const name=(food.area || '')+'找餐厅'
      entries.push({key,label,name,url:searchLink(food.search_url,(food.area || settings.destination)+' 餐厅',provider),search:true})
    }
    for(const other of food.matches || []) {
      if(other.name!==food.recommended?.name && other.name!==venue?.name) add(key,label+'备选',other,true)
    }
  }
  const base=hotel?.area_only ? undefined : hotel
  if(dayIndex>0) add('hotel','出发',base)
  for(const item of day.items) {
    if(item.food) meal('lunch','午餐',item.food,item.place)
    else if(!item.flexible) add(item.key,'景点',item.place)
    if(item.walk_stop) add(item.key,'顺路',item.walk_stop,true)
  }
  if(day.lunch && !day.items.some(item=>item.food)) meal('lunch','午餐',day.lunch)
  const dinner=hotel?.dinners?.[dayIndex] || day.dinner
  if(dinner?.home_first && dayIndex<days-1) add('hotel','回住处',base)
  meal('dinner','晚餐',dinner)
  const evening=hotel?.evenings?.[dayIndex] ?? day.evening
  if(evening?.place && !evening.continuation) add('evening','夜游',evening.place,!evening.required)
  if(dayIndex<days-1 && (!dinner?.home_first || dinner.recommended || evening?.place)) add('hotel','住宿',base)
  return {entries,stops,links:routeLinks(stops,settings,provider)}
}
