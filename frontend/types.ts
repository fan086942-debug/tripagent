import type {City} from './useCover'
import type {Point} from './mapTypes'

export type RouteStop={city:string;days:number;transport:string}
export interface RouteIntent {
  kind:'multi'|'single'|'compare'|'unknown'|'region'; cities:string[]
  origin:string; return_to:string; side_trips:string[]; warning?:string
}
export interface Settings {
  origin?:string; return_to?:string; stops?:RouteStop[]
  destination:string; landscape:string; start:string; days:number; travelers:number; budget:number
  stay:string; rooms:number; nightly:number|null; fare:number|null; arrival:string; departure:string
  mobility:string; themes:string[]; pace:string; walk_limit:number|null; must:string[]; avoid:string[]
}
type Restaurant=Point & {dish?:string; walk?:number; km?:number; source_url?:string}
export interface Food {
  start:number; end:number; area:string; recommended?:Restaurant; matches?:Restaurant[]
  search_url?:string; home_first?:boolean; per_person?:number; dishes:string; tip:string
  source_url?:string; from_name?:string; towards?:string
}
interface Slot {start:number; end:number}
type Place=Point & {name:string; id:string; category:string; minutes:number; price?:number[]; opening?:number[]
  opening_note?:string; source:string; source_url?:string; hours_url?:string; updated?:string}
type Photo=Slot & {label:string;tip:string}
export interface Item extends Slot {
  key:string; place:Place; flexible?:boolean; food?:Food; photo?:Photo; timing?:string
  activity?:string; reason?:string; interest?:string; route_source?:string
  leg?:{mode:string; estimated:boolean; minutes:number; distance?:number; source:string; price?:number[]}
  walk_stop?:Slot & Point & {walk:number;activity:string}
}
type Evening=Slot & {place?:Point; continuation?:boolean; required?:boolean; rest?:string; activity?:string;
  anchor?:string; walk?:number; home_km?:number; checked?:boolean}
type Outing={place:Place;km:number;out:number;back:number;routed:boolean;note?:string;transport?:string;transport_note?:string}
export interface Day {
  day:number; date:string; items:Item[]; walk:number; summary?:string; adjustment?:string; outing?:Outing
  weather?:{sunrise:number;sunset?:number;rain?:number}; segments?:(Slot & {title:string;photo?:Photo;activity:string})[]
  lunch?:Food; dinner?:Food; evening?:Evening
}
export type Hotel=Point & {name:string;kind:string;area_only?:boolean;source_url?:string;dinners?:Food[];evenings?:Record<string,Evening>
  links:{last:string;next:string;back:number;out:number}[]}
export type BudgetKey='stay'|'food'|'tickets'|'local'|'fare'|'reserve'
export interface Stay {
  selected:number; options:Hotel[]; manual?:boolean; incoming:string; outgoing:string; target:string; search?:string
  allocation:Record<BudgetKey,number> & {intercity?:number;nights:number;rooms:number;per_room:number;warnings:string[]}
}
export interface Segment {
  city:City & {level?:string;excursions?:Outing[]}; start_day:number; days:number
  stay:Stay; budget:number; alternatives?:Outing[]
  transfer?:{from_city:string;to_city:string;mode:string;minutes:number;cost:number;start:number;end:number}
}
export interface Version {
  segments?:Segment[]
  id:string; base:string|null; day?:number; locks?:string[]; days:Day[]; cost?:number[]
  city:City & {level?:string; excursions?:Outing[]}; stay_plan?:Stay; alternatives?:Outing[]
  changes:{key?:string;from:string;to:string;start_before?:number|null;end_before?:number|null;start_after?:number|null;end_after?:number|null;walk_before?:number;walk_after?:number}[]
}
export interface Revision {base_version:string; day:number; text:string; locks:string[]}
export interface Job {id:string; status:string; message:string; trip:string; revision?:string}
export interface Summary {id:string; settings:Settings; active:string|null}
export interface Trip extends Summary {versions:Version[];job?:Job}
