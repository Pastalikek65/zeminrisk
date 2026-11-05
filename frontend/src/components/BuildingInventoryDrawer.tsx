import React, { useState, useMemo } from 'react';
import { BuildingInventoryItem } from '../types';
import {
  X,
  Search,
  Building,
  Filter,
  Eye,
  ChevronRight,
  ShieldAlert,
} from 'lucide-react';

interface BuildingInventoryDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  buildings: BuildingInventoryItem[];
  onSelectBuilding: (bld: BuildingInventoryItem) => void;
}

export const BuildingInventoryDrawer: React.FC<BuildingInventoryDrawerProps> = ({
  isOpen,
  onClose,
  buildings,
  onSelectBuilding,
}) => {
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [damageFilter, setDamageFilter] = useState<string>('all');
  const [floorFilter, setFloorFilter] = useState<string>('all');

  const filteredBuildings = useMemo(() => {
    return buildings.filter((b) => {
      // Search text
      if (searchTerm.trim() !== '') {
        const query = searchTerm.toLowerCase();
        const matchesName = b.name.toLowerCase().includes(query);
        const matchesId = b.id.toLowerCase().includes(query);
        const matchesType = b.typology_label.toLowerCase().includes(query);
        if (!matchesName && !matchesId && !matchesType) return false;
      }

      // Damage filter
      if (damageFilter !== 'all') {
        if (b.damage_grade !== damageFilter) return false;
      }

      // Floor filter
      if (floorFilter === 'low' && b.floors > 4) return false;
      if (floorFilter === 'mid' && (b.floors < 5 || b.floors > 8)) return false;
      if (floorFilter === 'high' && b.floors < 9) return false;

      return true;
    });
  }, [buildings, searchTerm, damageFilter, floorFilter]);

  if (!isOpen) return null;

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
            <span className="text-[11px] text-slate-400">
              {filteredBuildings.length} / {buildings.length} bina listeleniyor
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

      {/* Search Input */}
      <div className="p-3 border-b border-slate-800/80 bg-slate-900/80 space-y-2.5">
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Bina adı, kod veya yapı tipi ara..."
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

      {/* Building List */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        {filteredBuildings.length === 0 ? (
          <div className="text-center py-12 text-slate-500 text-xs">
            Arama kriterine uygun bina bulunamadı.
          </div>
        ) : (
          filteredBuildings.map((bld) => {
            const isSevere = bld.damage_grade === 'D4_Collapse' || bld.damage_grade === 'D3_Extensive';
            return (
              <div
                key={bld.id}
                onClick={() => onSelectBuilding(bld)}
                className="p-3 rounded-xl bg-slate-800/60 hover:bg-slate-800 border border-slate-700/50 hover:border-cyan-500/60 cursor-pointer transition-all group"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <span className="text-xs font-bold text-white group-hover:text-cyan-300 transition-colors block">
                      {bld.name}
                    </span>
                    <span className="text-[10px] text-slate-400 font-mono block">
                      {bld.id} • {bld.floors} Kat ({bld.height}m)
                    </span>
                  </div>
                  <span className={`hazard-badge text-[10px] ${
                    bld.damage_grade === 'D4_Collapse' ? 'badge-catastrophic' :
                    bld.damage_grade === 'D3_Extensive' ? 'badge-severe' :
                    bld.damage_grade === 'D2_Moderate' ? 'badge-warning' : 'status-online'
                  }`}>
                    {bld.damage_grade}
                  </span>
                </div>

                <div className="mt-2 pt-2 border-t border-slate-700/40 flex items-center justify-between text-[11px]">
                  <span className="text-slate-400">
                    Göçme Riski:{' '}
                    <strong className={`font-mono ${isSevere ? 'text-rose-400' : 'text-emerald-400'}`}>
                      %{ (bld.p_collapse * 100).toFixed(1) }
                    </strong>
                  </span>

                  <span className="text-cyan-400 group-hover:translate-x-0.5 transition-transform flex items-center gap-1 font-medium text-[10px]">
                    <span>İncele</span>
                    <ChevronRight className="w-3 h-3" />
                  </span>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

