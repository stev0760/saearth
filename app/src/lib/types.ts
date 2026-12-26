// Shapes returned by engine functions (engine/src/saearth/api).

import type { FeatureCollection } from "geojson";

export interface Recipe {
  name: string;
  center: [lat: number, lon: number];
  core_km: number;
  ring_km: number;
  settings: Record<string, unknown>;
  generator_version: number | null;
  snapshot_id: string | null;
}

export interface MapSummary {
  map_id: string;
  recipe: Recipe;
}

export interface Ping {
  pong: true;
  version: string;
  generator_version: number;
  library: string;
}

export interface Area {
  lat: number;
  lon: number;
  core_km: number;
  ring_km: number;
}

export type AreaOverlay = FeatureCollection;

/** get_world_map: the map picture and where it sits in map metres. */
export interface WorldExtent {
  west: number;
  east: number;
  south: number;
  north: number;
  frame: string;
  orientation: string;
  metres_per_px: number;
}

export interface WorldMapPicture {
  map_id: string;
  path: string;
  format: string;
  size: number;
  sizes: number[];
  key: string;
  cached: boolean;
  extent: WorldExtent;
  notes: string[];
  data_base64?: string;
}

/** One marker from list_map_markers. Text in it comes from map data: show it, never
 *  interpret it. */
export interface MapMarker {
  id: string;
  layer: string;
  kind: string;
  x: number;
  y: number;
  heading_deg: number | null;
  label: string;
  state: string;
  movable: boolean;
  data: Record<string, unknown>;
  /** How to change the marker: engine functions to choose or reject, move or turn,
   *  and reset it, the id to pass, and whether it has a heading to turn. */
  edit: MarkerEdit | null;
}

export interface MarkerEdit {
  /** Not given for markers that cannot be chosen or rejected (pinned places). */
  choose?: string;
  move: string;
  clear: string;
  target: string;
  /** The parameter that takes `target` (default `candidate_id` for move, `spot_id`
   *  for clear); pinned places use `pin_id` for both. */
  target_arg?: string;
  /** The function that renames the marker, when it has a name of its own. */
  rename?: string;
  /** Safe houses: make this the starter, remove it, bring a removed one back, and
   *  switch its garage (each takes `target` as `house`, restore as `spot_id`). */
  starter?: string;
  remove?: string;
  restore?: string;
  garage?: string;
  turn: boolean;
}

export interface MarkerLayer {
  id: string;
  label: string;
  available: boolean;
  default_visible: boolean;
  note: string;
  count: number;
  markers: MapMarker[];
}

export interface MapMarkers {
  map_id: string;
  extent: { west: number; east: number; south: number; north: number };
  layers: MarkerLayer[];
}

/** get_map_shapes: the map as vector shapes, in tiles. Coordinates are flat
 *  [x0, y0, x1, y1, ...] lists in map metres. */
export interface ShapeFeature {
  id: string;
  layer: "water" | "waterline" | "paved" | "building" | "road" | "rail";
  kind: string;
  width_m?: number;
  rings?: number[][];
  lines?: number[][];
}

export interface ShapeTile {
  col: number;
  row: number;
  bounds: { west: number; south: number; east: number; north: number };
  features: ShapeFeature[];
}

export interface ShapeStyle {
  water: string;
  paved: string;
  building: string;
  building_edge: string;
  road: Record<string, string>;
  road_edge: string;
  rail: string;
}

export interface MapShapes {
  map_id: string;
  key: string;
  cached: boolean;
  tile_m: number;
  grid: number;
  extent: { west: number; east: number; south: number; north: number };
  style: ShapeStyle;
  tiles: ShapeTile[];
}

/** get_setup_status: the first-run checklist. */
export interface SetupAction {
  function: string;
  label: string;
  /** What the user must pick first, passed as the `path` parameter. */
  needs?: "folder" | "file-or-folder";
  suggest?: string | null;
  confirm?: string;
}

export interface SetupItem {
  id: string;
  title: string;
  state: "ok" | "todo" | "warning" | "problem" | "blocked" | "info";
  summary: string;
  explanation: string;
  required: boolean;
  path?: string;
  action?: SetupAction | null;
  alternative?: SetupAction;
  manual?: { steps: string[]; links: { label: string; url: string }[] };
  detail?: string;
  found?: string[];
  /** An add-on the engine can download for the user, after they agree. */
  download?: AddonOffer;
  /** A recommended step the user may go without (skip_addon), or take that back. */
  skip?: { function: string; label: string; addon: string; skip: boolean };
  /** The user chose to go without this step; it counts as done. */
  skipped?: boolean;
}

/** A pinned add-on download (download_addon): what, from where, licence, size. */
export interface AddonOffer {
  id: string;
  function: string;
  label: string;
  name: string;
  version: string;
  author: string;
  url: string;
  host: string;
  release_page: string;
  project_page: string;
  licence: string;
  licence_url: string;
  file_name: string;
  size: number;
  sha256: string;
  installs: string;
  cached: boolean;
  consent: string;
}

export interface SetupStatus {
  items: SetupItem[];
  ready_to_build: boolean;
  library: string;
  settings_file: string | null;
  game_runs_here: boolean;
  place_search_online: boolean;
}

export interface FolderListing {
  path: string;
  parent: string | null;
  folders: string[];
  files: string[];
  is_game_folder?: boolean;
}

/** search_places: names come from OpenStreetMap; show them, never interpret them. */
export interface PlaceResult {
  name: string;
  label: string;
  local_name: string;
  lat: number;
  lon: number;
  kind: string;
  bbox: [number, number, number, number] | null;
  osm: string;
}

export interface PlaceSearch {
  query: string;
  places: PlaceResult[];
  cached: boolean;
  online: boolean;
  service: { provider: string; url: string; attribution: string; policy: string };
}

export interface DataSource {
  id: string;
  label: string;
  what: string;
  provider: string;
  url: string;
  licence: string;
  attribution: string;
  required: boolean;
  estimate_mb: number;
  cached: boolean;
  /** The combined OpenStreetMap request that fetches it ("core" or "ring"), or null. */
  osm_request?: string | null;
}

export interface DataSources {
  sources: DataSource[];
  download_mb: number;
  all_cached: boolean;
  notes: string[];
}

export interface FetchOutcome {
  id: string;
  state: "cached" | "fetched" | "failed";
  message: string;
  why: string;
  fix: string;
  detail: string;
  retryable: boolean;
}

export interface FetchResult {
  map_id: string;
  results: FetchOutcome[];
  complete: boolean;
  usable: boolean;
  missing_required: string[];
}

/** check_build: whether a map can be built and installed, as checklist items. */
export interface BuildSwitches {
  forest: "dense" | "normal" | "sparse" | "off";
  shops: boolean;
  pickups: boolean;
  parked_vehicles: boolean;
  trains: boolean;
  name_signs: boolean;
  /** The side traffic drives on, for the whole map (missing: an older engine, right). */
  driving_side?: "right" | "left";
  ring_km: number;
  /** Woods from satellite land cover where the map data has none. */
  land_cover?: boolean;
  /** Fields, fences and hedges by rule on farmland. */
  farmland?: boolean;
  /** Pylons on the mapped power lines and wires between the poles. */
  power_lines?: boolean;
  /** Barbers and clothes shops: ready, not proven in game yet. */
  untried_shops?: boolean;
  /** The map's biome by name; "" (or missing, an older engine): automatic. */
  biome?: string;
  /** The map's locale by name; "" (or missing, an older engine): automatic. */
  locale?: string;
}

/** get_map_biome_and_locale: a map's biome and locale, what to choose from, the
 *  automatic value and why, the map's setting ("" when automatic) and what the next
 *  build uses. Names are plain strings: the data files can add more. */
export interface MapBiomeLocale {
  map_id: string;
  biome: {
    setting: string;
    automatic: { name: string; why: string; climate: string | null };
    next_build: string;
    tested: boolean;
    choices: { name: string; climates: string[]; default: boolean; tested: boolean }[];
    problem: string;
  };
  locale: {
    setting: string;
    automatic: {
      name: string;
      why: string;
      downloaded: boolean;
      /** Not downloaded and the build needs it: the next build downloads it first. */
      build_downloads?: boolean;
      country: string | null;
      region: string | null;
    };
    next_build: string;
    chosen_by: string;
    choices: {
      name: string;
      countries: string[];
      regions: string[];
      default: boolean;
      preset: string;
    }[];
    problem: string;
  };
  building_preset: { name: string; why: string };
  note: string;
}

export interface BuildCheck {
  map_id: string;
  ready: boolean;
  items: SetupItem[];
  space_needed_bytes: number;
  switches: BuildSwitches;
  install_ready: boolean;
  install_items: SetupItem[];
  install_space_needed_bytes: number;
  /** What the last build needs in the game copy (empty when nothing beyond setup). */
  requires: { runtime_plugin?: { reason: string; pointer_nodes: number; stock_pool: number } };
  /** Plain words for `requires` ("" when nothing). */
  requires_note: string;
  /** How much the next build makes again: "scripts" when the world of the last build
   *  is stored and unchanged (only the script and the small files are made again),
   *  "placements" (the ground, roads, buildings and streets are kept), "buildings" (the
   *  ground and roads are kept), else "full"; why, in plain words, and the seconds to
   *  expect. */
  rebuild?: RebuildPlan;
}

export interface RebuildPlan {
  saves?: { carry_over: "yes" | "no" | "maybe"; summary: string };
  mode: RebuildMode;
  why: string[];
  estimate_s: number;
  stored_bytes?: number;
  /** The first stage made again. */
  redo_from?: string;
}

export type RebuildMode = "scripts" | "placements" | "buildings" | "full";

export interface FindingGroup {
  kind: string;
  /** Plain words for the kind ("Roads crossing water with no bridge"). */
  title: string;
  /** One plain sentence where the title alone does not say enough ("" otherwise). */
  explain?: string;
  count: number;
  /** How many have a place on the world map. */
  on_map: number;
  /** The most severe in the group: high, medium, low or info. */
  severity: string;
}

export interface FindingCounts {
  total: number;
  by_severity: Record<string, number>;
  /** Those with a place on the world map (its "Needs a look" layer). */
  on_map?: number;
  /** Notes from the build with no place on the map. */
  notes?: number;
  groups?: FindingGroup[];
}

/** A build running in this engine, as get_build_status reports it. */
export interface LiveBuild {
  message: string;
  fraction: number;
  elapsed_s: number;
  /** Seconds left by the stage times of an earlier build (null before the first stage). */
  left_s: number | null;
  estimate_from: string;
  slower_than_expected: boolean;
  recent: { elapsed_s: number; message: string }[];
}

/** build_map's answer. */
export interface BuildResult {
  saves_carry_over?: boolean;
  previous_build?: boolean;
  gameplay_notes?: string[];
  map_id: string;
  out: string;
  files: number;
  bytes: number;
  output_sha256: string;
  places: number;
  timings: Record<string, number>;
  findings: FindingCounts;
  /** What was taken from the last build's stored work ("full": nothing). */
  rebuilt?: RebuildMode;
  /** The same in words ("" for a full build). */
  rebuilt_note?: string;
  /** Missions were switched on and the map had none: the story the build made, in words. */
  story_note?: string;
}

export interface LastRun {
  state: "running" | "finished" | "stopped" | "failed" | "cut_off";
  summary: string;
  stage?: string;
  elapsed_s?: number;
  message?: string;
  fix?: string;
  detail?: string;
}

/** get_build_status */
export interface BuildStatus {
  map_id: string;
  built: boolean;
  unfinished?: boolean;
  /** Another engine process is building this map now (its lock file is held). */
  building?: boolean;
  output_sha256?: string;
  bytes?: number;
  files?: number;
  current?: boolean;
  outdated_because?: string[];
  findings?: FindingCounts;
  installed?: boolean;
  active?: boolean;
  installed_current?: boolean;
  /** Save files of this map's other builds kept in the game copy. */
  older_saves?: number;
  transfer_active?: boolean;
  /** Seconds a build of this map is expected to take, and from which earlier build. */
  estimate_s?: number;
  estimate_from?: string;
  live?: LiveBuild;
  /** How the last build of the map went or ended, kept by the engine even when no
   *  window watched it (the connection dropped while the computer slept). cut_off: the
   *  engine itself stopped while it ran. */
  last_run?: LastRun;
  /** The last build's notes, one entry per stage message. */
  log?: { message: string; stage?: string }[];
}

export interface InstalledMap {
  map_id: string;
  name: string;
  output_sha256: string | null;
  bytes: number | null;
  active: boolean;
}

/** list_installed_maps */
export interface InstalledMaps {
  active: string | null;
  maps: InstalledMap[];
  spikes: string[];
}

/** read_runtime_log */
export interface RuntimeLog {
  state: "none" | "ok" | "early" | "crashed";
  summary: string;
  fault_code: string | null;
  fault_address: string | null;
  runtime_log: string[];
  modloader_log: string[];
  running: boolean;
}

export type WeatherKind = "sunny" | "cloudy" | "rain" | "fog" | "storm" | "sandstorm";
export type WeatherMix = Record<WeatherKind, number>;

export interface WeatherProfile {
  id: string;
  label: string;
  mix: WeatherMix;
  note: string;
  description: string;
}

export interface WeatherProfiles {
  kinds: WeatherKind[];
  kind_labels: Record<WeatherKind, string>;
  profiles: WeatherProfile[];
  test_run_note: string;
  /** Set while builds do not use the weather setting yet. */
  build_note: string;
  credit: string;
}

export interface ClimateGuess {
  profile: string;
  koppen: string | null;
  near_sea: boolean;
  method: "grid" | "nearest_land" | "estimate";
  reason: string;
}

export interface WeatherSuggestion {
  suggested: ClimateGuess;
  profile: WeatherProfile | null;
  credit: string;
}

/** The weather a map uses: its recipe setting or the rule's default. */
export interface MapWeather {
  map_id: string;
  center: [lat: number, lon: number];
  weather: {
    profile: string;
    label: string;
    mix: WeatherMix;
    source: "recipe" | "default";
    description: string;
  };
  setting: { profile: string; mix: WeatherMix } | null;
  suggested: ClimateGuess;
  problem: string;
  test_run_note: string;
}

/** What the weather picker hands back: a profile id ("custom" for hand-set shares)
 *  and the shares in percent. */
export interface WeatherChoice {
  profile: string;
  mix: WeatherMix;
}

export interface PinnedPlace {
  id: string;
  name: string;
  x: number;
  y: number;
  heading_deg: number | null;
  origin: "edit" | "recipe";
}

export interface PinNameCheck {
  name: string;
  ok: boolean;
  problem: string;
  suggestion: string;
}

/** list_safe_houses: the safe houses of a map's last build and their garages. */
export interface SafeHouse {
  id: string;
  pick_id: string;
  name: string | null;
  size: string | null;
  price: number | null;
  starter: boolean;
  /** Chosen by the user as the starter for the next build. */
  starter_wanted?: boolean;
  /** The room and the kind of place it follows: "City room", "Town house",
   *  "Country house" (empty before the house is built). */
  room?: string | null;
  place?: string | null;
  place_words?: string;
  place_reason?: string;
  /** Made by the last build; made by the next one (false: removed by hand). */
  in_last_build?: boolean;
  in_next_build?: boolean;
  /** Added by hand on a building of the map. */
  user_added?: boolean;
  district: string | null;
  position: [number, number] | null;
  garage: {
    kind: string;
    kind_recorded: boolean;
    /** In plain words: "In a mapped garage", "Open pad", "No garage", "Switched off". */
    words: string;
    reason: string;
    built: boolean;
    built_on: boolean;
    wanted: boolean;
    changes_next_build: boolean;
    pad_warning: string;
  };
}

export interface SafeHouses {
  map_id: string;
  built: boolean;
  houses: SafeHouse[];
  pad_warning: string;
  /** The pick id of the house chosen as the starter, or null: the nearest one. */
  starter_choice?: string | null;
  /** What a change to the houses means: it takes the next build, a new game. */
  next_build?: string;
}
