import React, { useState, useMemo, useEffect, useRef } from 'react';
import { BuildingInventoryItem } from '../types';
import { queryCityBuildings } from '../services/api';
import { computeVirtualWindow } from '../utils/structural';
import {
  X,
  Search,
  Building,
  Filter,
  ChevronRight,
  ChevronLeft,
} from 'lucide-react';

interface BuildingInventoryDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  buildings: BuildingInventoryItem[];
  onSelectBuilding: (bld: BuildingInventoryItem) => void;
  region?: 'antakya' | 'istanbul';
  scenarioId?: string;
  totalCityBuildings?: number;
  isLiveApi?: boolean;
}

const ITEM_HEIGHT = 106;
const OVERSCAN = 6;
const PAGE_SIZE = 100;

export const BuildingInventoryDrawer: React.FC<BuildingInventoryDrawerProps> = ({
  isOpen,
  onClose,
  buildings,
  onSelectBuilding,
  region,
  scenarioId,
  totalCityBuildings,
  isLiveApi,
}) => {
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [damageFilter, setDamageFilter] = useState<string>('all');
  const [floorFilter, setFloorFilter] = useState<string>('all');

  // Server-side DuckDB paginated state (active for 127k Antakya / 1.34M Istanbul)
  const [pageOffset, setPageOffset] = useState<number>(0);
  const [serverItems, setServerItems] = useState<BuildingInventoryItem[] | null>(null);
  const [serverMatchedTotal, setServerMatchedTotal] = useState<number>(0);
  const [serverTotalCity, setServerTotalCity] = useState<number>(0);
  const [serverQueryMs, setServerQueryMs] = useState<number | null>(null);
  const [isFetchingServer, setIsFetchingServer] = useState<boolean>(false);

  // Windowed virtualization state
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const [scrollTop, setScrollTop] = useState<number>(0);
  const [viewportHeight, setViewportHeight] = useState<number>(520);

  const serverQueryEnabled = Boolean(isLiveApi && region && scenarioId);

  // Reset pagination whenever filters or scenario change
  useEffect(() => {
    setPageOffset(0);
    if (scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = 0;
    }
    setScrollTop(0);
  }, [searchTerm, damageFilter, floorFilter, region, scenarioId]);

  useEffect(() => {
    if (!isOpen || !serverQueryEnabled || !region || !scenarioId) {
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setIsFetchingServer(true);
      let minFloors: number | undefined;
      let maxFloors: number | undefined;
      if (floorFilter === 'low') {
        maxFloors = 4;
      } else if (floorFilter === 'mid') {
        minFloors = 5;
        maxFloors = 8;
      } else if (floorFilter === 'high') {
        minFloors = 9;
      }

      const res = await queryCityBuildings(region, {
        scenario_id: scenarioId,
        damage_grade: damageFilter,
        min_floors: minFloors,
        max_floors: maxFloors,
        search: searchTerm.trim() || undefined,
        limit: PAGE_SIZE,
        offset: pageOffset,
      });

      if (!cancelled) {
        if (res) {
          setServerItems(res.items);
          setServerMatchedTotal(res.total_matched);
          setServerTotalCity(res.total_city_buildings);
          setServerQueryMs(res.query_ms);
        } else {
          setServerItems(null);
        }
        setIsFetchingServer(false);
      }
    }, 180);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [
    isOpen,
    serverQueryEnabled,
    region,
    scenarioId,
    searchTerm,
    damageFilter,
    floorFilter,
    pageOffset,
  ]);

  // Client-side filtered fallback (used when offline)
  const clientFilteredBuildings = useMemo(() => {
    if (serverQueryEnabled && serverItems !== null) {
      return serverItems;
    }
    return buildings.filter((b) => {
      if (searchTerm.trim() !== '') {
        const query = searchTerm.toLowerCase();
        const matchesName = b.name.toLowerCase().includes(query);
        const matchesId = b.id.toLowerCase().includes(query);
        const matchesType = b.typology_label.toLowerCase().includes(query);
        if (!matchesName && !matchesId && !matchesType) return false;
      }
      if (damageFilter !== 'all' && b.damage_grade !== damageFilter) return false;
      if (floorFilter === 'low' && b.floors > 4) return false;
      if (floorFilter === 'mid' && (b.floors < 5 || b.floors > 8)) return false;
      if (floorFilter === 'high' && b.floors < 9) return false;
      return true;
    });
  }, [serverQueryEnabled, serverItems, buildings, searchTerm, damageFilter, floorFilter]);

  const activeItems = serverQueryEnabled && serverItems !== null ? serverItems : clientFilteredBuildings;

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el || !isOpen) return;
    const updateHeight = () => setViewportHeight(el.clientHeight || 520);
    updateHeight();
    window.addEventListener('resize', updateHeight);
    return () => window.removeEventListener('resize', updateHeight);
  }, [isOpen]);

  const totalListCount = activeItems.length;
  const { startIndex: startIdx, endIndex: endIdx, topSpacerPx, bottomSpacerPx } =
    computeVirtualWindow({
      totalItems: totalListCount,
      scrollTop,
      viewportHeight,
      itemHeight: ITEM_HEIGHT,
      overscan: OVERSCAN,
    });
  const windowedItems = activeItems.slice(startIdx, endIdx);

  if (!isOpen) return null;

  const displayMatched =
    serverQueryEnabled && serverItems !== null ? serverMatchedTotal : activeItems.length;
  const displayCityTotal =
    serverQueryEnabled && serverItems !== null
      ? serverTotalCity
      : totalCityBuildings ?? buildings.length;

  return (
    <div className="fixed inset-y-0 right-0 w-96 z-50 bg-slate-900/95 border-l border-slate-700/80 shadow-2xl backdrop-blur-xl flex flex-col transition-transform duration-300">
      {/* Header */}
      <div className="p-4 border-b border-slate-800 bg-slate-950/80 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
            <Building className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-white">Yapı Envanteri & Filtre</h2>
            <span className="text-[11px] text-slate-400 block">
              {displayMatched.toLocaleString('tr-TR')} / {displayCityTotal.toLocaleString('tr-TR')} bina
              {serverQueryMs !== null ? ` • DuckDB ${serverQueryMs} ms` : ''}
            </span>
          </div>
        </div>
        <button
          onClick={onClose}
          className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Search & Filter Controls */}
      <div className="p-3 border-b border-slate-800/80 bg-slate-900/80 space-y-2.5">
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Bina ID, mahalle veya yapı tipi ara..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 bg-slate-800/90 border border-slate-700 rounded-lg text-xs text-white placeholder-slate-400 focus:outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500 transition-all"
          />
        </div>

        {/* Damage State Pills */}
        <div className="flex flex-wrap gap-1 text-[11px]">
          {[
            { id: 'all', label: 'Tümü' },
            { id: 'D4_Collapse', label: 'Yıkık (DS4)' },
            { id: 'D3_Extensive', label: 'Ağır (DS3)' },
            { id: 'D2_Moderate', label: 'Orta (DS2)' },
            { id: 'D1_Slight', label: 'Hafif (DS1)' },
          ].map((pill) => (
            <button
              key={pill.id}
              onClick={() => setDamageFilter(pill.id)}
              className={`px-2 py-1 rounded-md font-medium transition-all ${
                damageFilter === pill.id
                  ? 'bg-cyan-500 text-white font-bold'
                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
              }`}
            >
              {pill.label}
            </button>
          ))}
        </div>

        {/* Floor Filter */}
        <div className="flex items-center gap-1.5 text-[11px] text-slate-400 pt-1">
          <span className="shrink-0 flex items-center gap-1">
            <Filter className="w-3 h-3 text-cyan-400" />
            <span>Kat:</span>
          </span>
          {[
            { id: 'all', label: 'Hepsi' },
            { id: 'low', label: '1-4 Kat' },
            { id: 'mid', label: '5-8 Kat' },
            { id: 'high', label: '9+ Kat' },
          ].map((fl) => (
            <button
              key={fl.id}
              onClick={() => setFloorFilter(fl.id)}
              className={`px-2 py-0.5 rounded text-[10px] ${
                floorFilter === fl.id
                  ? 'bg-slate-700 text-white font-semibold'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              {fl.label}
            </button>
          ))}
        </div>
      </div>

      {/* Windowed Virtualized List */}
      <div
        ref={scrollContainerRef}
        onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
        className="flex-1 overflow-y-auto px-3 py-2"
      >
        {isFetchingServer && activeItems.length === 0 ? (
          <div className="text-center py-12 text-cyan-400 text-xs">
            DuckDB envanter sorgulanıyor...
          </div>
        ) : activeItems.length === 0 ? (
          <div className="text-center py-12 text-slate-500 text-xs">
            Arama kriterine uygun bina bulunamadı.
          </div>
        ) : (
          <div>
            {topSpacerPx > 0 && <div style={{ height: `${topSpacerPx}px` }} />}
            <div className="space-y-2">
              {windowedItems.map((bld) => {
                const isSevere =
                  bld.damage_grade === 'D4_Collapse' || bld.damage_grade === 'D3_Extensive';
                return (
                  <div
                    key={bld.id}
                    onClick={() => onSelectBuilding(bld)}
                    style={{ height: `${ITEM_HEIGHT - 8}px` }}
                    className="p-2.5 rounded-xl bg-slate-800/60 hover:bg-slate-800 border border-slate-700/50 hover:border-cyan-500/60 cursor-pointer transition-all group flex flex-col justify-between"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="space-y-0.5 min-w-0">
                        <span className="text-xs font-bold text-white group-hover:text-cyan-300 transition-colors block truncate">
                          {bld.name}
                        </span>
                        <span className="text-[10px] text-slate-400 font-mono block truncate">
                          {bld.id} • {bld.floors} Kat ({bld.height}m)
                        </span>
                      </div>
                      <span
                        className={`hazard-badge text-[10px] shrink-0 ${
                          bld.damage_grade === 'D4_Collapse'
                            ? 'badge-catastrophic'
                            : bld.damage_grade === 'D3_Extensive'
                            ? 'badge-severe'
                            : bld.damage_grade === 'D2_Moderate'
                            ? 'badge-warning'
                            : 'status-online'
                        }`}
                      >
                        {bld.damage_grade}
                      </span>
                    </div>

                    <div className="pt-1.5 border-t border-slate-700/40 flex items-center justify-between text-[11px]">
                      <span className="text-slate-400">
                        Göçme Riski:{' '}
                        <strong
                          className={`font-mono ${isSevere ? 'text-rose-400' : 'text-emerald-400'}`}
                        >
                          %{(bld.p_collapse * 100).toFixed(1)}
                        </strong>
                      </span>

                      <span className="text-cyan-400 group-hover:translate-x-0.5 transition-transform flex items-center gap-1 font-medium text-[10px]">
                        <span>İncele</span>
                        <ChevronRight className="w-3 h-3" />
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
            {bottomSpacerPx > 0 && <div style={{ height: `${bottomSpacerPx}px` }} />}
          </div>
        )}
      </div>

      {/* Pagination Footer (Server Mode across 100k - 1.34M stock) */}
      {serverQueryEnabled && serverItems !== null && serverMatchedTotal > PAGE_SIZE && (
        <div className="p-2.5 border-t border-slate-800 bg-slate-950/90 flex items-center justify-between text-[11px] text-slate-300">
          <button
            disabled={pageOffset === 0 || isFetchingServer}
            onClick={() => setPageOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
            className="flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Önceki</span>
          </button>
          <span className="font-mono text-[10px] text-slate-400">
            {(pageOffset + 1).toLocaleString('tr-TR')}–
            {Math.min(pageOffset + PAGE_SIZE, serverMatchedTotal).toLocaleString('tr-TR')} /{' '}
            {serverMatchedTotal.toLocaleString('tr-TR')}
          </span>
          <button
            disabled={pageOffset + PAGE_SIZE >= serverMatchedTotal || isFetchingServer}
            onClick={() => setPageOffset((prev) => prev + PAGE_SIZE)}
            className="flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <span>Sonraki</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
};
