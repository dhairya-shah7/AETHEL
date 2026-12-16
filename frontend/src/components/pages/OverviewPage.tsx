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
  AuditHistoryEvent,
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
  }, []);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 1280, margin: '0 auto', width: '100%' }}>
      {/* 1. SYSTEM & API DIAGNOSTICS HEADER */}
      <section className="liquid-card" style={{ padding: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 1.5, color: '#bbf451' }}>
              SYSTEM & API DIAGNOSTICS
            </span>
            <h1 style={{ fontSize: 24, fontWeight: 800, color: '#FFFFFF', margin: '4px 0 6px 0' }}>
              Kernel Health, Replacement Matrix & Persisted Audit Trail
            </h1>
            <p style={{ fontSize: 13, color: 'var(--c-sage)', margin: 0 }}>
              Live status of the FastAPI GreenOps kernel, SQLite ledger persistence, and head-to-head stack consolidation.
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
                    capability: 'Dev & Staging Smart Auto-Sleep',
                    advantage: 'Cuts 40–65% off non-prod compute without blocking night/global teams',
                    legacy_tools: 'Rigid cron scripts or AWS Instance Scheduler that shut off servers mid-work.',
                    aethel_autonomous: 'Activity-based idle leases + Wake-on-Demand proxy + 2h keep-awake overrides.',
                  },
                  {
                    capability: 'P95 CPU, RAM & DB Right-Sizing',
                    advantage: '20–35% lower monthly VM & RDS bills with zero latency regression',
                    legacy_tools: 'Kubecost / CloudWatch dashboards that only alert without exact swap targets.',
                    aethel_autonomous: 'Rolling P95 peak analysis outputs exact instance swaps & monthly USD delta.',
                  },
                  {
                    capability: 'Safe Storage Quarantine (Snapshot-Before-Delete)',
                    advantage: '70–85% savings on orphaned disks with zero data-loss risk',
                    legacy_tools: 'Manual EBS cleanup or risky scripts that delete attached/audit volumes.',
                    aethel_autonomous: '14–30d cooling-off + DeleteLock tag checks + compressed S3 safety snapshot first.',
                  },
                  {
                    capability: 'Shift-Left GitHub PR Cost Guardrail',
                    advantage: 'Stops oversized servers & legacy gp2 volumes before merge',
                    legacy_tools: 'Separate Infracost + custom OPA/tagging pipelines to maintain.',
                    aethel_autonomous: 'Built-in GitHub Action posts monthly USD & Scope 2 CO2e diff on every PR.',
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

      {/* 4. TOUR RESTART */}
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
