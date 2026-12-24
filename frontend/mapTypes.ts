export type Provider = 'amap' | 'google'
export type Point = { latitude?: number | null, longitude?: number | null, name?: string, country_code?: string }
export type Located = Point & { latitude: number, longitude: number }
export type MapEntry = {
  label: string
  name: string
  url: string
  key: string
  point?: Located
  optional?: boolean
  search?: boolean
}
type Food = {
  area?: string
  recommended?: Point | null
  matches?: Point[]
  search_url?: string
  home_first?: boolean
}
type Evening = { place?: Point, continuation?: boolean, required?: boolean }
export type MapHotel = Point & {
  area_only?: boolean
  dinners?: Food[]
  evenings?: Record<string, Evening>
}
export type MapDay = {
  date: string
  items: { key: string, place: Point, food?: Food | null, flexible?: boolean, walk_stop?: Point }[]
  lunch?: Food
  dinner?: Food
  evening?: Evening
}
export type TravelSettings = { destination?: string, mobility?: string, arrival?: string, departure?: string }