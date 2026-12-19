import React from 'react';
import { 
  Leaf, 
  Layers, 
  Flame,
  Activity, 
  Cpu, 
  ShieldCheck, 
  Zap, 
  Terminal, 
  Store,
  Sparkles,
  Sliders
} from 'lucide-react';
import { TabType } from './Navbar';
import { WorkloadMode } from '../services/api';

interface SidebarDockProps {
  activeTab: TabType;
  setActiveTab: (tab: TabType) => void;
  workloadMode?: WorkloadMode;
  setWorkloadMode?: (mode: WorkloadMode) => void;
}

export const SidebarDock: React.FC<SidebarDockProps> = ({
  activeTab,
  setActiveTab,
  workloadMode = 'ai',
  setWorkloadMode
}) => {
  const navItems: { id: TabType; label: string; shortLabel: string; icon: React.ReactNode }[] = [
    { id: 'showcase', label: '1. Executive Overview', shortLabel: 'Overview', icon: <Sparkles size={18} /> },
    { id: 'cockpit', label: '2. Live Silicon Engine', shortLabel: 'Live Test', icon: <Cpu size={18} /> },
    { id: 'gainshare', label: '3. Cloud Savings Calculator', shortLabel: 'Savings', icon: <Zap size={18} /> },
    { id: 'overview', label: '4. System Diagnostics & Global ESG', shortLabel: 'Diagnostics', icon: <Layers size={18} /> },
  ];

  return (
    <>
      {/* A. DESKTOP FLOATING LEFT CAPSULE DOCK */}
      <aside className="sidebar-dock-desktop">
        {/* Brand Top Emblem */}
        <div 
          onClick={() => setActiveTab('showcase')}
          title="AETHEL Autonomous GreenOps"
          style={{
            width: 52,
            height: 52,
            borderRadius: '50%',
            background: 'linear-gradient(135deg, rgba(35, 83, 71, 0.95), rgba(11, 43, 38, 0.98))',
            border: '1px solid rgba(187, 244, 81, 0.45)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            boxShadow: '0 0 25px rgba(187, 244, 81, 0.3)',
            cursor: 'pointer',
            transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)'
          }}
        >
          <Leaf size={24} color="#bbf451" />
        </div>

        {/* Floating Vertical Capsule Pill */}
        <nav style={{
          background: 'rgba(5, 31, 32, 0.82)',
          backdropFilter: 'blur(30px) saturate(190%)',
          WebkitBackdropFilter: 'blur(30px) saturate(190%)',
          border: '1px solid rgba(142, 182, 155, 0.28)',
          borderRadius: 9999,
          padding: '10px 6px',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 8,
          maxHeight: '80vh',
          overflowY: 'auto',
          scrollbarWidth: 'none',
          boxShadow: '0 20px 45px -10px rgba(0, 0, 0, 0.8), inset 0 1px 0 rgba(218, 241, 222, 0.25)'
        }}>
          {navItems.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className="dock-item"
                aria-label={item.label}
                style={{
                  position: 'relative',
                  width: 42,
                  height: 42,
                  borderRadius: '50%',
                  border: 'none',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  background: isActive 
                    ? 'linear-gradient(135deg, #bbf451 0%, #84cc16 100%)' 
                    : 'transparent',
                  color: isActive ? '#020D0E' : 'var(--c-sage)',
                  boxShadow: isActive ? '0 0 22px rgba(187, 244, 81, 0.65)' : 'none',
                  transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)'
                }}
              >
                <div style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  transform: isActive ? 'scale(1.08)' : 'scale(1)',
                  transition: 'transform 0.25s ease'
                }}>
                  {item.icon}
                </div>

                {/* Tooltip on right */}
                <span className="dock-tooltip">
                  {item.label}
                </span>
              </button>
            );
          })}
        </nav>

        {/* Live System Beacon */}
        <div style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          width: 20,
          height: 20,
          borderRadius: '50%',
          background: 'rgba(11, 43, 38, 0.6)',
          border: '1px solid rgba(187, 244, 81, 0.3)'
        }}>
          <div style={{
            width: 6,
            height: 6,
            borderRadius: '50%',
            backgroundColor: '#bbf451',
            boxShadow: '0 0 10px #bbf451'
          }} />
        </div>
      </aside>

      {/* B. MOBILE & TABLET FLOATING BOTTOM NAVIGATION BAR (Safe from System Gestures) */}
      <nav className="bottom-nav-mobile" aria-label="Mobile Navigation" style={{ overflowX: 'auto', scrollbarWidth: 'none', WebkitOverflowScrolling: 'touch' }}>
        {navItems.map((item) => {
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setActiveTab(item.id)}
              className="bottom-nav-btn"
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 4,
                padding: '6px 12px',
                borderRadius: 9999,
                background: isActive 
                  ? 'linear-gradient(135deg, #bbf451 0%, #84cc16 100%)' 
                  : 'transparent',
                color: isActive ? '#020D0E' : 'var(--c-sage)',
                border: 'none',
                cursor: 'pointer',
                boxShadow: isActive ? '0 0 16px rgba(187, 244, 81, 0.55)' : 'none',
                transition: 'all 0.25s ease',
                flex: '0 0 auto',
                minWidth: 62
              }}
            >
              {item.icon}
              <span style={{ fontSize: 9.5, fontWeight: isActive ? 800 : 600, whiteSpace: 'nowrap' }}>
                {item.shortLabel}
              </span>
            </button>
          );
        })}
      </nav>

      {/* C. MOBILE & TABLET FLOATING AI / NON-AI TOGGLE ORB (Hidden on Desktop) */}
      {setWorkloadMode && (
        <button
          type="button"
          className="mobile-mode-orb"
          onClick={() => setWorkloadMode(workloadMode === 'ai' ? 'enterprise' : 'ai')}
          aria-label={workloadMode === 'ai' ? 'Switch to Non-AI mode' : 'Switch to AI mode'}
          title={workloadMode === 'ai' ? 'Tap to switch to Non-AI' : 'Tap to switch to AI'}
          style={{
            background:
              workloadMode === 'enterprise'
                ? 'linear-gradient(135deg, rgba(56, 189, 248, 0.92), rgba(14, 116, 144, 0.95))'
                : 'linear-gradient(135deg, #bbf451 0%, #65a30d 100%)',
            border:
              workloadMode === 'enterprise'
                ? '1.5px solid rgba(186, 230, 253, 0.75)'
                : '1.5px solid rgba(218, 241, 222, 0.75)',
            color: workloadMode === 'enterprise' ? '#FFFFFF' : '#051f20',
            boxShadow:
              workloadMode === 'enterprise'
                ? '0 10px 28px rgba(56, 189, 248, 0.45)'
                : '0 10px 28px rgba(187, 244, 81, 0.45)',
            gap: 2
          }}
        >
          {workloadMode === 'enterprise' ? <Layers size={18} /> : <Cpu size={18} />}
          <span style={{ fontSize: 9.5, fontWeight: 900, letterSpacing: 0.3, lineHeight: 1 }}>
            {workloadMode === 'enterprise' ? 'Non-AI' : 'AI'}
          </span>
        </button>
      )}
    </>
  );
};
