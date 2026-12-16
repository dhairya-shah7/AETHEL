import React, { useEffect, useState } from 'react';
import { Moon, Sun, Cpu, HardDrive, ShieldCheck, GitPullRequest, ArrowRight } from 'lucide-react';
import {
  EnterpriseOverview,
  fetchEnterpriseOverview,
  wakeEnterpriseEnv,
  keepEnterpriseEnvAwake,
  archiveEnterpriseVolume,
} from '../services/api';

interface EnterpriseFinOpsPanelProps {
  onNavigateNext?: () => void;
}

export const EnterpriseFinOpsPanel: React.FC<EnterpriseFinOpsPanelProps> = ({ onNavigateNext }) => {
  const [data, setData] = useState<EnterpriseOverview | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = async () => {
    const res = await fetchEnterpriseOverview();
    setData(res);
  };

  useEffect(() => {
    load();
  }, []);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  };

  const handleWake = async (envId: string) => {
    const res = await wakeEnterpriseEnv(envId);
    showToast(res.message || `Wake-on-Demand triggered for ${envId}.`);
    await load();
  };

  const handleKeepAwake = async (envId: string) => {
    const res = await keepEnterpriseEnvAwake(envId, 2);
    showToast(res.message || `${envId} pinned AWAKE for 2h.`);
    await load();
  };

  const handleArchive = async (volumeId: string) => {
    const res = await archiveEnterpriseVolume(volumeId);
    showToast(res.message || `Safety snapshot created before archiving ${volumeId}.`);
    await load();
  };

  if (!data) {
    return <div style={{ color: '#DAF1DE', padding: 24 }}>Loading Enterprise FinOps Engine...</div>;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24, maxWidth: 1280, margin: '0 auto', width: '100%' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 2, color: '#bbf451' }}>
            ENTERPRISE CLOUD MODE (NON-AI)
          </span>
          <h2 style={{ fontSize: 'clamp(22px, 4vw, 30px)', fontWeight: 800, color: '#FFFFFF', marginTop: 4 }}>
            Autonomous Non-AI FinOps &amp; GreenOps
          </h2>
          <p style={{ fontSize: 13, color: 'var(--c-sage)', marginTop: 6 }}>
            Activity-based Auto-Sleep for dev/staging, P95 CPU/RAM Right-Sizing, Snapshot-Before-Delete storage quarantine, and GitHub PR cost guardrails.
          </p>
        </div>
        <div className="liquid-card" style={{ padding: '12px 18px', borderColor: 'rgba(187, 244, 81, 0.4)' }}>
          <div style={{ fontSize: 11, color: 'var(--c-sage)', fontWeight: 700 }}>TOTAL MONTHLY SAVINGS OPPORTUNITY</div>
          <div style={{ fontSize: 24, fontWeight: 900, color: '#bbf451' }}>
            ${data.total_monthly_opportunity_usd.toLocaleString('en-US', { minimumFractionDigits: 2 })}/mo
          </div>
        </div>
      </div>

      {toast && (
        <div style={{
          padding: '12px 16px',
          borderRadius: 12,
          background: 'rgba(187, 244, 81, 0.14)',
          border: '1px solid rgba(187, 244, 81, 0.45)',
          color: '#DAF1DE',
          fontSize: 13,
          fontWeight: 600,
        }}>
          {toast}
        </div>
      )}

      {/* 1. Smart Auto-Sleep */}
      <div className="liquid-card" style={{ padding: 22 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Moon size={18} color="#bbf451" />
            <h3 style={{ fontSize: 16, fontWeight: 800, color: '#FFFFFF' }}>1. Smart Auto-Sleep (Dev &amp; Staging)</h3>
          </div>
          <span style={{ fontSize: 12, fontWeight: 700, color: '#bbf451' }}>
            Saved: ${data.auto_sleep.total_monthly_saved_usd.toFixed(2)}/mo
          </span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 }}>
          {data.auto_sleep.environments.map((env) => (
            <div key={env.env_id} style={{
              padding: 14,
              borderRadius: 12,
              background: 'rgba(2, 13, 14, 0.65)',
              border: '1px solid rgba(142, 182, 155, 0.22)',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontWeight: 700, color: '#FFFFFF', fontSize: 14 }}>{env.env_id}</span>
                <span style={{
                  fontSize: 11,
                  fontWeight: 800,
                  padding: '3px 8px',
                  borderRadius: 999,
                  background: env.status === 'SLEEPING' ? 'rgba(56, 189, 248, 0.16)' : env.status === 'AWAKE' ? 'rgba(187, 244, 81, 0.16)' : 'rgba(250, 204, 21, 0.16)',
                  color: env.status === 'SLEEPING' ? '#38bdf8' : env.status === 'AWAKE' ? '#bbf451' : '#facc15',
                }}>
                  {env.status}
                </span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
                {env.cloud} • {env.instances_count}× {env.instance_type} • Active users: {env.active_users.length}
              </div>
              <div style={{ fontSize: 12, color: '#DAF1DE' }}>
                Slept {env.hours_slept_month}h/mo → <strong>${env.monthly_saved_usd.toFixed(2)} saved</strong>
              </div>
              <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
                <button
                  onClick={() => handleWake(env.env_id)}
                  style={{
                    flex: 1,
                    padding: '6px 10px',
                    borderRadius: 8,
                    border: '1px solid rgba(187, 244, 81, 0.4)',
                    background: 'rgba(187, 244, 81, 0.12)',
                    color: '#bbf451',
                    fontSize: 11,
                    fontWeight: 700,
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 4,
                  }}
                >
                  <Sun size={12} /> Wake on Demand
                </button>
                <button
                  onClick={() => handleKeepAwake(env.env_id)}
                  style={{
                    padding: '6px 10px',
                    borderRadius: 8,
                    border: '1px solid rgba(142, 182, 155, 0.35)',
                    background: 'transparent',
                    color: '#DAF1DE',
                    fontSize: 11,
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Keep Awake 2h
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 2. CPU & RAM Right-Sizing */}
      <div className="liquid-card" style={{ padding: 22 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Cpu size={18} color="#bbf451" />
            <h3 style={{ fontSize: 16, fontWeight: 800, color: '#FFFFFF' }}>2. CPU &amp; RAM Right-Sizing (P95 Rolling Window)</h3>
          </div>
          <span style={{ fontSize: 12, fontWeight: 700, color: '#bbf451' }}>
            Target Savings: ${data.rightsizing.total_monthly_savings_usd.toFixed(2)}/mo
          </span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 }}>
          {data.rightsizing.recommendations.map((rec) => (
            <div key={rec.service_name} style={{
              padding: 14,
              borderRadius: 12,
              background: 'rgba(2, 13, 14, 0.65)',
              border: '1px solid rgba(142, 182, 155, 0.22)',
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
            }}>
              <div style={{ fontWeight: 700, color: '#FFFFFF', fontSize: 14 }}>{rec.service_name}</div>
              <div style={{ fontSize: 12, color: '#bbf451', fontWeight: 700 }}>
                {rec.node_count}× {rec.current_instance} → {rec.recommended_instance}
              </div>
              <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
                P95 CPU: {rec.cpu_p95_pct}% • P95 RAM: {rec.ram_p95_pct}% • DB Conn: {rec.db_conn_pct}%
              </div>
              <div style={{ fontSize: 13, color: '#DAF1DE', marginTop: 4 }}>
                ${rec.current_monthly_usd.toFixed(0)} → ${rec.target_monthly_usd.toFixed(0)}/mo (<strong>Save ${rec.monthly_savings_usd.toFixed(2)}/mo</strong>)
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 3. Safe Storage Quarantine */}
      <div className="liquid-card" style={{ padding: 22 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <HardDrive size={18} color="#bbf451" />
            <h3 style={{ fontSize: 16, fontWeight: 800, color: '#FFFFFF' }}>
              3. Safe Storage Quarantine (Snapshot-Before-Delete)
            </h3>
          </div>
          <span style={{ fontSize: 12, color: 'var(--c-sage)' }}>
            {data.storage_quarantine.cooling_off_days}d cooling-off • {data.storage_quarantine.snapshot_retention_days}d snapshot retention
          </span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 14 }}>
          {data.storage_quarantine.volumes.map((vol) => (
            <div key={vol.volume_id} style={{
              padding: 14,
              borderRadius: 12,
              background: 'rgba(2, 13, 14, 0.65)',
              border: '1px solid rgba(142, 182, 155, 0.22)',
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <span style={{ fontWeight: 700, color: '#FFFFFF', fontSize: 13 }}>{vol.name}</span>
                <span style={{ fontSize: 10, fontWeight: 800, color: vol.status === 'PROTECTED' ? '#38bdf8' : '#bbf451' }}>
                  {vol.status}
                </span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
                {vol.size_gb} GB ({vol.volume_type}) • Unattached {vol.unattached_days}d • Owner: {vol.owner}
              </div>
              {vol.status === 'QUARANTINE_ELIGIBLE' && (
                <button
                  onClick={() => handleArchive(vol.volume_id)}
                  style={{
                    marginTop: 6,
                    padding: '6px 10px',
                    borderRadius: 8,
                    border: '1px solid rgba(187, 244, 81, 0.45)',
                    background: 'rgba(187, 244, 81, 0.14)',
                    color: '#bbf451',
                    fontSize: 11,
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  Snapshot &amp; Archive (Save ${vol.projected_savings_usd.toFixed(2)}/mo)
                </button>
              )}
              {vol.status === 'PROTECTED' && (
                <div style={{ fontSize: 11, color: '#38bdf8', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <ShieldCheck size={12} /> Protected by DeleteLock / Production tag
                </div>
              )}
              {vol.status === 'ARCHIVED_TO_SNAPSHOT' && (
                <div style={{ fontSize: 11, color: '#bbf451' }}>
                  ✓ Archived to {vol.snapshot_id} (Saving ${vol.projected_savings_usd.toFixed(2)}/mo)
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* 4. GitHub PR Cost Guardrail Preview */}
      <div className="liquid-card" style={{ padding: 20, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <GitPullRequest size={20} color="#bbf451" />
          <div>
            <div style={{ fontWeight: 800, color: '#FFFFFF', fontSize: 14 }}>4. Shift-Left GitHub PR Cost Guardrail Active</div>
            <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
              Workflow <code>.github/workflows/aethel-finops.yml</code> audits Terraform &amp; Kubernetes PRs before merge.
            </div>
          </div>
        </div>
        {onNavigateNext && (
          <button
            onClick={onNavigateNext}
            style={{
              padding: '10px 18px',
              borderRadius: 999,
              border: 'none',
              background: '#bbf451',
              color: '#051f20',
              fontWeight: 800,
              fontSize: 12,
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: 6,
            }}
          >
            Open Savings Calculator <ArrowRight size={14} />
          </button>
        )}
      </div>
    </div>
  );
};
