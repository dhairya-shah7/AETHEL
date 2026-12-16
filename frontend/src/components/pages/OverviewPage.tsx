import React, { useState, useEffect } from 'react';
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  ShieldCheck
} from 'lucide-react';
import { TabType } from '../Navbar';
import {
  checkBackendHealth,
  fetchAuditHistory,
  fetchLiveNodeTelemetry,
  fetchReplacementMatrix,
  generateBrsrReport,
  AuditHistoryEvent,
  BrsrResult,
  LiveNodeTelemetry,
  ReplacementMatrixResult,
  WorkloadMode
} from '../../services/api';

interface OverviewPageProps {
  onTriggerAudit: () => void;
  setActiveTab: (tab: TabType) => void;
  surgeActive: boolean;
  selectedCluster: string;
  workloadMode?: WorkloadMode;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  setActiveTab,
  workloadMode = 'ai'
}) => {
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [liveNode, setLiveNode] = useState<LiveNodeTelemetry | null>(null);
  const [matrix, setMatrix] = useState<ReplacementMatrixResult | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditHistoryEvent[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [esgCompany, setEsgCompany] = useState('Acme Technologies Ltd');
  const [esgKwhUsed, setEsgKwhUsed] = useState(850000);
  const [esgKwhSaved, setEsgKwhSaved] = useState(310000);
  const [esgReport, setEsgReport] = useState<BrsrResult | null>(null);
  const [esgLoading, setEsgLoading] = useState(false);

  const handleGenerateEsg = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setEsgLoading(true);
    try {
      const res = await generateBrsrReport({
        enterprise_name: esgCompany,
        fiscal_year: 'FY 2026-27',
        total_kwh_consumed: esgKwhUsed,
        total_kwh_saved: esgKwhSaved,
        turnover_inr_crores: 180,
      });
      setEsgReport(res);
    } finally {
      setEsgLoading(false);
    }
  };

  const loadDiagnostics = async () => {
    setRefreshing(true);
    try {
      const [healthy, node, repMatrix, events] = await Promise.all([
        checkBackendHealth(),
        fetchLiveNodeTelemetry(),
        fetchReplacementMatrix(),
        fetchAuditHistory(12)
      ]);
      setBackendHealthy(healthy);
      setLiveNode(node);
      setMatrix(repMatrix);
      setAuditEvents(events);
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadDiagnostics();
    handleGenerateEsg();
  }, []);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 1280, margin: '0 auto', width: '100%' }}>
      {/* 1. SYSTEM & API DIAGNOSTICS HEADER */}
      <section className="liquid-card" style={{ padding: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 1.5, color: '#bbf451' }}>
              SYSTEM HEALTH &amp; TOOL COMPARISON
            </span>
            <h1 style={{ fontSize: 24, fontWeight: 800, color: '#FFFFFF', margin: '4px 0 6px 0' }}>
              System Status &amp; Why Companies Use AETHEL
            </h1>
            <p style={{ fontSize: 13, color: 'var(--c-sage)', margin: 0 }}>
              Live health check of the AETHEL engine, saved event history, and how it replaces multiple separate cloud tools.
            </p>
          </div>

          <button
            type="button"
            onClick={loadDiagnostics}
            disabled={refreshing}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              padding: '9px 16px',
              borderRadius: 999,
              background: 'rgba(187, 244, 81, 0.14)',
              border: '1px solid rgba(187, 244, 81, 0.45)',
              color: '#bbf451',
              fontSize: 12,
              fontWeight: 800,
              cursor: refreshing ? 'wait' : 'pointer'
            }}
          >
            <RefreshCw size={14} />
            <span>{refreshing ? 'Refreshing...' : 'Refresh Diagnostics'}</span>
          </button>
        </div>

        {/* 3 Diagnostic Status Cards */}
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 240px), 1fr))',
          gap: 14,
          marginTop: 20
        }}>
          <div style={{ background: 'rgba(2, 13, 14, 0.78)', border: '1px solid rgba(74, 222, 128, 0.3)', borderRadius: 14, padding: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, fontWeight: 700, color: '#4ade80' }}>
              <Activity size={15} />
              <span>FASTAPI KERNEL (/api/health)</span>
            </div>
            <div style={{ fontSize: 20, fontWeight: 800, color: '#FFFFFF', marginTop: 8 }}>
              {backendHealthy === null ? 'Checking...' : backendHealthy ? 'ONLINE (200 OK)' : 'LOCAL SIMULATION'}
            </div>
            <div style={{ fontSize: 11, color: 'var(--c-sage)', marginTop: 4 }}>
              {backendHealthy ? 'Connected to live verde_cloud API' : 'Connect Colab/Docker URL on Page 1 for live calls'}
            </div>
          </div>

          <div style={{ background: 'rgba(2, 13, 14, 0.78)', border: '1px solid rgba(56, 189, 248, 0.3)', borderRadius: 14, padding: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, fontWeight: 700, color: '#38bdf8' }}>
              <Server size={15} />
              <span>TELEMETRY NODE</span>
            </div>
            <div style={{ fontSize: 20, fontWeight: 800, color: '#FFFFFF', marginTop: 8 }}>
              {liveNode?.gpu_connected ? liveNode.gpu_name : (liveNode?.hostname || 'aethel-cloud-node')}
            </div>
            <div style={{ fontSize: 11, color: 'var(--c-sage)', marginTop: 4 }}>
              {liveNode?.gpu_connected
                ? `${liveNode.gpu_temp_c}°C • ${liveNode.gpu_power_w}W`
                : `CPU ${liveNode?.cpu_percent ?? 0}% • RAM ${liveNode?.ram_used_gb ?? 0}/${liveNode?.ram_total_gb ?? 0} GB`}
            </div>
          </div>

          <div style={{ background: 'rgba(2, 13, 14, 0.78)', border: '1px solid rgba(187, 244, 81, 0.3)', borderRadius: 14, padding: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, fontWeight: 700, color: '#bbf451' }}>
              <Database size={15} />
              <span>SQLITE LEDGER (/api/audit/history)</span>
            </div>
            <div style={{ fontSize: 20, fontWeight: 800, color: '#FFFFFF', marginTop: 8 }}>
              {auditEvents.length} Persisted Events
            </div>
            <div style={{ fontSize: 11, color: 'var(--c-sage)', marginTop: 4 }}>
              Multi-tenant ZDR & A/B audit storage
            </div>
          </div>
        </div>
      </section>

      {/* 2. HEAD-TO-HEAD STACK REPLACEMENT MATRIX */}
      {matrix && (
        <section className="liquid-card" style={{ padding: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 16 }}>
            <div>
              <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 1.5, color: '#bbf451' }}>
                STACK CONSOLIDATION • {matrix.stack_consolidation.legacy_tools_count} TOOLS → {matrix.stack_consolidation.aethel_tools_count} OS
              </span>
              <h2 style={{ fontSize: 19, fontWeight: 800, color: '#FFFFFF', marginTop: 4 }}>
                Why AETHEL Replaces Fragmented Infrastructure Tools
              </h2>
            </div>
            <span style={{ fontSize: 12, fontWeight: 700, color: '#4ade80' }}>
              Avg Bill Cut: {matrix.stack_consolidation.average_enterprise_bill_cut_pct}% • {matrix.stack_consolidation.annual_admin_devops_hours_saved} DevOps hrs/yr saved
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {(workloadMode === 'enterprise'
              ? [
                  {
                    capability: 'Turn Off Empty Test Servers (Auto-Sleep)',
                    advantage: 'Cuts 40–65% off testing server bills without interrupting late-night work',
                    legacy_tools: 'Simple timers that shut off servers while engineers are still working.',
                    aethel_autonomous: 'Sleeps only when 0 people are active, and wakes up automatically on the first click.',
                  },
                  {
                    capability: 'Shrink Oversized Servers (Right-Sizing)',
                    advantage: '20–35% lower monthly server & database bills with zero slowdown',
                    legacy_tools: 'Monitoring charts that show "CPU is low" without telling you what to switch to.',
                    aethel_autonomous: 'Checks busy-hour peaks and gives the exact smaller server name & dollars saved.',
                  },
                  {
                    capability: 'Clean Up Old Unused Disks Safely',
                    advantage: '70–85% savings on forgotten storage with zero risk of losing files',
                    legacy_tools: 'Risky cleanup scripts or paying forever for old disks nobody remembers.',
                    aethel_autonomous: 'Waits 14–30 days, skips Production/Locked disks, and saves a backup before archiving.',
                  },
                  {
                    capability: 'Catch Expensive Changes Before Launch',
                    advantage: 'Stops oversized server setups before they go live and inflate the bill',
                    legacy_tools: 'Finding out about a $2,000 mistake only when the monthly cloud bill arrives.',
                    aethel_autonomous: 'Posts a clear monthly cost warning right inside GitHub before code is merged.',
                  },
                ]
              : matrix.comparison_pillars
            ).map((p, idx) => (
              <div
                key={idx}
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 240px), 1fr))',
                  gap: 14,
                  padding: 16,
                  borderRadius: 14,
                  background: 'rgba(2, 13, 14, 0.72)',
                  border: '1px solid rgba(142, 182, 155, 0.2)'
                }}
              >
                <div>
                  <div style={{ fontSize: 13, fontWeight: 800, color: '#FFFFFF' }}>{p.capability}</div>
                  <div style={{ fontSize: 11, color: '#38bdf8', marginTop: 4 }}>{p.advantage}</div>
                </div>
                <div style={{ fontSize: 12, color: '#fca5a5' }}>
                  <strong style={{ display: 'block', fontSize: 10, letterSpacing: 0.8, color: '#ef4444', marginBottom: 2 }}>LEGACY STACK</strong>
                  {p.legacy_tools}
                </div>
                <div style={{ fontSize: 12, color: '#DAF1DE' }}>
                  <strong style={{ display: 'block', fontSize: 10, letterSpacing: 0.8, color: '#bbf451', marginBottom: 2 }}>AETHEL AUTONOMOUS OS</strong>
                  {p.aethel_autonomous}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 3. PERSISTED BACKEND AUDIT LOGS (Real DB events only) */}
      <section className="liquid-card" style={{ padding: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={18} color="#bbf451" />
            <h2 style={{ fontSize: 17, fontWeight: 800, color: '#FFFFFF', margin: 0 }}>
              Persisted Backend Audit Log
            </h2>
          </div>
          <span style={{ fontSize: 11, color: 'var(--c-sage)' }}>Live from SQLite DB</span>
        </div>

        {auditEvents.length === 0 ? (
          <div style={{ fontSize: 12.5, color: 'var(--c-sage)', padding: 14, borderRadius: 10, background: 'rgba(2, 13, 14, 0.65)' }}>
            No persisted backend events loaded yet. Connect a running backend (`verde_cloud/server.py`) and run an action in Step 2 to see real SQLite audit records here.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {auditEvents.map((ev) => (
              <div
                key={ev.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 8,
                  padding: '10px 14px',
                  borderRadius: 10,
                  background: 'rgba(2, 13, 14, 0.65)',
                  border: '1px solid rgba(35, 83, 71, 0.45)',
                  fontSize: 12
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <CheckCircle2 size={14} color="#4ade80" />
                  <strong style={{ color: '#bbf451' }}>{ev.event_type}</strong>
                  <span style={{ color: '#DAF1DE' }}>{ev.summary}</span>
                </div>
                <span style={{ fontSize: 11, color: 'var(--c-sage)' }}>
                  tenant: {ev.tenant_id} • {new Date(ev.created_at * 1000).toLocaleTimeString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 4. ESG / CARBON COMPLIANCE REPORT */}
      <section className="liquid-card" style={{ padding: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 14 }}>
          <div>
            <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 1.5, color: '#bbf451' }}>
              ESG &amp; CARBON COMPLIANCE REPORT
            </span>
            <h2 style={{ fontSize: 18, fontWeight: 800, color: '#FFFFFF', margin: '4px 0 4px 0' }}>
              Automatic Green Compliance Report (SEBI BRSR / Scope 2)
            </h2>
            <p style={{ fontSize: 12.5, color: 'var(--c-sage)', margin: 0 }}>
              Turns your cloud electricity savings into an audit-ready carbon &amp; water disclosure report.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setActiveTab('governance')}
            style={{
              padding: '8px 14px',
              borderRadius: 999,
              border: '1px solid rgba(187, 244, 81, 0.4)',
              background: 'rgba(187, 244, 81, 0.12)',
              color: '#bbf451',
              fontSize: 12,
              fontWeight: 700,
              cursor: 'pointer'
            }}
          >
            Open Full ESG Page
          </button>
        </div>

        <form onSubmit={handleGenerateEsg} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 16 }}>
          <input
            value={esgCompany}
            onChange={(e) => setEsgCompany(e.target.value)}
            placeholder="Company Name"
            style={{ padding: '7px 11px', borderRadius: 8, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.75)', color: '#fff', fontSize: 12, minWidth: 190 }}
          />
          <label style={{ fontSize: 11, color: 'var(--c-sage)' }}>Electricity Used (kWh)
            <input type="number" min={100} value={esgKwhUsed} onChange={(e) => setEsgKwhUsed(Number(e.target.value))} style={{ width: 95, marginLeft: 6, padding: '6px 8px', borderRadius: 6, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.75)', color: '#fff', fontSize: 12 }} />
          </label>
          <label style={{ fontSize: 11, color: 'var(--c-sage)' }}>Electricity Saved (kWh)
            <input type="number" min={0} value={esgKwhSaved} onChange={(e) => setEsgKwhSaved(Number(e.target.value))} style={{ width: 95, marginLeft: 6, padding: '6px 8px', borderRadius: 6, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.75)', color: '#fff', fontSize: 12 }} />
          </label>
          <button
            type="submit"
            disabled={esgLoading}
            style={{ padding: '7px 14px', borderRadius: 8, border: 'none', background: '#bbf451', color: '#051f20', fontSize: 12, fontWeight: 800, cursor: 'pointer' }}
          >
            {esgLoading ? 'Generating...' : 'Generate Report'}
          </button>
          {esgReport && (
            <button
              type="button"
              onClick={() => {
                const blob = new Blob([JSON.stringify(esgReport, null, 2)], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `aethel-esg-report-${esgCompany.toLowerCase().replace(/\s+/g, '-')}.json`;
                a.click();
                URL.revokeObjectURL(url);
              }}
              style={{ padding: '7px 12px', borderRadius: 8, border: '1px solid rgba(142,182,155,0.35)', background: 'transparent', color: '#DAF1DE', fontSize: 12, fontWeight: 600, cursor: 'pointer' }}
            >
              Download JSON
            </button>
          )}
        </form>

        {esgReport && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 200px), 1fr))', gap: 12 }}>
            <div style={{ padding: 14, borderRadius: 12, background: 'rgba(2,13,14,0.72)', border: '1px solid rgba(142,182,155,0.2)' }}>
              <div style={{ fontSize: 11, color: 'var(--c-sage)', fontWeight: 700 }}>ELECTRICITY SAVED</div>
              <div style={{ fontSize: 20, fontWeight: 800, color: '#bbf451', marginTop: 4 }}>
                {esgReport.energy_metrics.energy_saved_via_verde_mwh} MWh
              </div>
            </div>
            <div style={{ padding: 14, borderRadius: 12, background: 'rgba(2,13,14,0.72)', border: '1px solid rgba(142,182,155,0.2)' }}>
              <div style={{ fontSize: 11, color: 'var(--c-sage)', fontWeight: 700 }}>CARBON AVOIDED</div>
              <div style={{ fontSize: 20, fontWeight: 800, color: '#4ade80', marginTop: 4 }}>
                {esgReport.ghg_emissions_scope2.avoided_emissions_via_verde_tco2e} tCO2
              </div>
            </div>
            <div style={{ padding: 14, borderRadius: 12, background: 'rgba(2,13,14,0.72)', border: '1px solid rgba(142,182,155,0.2)' }}>
              <div style={{ fontSize: 11, color: 'var(--c-sage)', fontWeight: 700 }}>COOLING WATER SAVED</div>
              <div style={{ fontSize: 20, fontWeight: 800, color: '#38bdf8', marginTop: 4 }}>
                {esgReport.water_impact.water_saved_kl} kL
              </div>
            </div>
            <div style={{ padding: 14, borderRadius: 12, background: 'rgba(2,13,14,0.72)', border: '1px solid rgba(142,182,155,0.2)' }}>
              <div style={{ fontSize: 11, color: 'var(--c-sage)', fontWeight: 700 }}>COMPLIANCE STATUS</div>
              <div style={{ fontSize: 14, fontWeight: 800, color: '#FFFFFF', marginTop: 6 }}>
                ✓ Audit-Ready ({esgReport.metadata.fiscal_year})
              </div>
            </div>
          </div>
        )}
      </section>

      {/* 5. TOUR RESTART */}
      <div style={{ textAlign: 'center', marginTop: 6 }}>
        <button
          onClick={() => setActiveTab('showcase')}
          className="neon-pill-btn"
          style={{
            padding: '14px 28px',
            fontSize: 14,
            fontWeight: 800,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            cursor: 'pointer'
          }}
        >
          <span>Return to Step 1: Executive Overview</span>
          <ArrowRight size={18} />
        </button>
      </div>
    </div>
  );
};
