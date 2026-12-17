import React, { useEffect, useState } from 'react';
import { Moon, Sun, Cpu, HardDrive, ShieldCheck, GitPullRequest, ArrowRight } from 'lucide-react';
import {
  EnterpriseOverview,
  fetchEnterpriseOverview,
  wakeEnterpriseEnv,
  keepEnterpriseEnvAwake,
  archiveEnterpriseVolume,
  registerEnterpriseEnv,
  tickEnterpriseIdle,
  analyzeEnterpriseRightSize,
  runEnterprisePrAudit,
} from '../services/api';

interface EnterpriseFinOpsPanelProps {
  onNavigateNext?: () => void;
}

export const EnterpriseFinOpsPanel: React.FC<EnterpriseFinOpsPanelProps> = ({ onNavigateNext }) => {
  const [data, setData] = useState<EnterpriseOverview | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [newEnvId, setNewEnvId] = useState('qa-sandbox-api');
  const [newEnvInstance, setNewEnvInstance] = useState('c5.xlarge');
  const [svcName, setSvcName] = useState('inventory-sync-api');
  const [svcInstance, setSvcInstance] = useState('c5.4xlarge');
  const [svcCpu, setSvcCpu] = useState(14);
  const [svcRam, setSvcRam] = useState(18);
  const [prInput, setPrInput] = useState('resource "aws_instance" "api" {\n  instance_type = "c5.4xlarge"\n}');
  const [prOutput, setPrOutput] = useState<string | null>(null);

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
    if (res.fallback && data) {
      setData({
        ...data,
        auto_sleep: {
          ...data.auto_sleep,
          environments: data.auto_sleep.environments.map((e) =>
            e.env_id === envId
              ? { ...e, status: 'AWAKE', idle_minutes: 0, active_users: e.active_users.length ? e.active_users : ['engineer@acme.io'] }
              : e
          ),
        },
      });
    } else {
      await load();
    }
  };

  const handleKeepAwake = async (envId: string) => {
    const res = await keepEnterpriseEnvAwake(envId, 2);
    showToast(res.message || `${envId} pinned AWAKE for 2h.`);
    if (res.fallback && data) {
      setData({
        ...data,
        auto_sleep: {
          ...data.auto_sleep,
          environments: data.auto_sleep.environments.map((e) =>
            e.env_id === envId ? { ...e, status: 'AWAKE', idle_minutes: 0 } : e
          ),
        },
      });
    } else {
      await load();
    }
  };

  const handleArchive = async (volumeId: string) => {
    const res = await archiveEnterpriseVolume(volumeId);
    showToast(res.message || `Safety snapshot created before archiving ${volumeId}.`);
    if (res.fallback && data) {
      const updated = data.storage_quarantine.volumes.map((v) =>
        v.volume_id === volumeId ? { ...v, status: 'ARCHIVED_TO_SNAPSHOT' as const, snapshot_id: res.snapshot_id } : v
      );
      setData({
        ...data,
        storage_quarantine: {
          ...data.storage_quarantine,
          volumes: updated,
        },
      });
    } else {
      await load();
    }
  };

  const handleRegisterEnv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEnvId.trim()) return;
    const res = await registerEnterpriseEnv({
      env_id: newEnvId.trim(),
      cloud: 'aws',
      instance_type: newEnvInstance,
      instances_count: 2,
      idle_timeout_min: 30,
    });
    showToast(`Registered ${newEnvId.trim()} (${newEnvInstance}) for Auto-Sleep monitoring.`);
    if (res.fallback && data && res.environment) {
      const exists = data.auto_sleep.environments.some((x) => x.env_id === res.environment.env_id);
      const nextEnvs = exists
        ? data.auto_sleep.environments.map((x) => (x.env_id === res.environment.env_id ? res.environment : x))
        : [...data.auto_sleep.environments, res.environment];
      setData({
        ...data,
        auto_sleep: { ...data.auto_sleep, environments: nextEnvs },
      });
    } else {
      await load();
    }
  };

  const handleTickIdle = async () => {
    const res = await tickEnterpriseIdle(15);
    if (res.fallback && data) {
      const slept: string[] = [];
      const nextEnvs = data.auto_sleep.environments.map((e) => {
        if (e.active_users.length > 0) return { ...e, status: 'AWAKE' as const, idle_minutes: 0 };
        const nextMin = e.idle_minutes + 15;
        const nextStatus = nextMin >= e.idle_timeout_min ? ('SLEEPING' as const) : ('IDLE_COUNTDOWN' as const);
        if (nextStatus === 'SLEEPING' && e.status !== 'SLEEPING') slept.push(e.env_id);
        return { ...e, idle_minutes: nextMin, status: nextStatus };
      });
      showToast(slept.length ? `Slept idle environments: ${slept.join(', ')}` : 'Advanced idle timers by +15m.');
      setData({ ...data, auto_sleep: { ...data.auto_sleep, environments: nextEnvs } });
    } else {
      showToast(
        res.newly_slept?.length
          ? `Slept idle environments: ${res.newly_slept.join(', ')}`
          : 'Advanced idle timers by +15m.'
      );
      await load();
    }
  };

  const handleAnalyzeRightSize = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await analyzeEnterpriseRightSize({
      service_name: svcName,
      cloud_provider: 'aws',
      instance_type: svcInstance,
      node_count: 4,
      cpu_p95_pct: svcCpu,
      ram_p95_pct: svcRam,
      db_conn_pct: 20,
    });
    showToast(`${res.service_name}: ${res.current_instance} → ${res.recommended_instance} ($${res.monthly_savings_usd}/mo saved)`);
    if (res.fallback && data) {
      const filtered = data.rightsizing.recommendations.filter((r) => r.service_name !== res.service_name);
      const nextRecs = [res, ...filtered];
      const total = Number(nextRecs.reduce((s, r) => s + r.monthly_savings_usd, 0).toFixed(2));
      setData({ ...data, rightsizing: { recommendations: nextRecs, total_monthly_savings_usd: total } });
    } else {
      await load();
    }
  };

  const handlePrAudit = async () => {
    const baseline = 'resource "aws_instance" "api" {\n  instance_type = "c5.xlarge"\n}';
    const res = await runEnterprisePrAudit(baseline, prInput);
    setPrOutput(res.markdown || 'PR Audit complete.');
  };

  if (!data) {
    return <div style={{ color: '#DAF1DE', padding: 24 }}>Loading Enterprise FinOps Engine...</div>;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24, maxWidth: 1280, margin: '0 auto', width: '100%' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 2, color: '#bbf451' }}>
            EVERYDAY CLOUD SAVINGS (NO AI REQUIRED)
          </span>
          <h2 style={{ fontSize: 'clamp(22px, 4vw, 30px)', fontWeight: 800, color: '#FFFFFF', marginTop: 4 }}>
            Save Money on Normal Cloud Servers
          </h2>
          <p style={{ fontSize: 13, color: 'var(--c-sage)', marginTop: 6 }}>
            Turns off empty test servers at night, shrinks oversized servers, safely backs up old disks, and catches expensive code changes before launch.
          </p>
        </div>
        <div className="liquid-card" style={{ padding: '12px 18px', borderColor: 'rgba(187, 244, 81, 0.4)' }}>
          <div style={{ fontSize: 11, color: 'var(--c-sage)', fontWeight: 700 }}>ESTIMATED MONTHLY SAVINGS</div>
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
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Moon size={18} color="#bbf451" />
            <h3 style={{ fontSize: 16, fontWeight: 800, color: '#FFFFFF' }}>1. Turn Off Empty Test Servers (Auto-Sleep)</h3>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <button
              onClick={handleTickIdle}
              style={{
                padding: '5px 10px',
                borderRadius: 8,
                border: '1px solid rgba(142, 182, 155, 0.35)',
                background: 'rgba(2, 13, 14, 0.65)',
                color: '#DAF1DE',
                fontSize: 11,
                fontWeight: 700,
                cursor: 'pointer',
              }}
            >
              Test +15m Idle
            </button>
            <span style={{ fontSize: 12, fontWeight: 700, color: '#bbf451' }}>
              Saved: ${data.auto_sleep.total_monthly_saved_usd.toFixed(2)}/mo
            </span>
          </div>
        </div>
        <p style={{ fontSize: 12, color: 'var(--c-sage)', margin: '0 0 12px 0' }}>
          Only sleeps when nobody is using it. Wakes up automatically if someone works late or on weekends.
        </p>
        <form onSubmit={handleRegisterEnv} style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
          <input
            value={newEnvId}
            onChange={(e) => setNewEnvId(e.target.value)}
            placeholder="env-id (e.g. qa-sandbox-api)"
            style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.7)', color: '#fff', fontSize: 12 }}
          />
          <select
            value={newEnvInstance}
            onChange={(e) => setNewEnvInstance(e.target.value)}
            style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid rgba(142,182,155,0.3)', background: '#051f20', color: '#fff', fontSize: 12 }}
          >
            <option value="c5.xlarge">c5.xlarge</option>
            <option value="m5.xlarge">m5.xlarge</option>
            <option value="m5.large">m5.large</option>
          </select>
          <button type="submit" style={{ padding: '6px 12px', borderRadius: 8, border: 'none', background: '#bbf451', color: '#051f20', fontSize: 12, fontWeight: 800, cursor: 'pointer' }}>
            + Add Server
          </button>
        </form>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 }}>
          {data.auto_sleep.environments.map((env) => {
            const statusLabel =
              env.status === 'SLEEPING' ? 'SLEEPING' : env.status === 'AWAKE' ? 'IN USE' : 'GOING TO SLEEP';
            return (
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
                  {statusLabel}
                </span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
                {env.cloud} • {env.instances_count}× {env.instance_type} • People using it: {env.active_users.length}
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
                  <Sun size={12} /> Wake Up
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
                  Keep On 2h
                </button>
              </div>
            </div>
          );
          })}
        </div>
      </div>

      {/* 2. CPU & RAM Right-Sizing */}
      <div className="liquid-card" style={{ padding: 22 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Cpu size={18} color="#bbf451" />
            <h3 style={{ fontSize: 16, fontWeight: 800, color: '#FFFFFF' }}>2. Shrink Oversized Servers (Right-Sizing)</h3>
          </div>
          <span style={{ fontSize: 12, fontWeight: 700, color: '#bbf451' }}>
            Target Savings: ${data.rightsizing.total_monthly_savings_usd.toFixed(2)}/mo
          </span>
        </div>
        <p style={{ fontSize: 12, color: 'var(--c-sage)', margin: '0 0 12px 0' }}>
          Checks busy-hour usage over 7–14 days. If a big server is mostly empty, it suggests the exact cheaper size.
        </p>
        <form onSubmit={handleAnalyzeRightSize} style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap', alignItems: 'center' }}>
          <input value={svcName} onChange={(e) => setSvcName(e.target.value)} placeholder="App or service name" style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.7)', color: '#fff', fontSize: 12 }} />
          <select value={svcInstance} onChange={(e) => setSvcInstance(e.target.value)} style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid rgba(142,182,155,0.3)', background: '#051f20', color: '#fff', fontSize: 12 }}>
            <option value="c5.4xlarge">c5.4xlarge (Large)</option>
            <option value="c5.xlarge">c5.xlarge (Small)</option>
            <option value="m5.xlarge">m5.xlarge (Medium)</option>
            <option value="m5.large">m5.large (Small)</option>
            <option value="db.m6i.xlarge">db.m6i.xlarge (Database)</option>
          </select>
          <label style={{ fontSize: 11, color: 'var(--c-sage)' }}>Busy CPU %
            <input type="number" min={1} max={100} value={svcCpu} onChange={(e) => setSvcCpu(Number(e.target.value))} style={{ width: 52, marginLeft: 6, padding: '4px 6px', borderRadius: 6, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.7)', color: '#fff', fontSize: 12 }} />
          </label>
          <label style={{ fontSize: 11, color: 'var(--c-sage)' }}>Busy RAM %
            <input type="number" min={1} max={100} value={svcRam} onChange={(e) => setSvcRam(Number(e.target.value))} style={{ width: 52, marginLeft: 6, padding: '4px 6px', borderRadius: 6, border: '1px solid rgba(142,182,155,0.3)', background: 'rgba(2,13,14,0.7)', color: '#fff', fontSize: 12 }} />
          </label>
          <button type="submit" style={{ padding: '6px 12px', borderRadius: 8, border: 'none', background: '#bbf451', color: '#051f20', fontSize: 12, fontWeight: 800, cursor: 'pointer' }}>
            Check Server
          </button>
        </form>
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
                Peak CPU: {rec.cpu_p95_pct}% • Peak Memory: {rec.ram_p95_pct}% • Database Load: {rec.db_conn_pct}%
              </div>
              <div style={{ fontSize: 13, color: rec.status === 'UPSIZE_RECOMMENDED' ? '#facc15' : '#DAF1DE', marginTop: 4 }}>
                {rec.status === 'UPSIZE_RECOMMENDED' ? (
                  <>High load — scale up: ${rec.current_monthly_usd.toFixed(0)} → ${rec.target_monthly_usd.toFixed(0)}/mo</>
                ) : rec.status === 'RIGHT_SIZED' ? (
                  <>Already right-sized (${rec.current_monthly_usd.toFixed(0)}/mo)</>
                ) : (
                  <>${rec.current_monthly_usd.toFixed(0)} → ${rec.target_monthly_usd.toFixed(0)}/mo (<strong>Save ${rec.monthly_savings_usd.toFixed(2)}/mo</strong>)</>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 3. Safe Storage Quarantine */}
      <div className="liquid-card" style={{ padding: 22 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <HardDrive size={18} color="#bbf451" />
            <h3 style={{ fontSize: 16, fontWeight: 800, color: '#FFFFFF' }}>
              3. Clean Up Old Unused Disks Safely
            </h3>
          </div>
          <span style={{ fontSize: 12, color: 'var(--c-sage)' }}>
            Waits {data.storage_quarantine.cooling_off_days} days • Keeps backup {data.storage_quarantine.snapshot_retention_days} days
          </span>
        </div>
        <p style={{ fontSize: 12, color: 'var(--c-sage)', margin: '0 0 12px 0' }}>
          Never deletes blindly. Skips protected/production disks, notifies the owner, and saves a compressed backup first.
        </p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 14 }}>
          {data.storage_quarantine.volumes.map((vol) => {
            const volLabel =
              vol.status === 'QUARANTINE_ELIGIBLE'
                ? 'Ready to Back Up'
                : vol.status === 'PROTECTED'
                ? 'Protected'
                : vol.status === 'COOLING_OFF'
                ? 'Waiting (New)'
                : 'Backed Up';
            return (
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
                  {volLabel}
                </span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
                {vol.size_gb} GB • Unused for {vol.unattached_days} days • Team: {vol.owner}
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
                  Back Up &amp; Save ${vol.projected_savings_usd.toFixed(2)}/mo
                </button>
              )}
              {vol.status === 'PROTECTED' && (
                <div style={{ fontSize: 11, color: '#38bdf8', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <ShieldCheck size={12} /> Protected (Production / Locked)
                </div>
              )}
              {vol.status === 'ARCHIVED_TO_SNAPSHOT' && (
                <div style={{ fontSize: 11, color: '#bbf451' }}>
                  ✓ Backed up ({vol.snapshot_id}) • Saving ${vol.projected_savings_usd.toFixed(2)}/mo
                </div>
              )}
            </div>
          );
          })}
        </div>
      </div>

      {/* 4. GitHub PR Cost Guardrail Live Tester */}
      <div className="liquid-card" style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <GitPullRequest size={20} color="#bbf451" />
            <div>
              <div style={{ fontWeight: 800, color: '#FFFFFF', fontSize: 14 }}>4. Catch Expensive Mistakes Before Launch (GitHub Check)</div>
              <div style={{ fontSize: 12, color: 'var(--c-sage)' }}>
                Automatically checks code updates on GitHub and warns your team if a new server will spike the monthly bill.
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              onClick={handlePrAudit}
              style={{ padding: '8px 14px', borderRadius: 999, border: '1px solid rgba(187, 244, 81, 0.45)', background: 'rgba(187, 244, 81, 0.14)', color: '#bbf451', fontWeight: 700, fontSize: 12, cursor: 'pointer' }}
            >
              Check Cost Impact
            </button>
            {onNavigateNext && (
              <button
                onClick={onNavigateNext}
                style={{
                  padding: '8px 16px',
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
        <textarea
          value={prInput}
          onChange={(e) => setPrInput(e.target.value)}
          rows={3}
          style={{ width: '100%', padding: 10, borderRadius: 8, border: '1px solid rgba(142,182,155,0.25)', background: 'rgba(2,13,14,0.75)', color: '#DAF1DE', fontFamily: 'monospace', fontSize: 12 }}
        />
        {prOutput && (
          <pre style={{ margin: 0, padding: 12, borderRadius: 8, background: 'rgba(2,13,14,0.9)', color: '#bbf451', fontSize: 11, overflowX: 'auto', whiteSpace: 'pre-wrap' }}>
            {prOutput}
          </pre>
        )}
      </div>
    </div>
  );
};
