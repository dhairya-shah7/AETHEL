import React, { useState, useRef, useEffect } from 'react';
import {
  Send,
  Zap,
  ShieldCheck,
  Settings,
  Cpu,
  TrendingDown,
  Activity,
  Bot,
  User,
  Power,
  CheckCircle2,
  AlertCircle
} from 'lucide-react';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  modelUsed?: string;
  tier?: string;
  powerW?: number;
  baselinePowerW?: number;
  costPer1M?: number;
  latencyMs?: number;
  aethelEnabled?: boolean;
  liveGenerated?: boolean;
  tokens?: number;
}

interface RequestLog {
  id: string;
  prompt: string;
  tier: string;
  model: string;
  powerW: number;
  baselinePowerW: number;
  costPer1M: number;
  savedPct: number;
  cacheTokens: number;
  entropy: number;
  task: string;
  aethelEnabled: boolean;
  timestamp: string;
}

const DEFAULT_BACKEND =
  typeof window !== 'undefined' &&
  (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
    ? 'http://localhost:8000'
    : 'https://dhairya21-aethel-engine.hf.space';

const QUICK_PROMPTS = [
  { label: 'Easy: Order Status', text: 'Track my order #4821 and tell me if it shipped.' },
  { label: 'Easy: Ticket Triage', text: 'Classify whether this support ticket is billing or technical outage: I was charged twice.' },
  { label: 'Medium: Summarize', text: 'Summarize our Q3 refund policy in 3 short bullet points for a customer.' },
  { label: 'Hard: Python + SQL', text: 'Write a Python script and SQL query to detect and fix a PostgreSQL deadlock.' }
];

export default function App() {
  const [backendUrl, setBackendUrl] = useState<string>(
    () => (typeof window !== 'undefined' && localStorage.getItem('aethel_demo_backend')) || DEFAULT_BACKEND
  );
  const [groqKey, setGroqKey] = useState<string>(
    () => (typeof window !== 'undefined' && localStorage.getItem('aethel_demo_groq_key')) || ''
  );
  const [showSettings, setShowSettings] = useState(false);
  const [aethelEnabled, setAethelEnabled] = useState(true);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      text: 'Welcome to NovaCare AI Support! Ask any customer question or technical coding request. Toggle "AETHEL Gateway" ON/OFF above to watch how AETHEL routes between 8B and 70B models in real time.',
      modelUsed: 'AETHEL Gateway Ready',
      aethelEnabled: true
    }
  ]);

  const [logs, setLogs] = useState<RequestLog[]>([]);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    const cleanUrl = backendUrl.trim().replace(/\/+$/, '');
    fetch(`${cleanUrl}/api/health`, { signal: AbortSignal.timeout(3000) })
      .then((r) => setBackendOnline(r.ok))
      .catch(() => setBackendOnline(false));
  }, [backendUrl]);

  const saveSettings = (url: string, key: string) => {
    const cleaned = url.trim().replace(/\/+$/, '');
    setBackendUrl(cleaned || DEFAULT_BACKEND);
    setGroqKey(key.trim());
    if (typeof window !== 'undefined') {
      localStorage.setItem('aethel_demo_backend', cleaned || DEFAULT_BACKEND);
      localStorage.setItem('aethel_demo_groq_key', key.trim());
    }
    setShowSettings(false);
  };

  const sendPrompt = async (promptText?: string) => {
    const text = (promptText !== undefined ? promptText : input).trim();
    if (!text || loading) return;

    setInput('');
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text
    };
    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    const cleanUrl = backendUrl.trim().replace(/\/+$/, '');

    try {
      const res = await fetch(`${cleanUrl}/api/engine/route-workload`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: text,
          execute_live: true,
          api_key: groqKey || undefined
        }),
        signal: AbortSignal.timeout(18000)
      });

      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setBackendOnline(true);

      const baselineW = data.autonomous_savings_vs_unmanaged_70b?.baseline_70b_power_watts ?? 365.0;
      const routedTier = aethelEnabled ? data.routing_decision.selected_tier : 'large_70b';
      const powerW = aethelEnabled ? data.routing_decision.active_power_watts : baselineW;
      const costPer1M = aethelEnabled ? data.routing_decision.cost_per_m_tokens_usd : 1.8;
      const savedPct = aethelEnabled ? data.autonomous_savings_vs_unmanaged_70b.power_saved_pct : 0.0;
      const cacheTokens = aethelEnabled ? data.prefix_cache.prefill_tokens_reused : 0;

      const liveInf = data.live_inference;
      const modelLabel = liveInf?.executed
        ? liveInf.model_used
        : routedTier === 'small_8b'
        ? 'Llama-3.1-8B'
        : routedTier === 'medium_14b'
        ? 'Qwen-2.5-14B'
        : 'Llama-3.3-70B';

      const replyText = liveInf?.executed
        ? liveInf.response_text
        : `[Routed dynamically to ${modelLabel} via AETHEL Gateway]\n\nTask detected: ${data.prompt_stats.detected_task}\nReason: ${
            aethelEnabled
              ? data.routing_decision.decision_reason
              : 'AETHEL OFF — Unmanaged default forced request onto expensive 70B cluster.'
          }\n\n(Tip: Add a free Groq API key in Settings or run Ollama on Colab T4 to display full live generated text here.)`;

      const botMsg: ChatMessage = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: replyText,
        modelUsed: modelLabel,
        tier: routedTier,
        powerW,
        baselinePowerW: baselineW,
        costPer1M,
        latencyMs: liveInf?.executed ? liveInf.actual_latency_ms : data.routing_decision.latency_estimate_ms,
        aethelEnabled,
        liveGenerated: Boolean(liveInf?.executed),
        tokens: liveInf?.total_tokens
      };

      setMessages((prev) => [...prev, botMsg]);
      setLogs((prev) => [
        {
          id: `log-${Date.now()}`,
          prompt: text,
          tier: routedTier,
          model: modelLabel,
          powerW,
          baselinePowerW: baselineW,
          costPer1M,
          savedPct,
          cacheTokens,
          entropy: data.prompt_stats.shannon_entropy,
          task: data.prompt_stats.detected_task,
          aethelEnabled,
          timestamp: new Date().toLocaleTimeString()
        },
        ...prev
      ]);
    } catch (err: any) {
      setBackendOnline(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          role: 'assistant',
          text: `Could not reach AETHEL backend at ${cleanUrl}. Check Settings to verify your Colab T4 / Hugging Face URL (${err?.message || 'Network error'}).`
        }
      ]);
    } finally {
      setLoading(false);
    }
  };

  // Live dynamic session totals
  const totalBaselineW = logs.reduce((acc, l) => acc + l.baselinePowerW, 0);
  const totalActualW = logs.reduce((acc, l) => acc + l.powerW, 0);
  const totalSavedW = Math.max(0, totalBaselineW - totalActualW);
  const sessionPowerCutPct = totalBaselineW > 0 ? Math.round((totalSavedW / totalBaselineW) * 1000) / 10 : 0;

  const totalBaselineCost = logs.length * 1.8;
  const totalActualCost = logs.reduce((acc, l) => acc + l.costPer1M, 0);
  const sessionCostCutPct =
    totalBaselineCost > 0 ? Math.round(((totalBaselineCost - totalActualCost) / totalBaselineCost) * 1000) / 10 : 0;

  const latest = logs[0];

  return (
    <div style={{ maxWidth: 1320, margin: '0 auto', padding: '18px 16px 40px' }}>
      {/* TOP COMPANY HEADER + AETHEL GATEWAY SWITCH */}
      <header
        style={{
          background: '#ffffff',
          border: '1px solid #e2e8f0',
          borderRadius: 16,
          padding: '14px 20px',
          marginBottom: 18,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 12,
          boxShadow: '0 4px 16px rgba(15, 23, 42, 0.04)'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              width: 40,
              height: 40,
              borderRadius: 12,
              background: 'linear-gradient(135deg, #2563eb, #1d4ed8)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#ffffff'
            }}
          >
            <Bot size={22} />
          </div>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <h1 style={{ fontFamily: "'Outfit', sans-serif", fontSize: 19, fontWeight: 800, color: '#0f172a' }}>
                NovaCare AI Support
              </h1>
              <span
                style={{
                  fontSize: 10,
                  fontWeight: 700,
                  padding: '2px 8px',
                  borderRadius: 999,
                  background: '#eff6ff',
                  color: '#1d4ed8',
                  border: '1px solid #bfdbfe'
                }}
              >
                CLIENT COMPANY DEMO
              </span>
            </div>
            <p style={{ fontSize: 12, color: '#64748b' }}>
              Simulated Enterprise App • Connected to AETHEL 2-LLM Gateway (8B + 70B)
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          {/* Backend Status Pill */}
          <span
            style={{
              fontSize: 11,
              fontWeight: 700,
              padding: '5px 10px',
              borderRadius: 999,
              background: backendOnline ? '#ecfdf5' : '#fef2f2',
              color: backendOnline ? '#047857' : '#b91c1c',
              border: `1px solid ${backendOnline ? '#a7f3d0' : '#fecaca'}`,
              display: 'flex',
              alignItems: 'center',
              gap: 5
            }}
          >
            {backendOnline ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
            <span>{backendOnline ? 'AETHEL Gateway Live' : 'Check Gateway URL'}</span>
          </span>

          {/* AETHEL ON / OFF Toggle */}
          <button
            type="button"
            onClick={() => setAethelEnabled(!aethelEnabled)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 7,
              padding: '8px 14px',
              borderRadius: 999,
              border: 'none',
              background: aethelEnabled ? '#051f20' : '#dc2626',
              color: aethelEnabled ? '#bbf451' : '#ffffff',
              fontSize: 12,
              fontWeight: 800,
              cursor: 'pointer',
              boxShadow: aethelEnabled ? '0 0 14px rgba(187, 244, 81, 0.3)' : 'none'
            }}
          >
            <Power size={14} />
            <span>{aethelEnabled ? 'AETHEL Gateway: ON' : 'AETHEL Gateway: OFF (All 70B)'}</span>
          </button>

          <button
            type="button"
            onClick={() => setShowSettings(!showSettings)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 5,
              padding: '8px 12px',
              borderRadius: 10,
              background: '#f8fafc',
              border: '1px solid #cbd5e1',
              color: '#334155',
              fontSize: 12,
              fontWeight: 600,
              cursor: 'pointer'
            }}
          >
            <Settings size={14} />
            <span>Gateway Settings</span>
          </button>
        </div>
      </header>

      {/* SETTINGS DRAWER */}
      {showSettings && (
        <div
          style={{
            background: '#ffffff',
            border: '1px solid #cbd5e1',
            borderRadius: 14,
            padding: 16,
            marginBottom: 18,
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
            gap: 12,
            alignItems: 'end'
          }}
        >
          <div>
            <label style={{ fontSize: 11, fontWeight: 700, color: '#475569', display: 'block', marginBottom: 4 }}>
              AETHEL Backend URL (Colab T4 Tunnel / Hugging Face / Localhost)
            </label>
            <input
              type="text"
              value={backendUrl}
              onChange={(e) => setBackendUrl(e.target.value)}
              style={{
                width: '100%',
                padding: '9px 12px',
                borderRadius: 8,
                border: '1px solid #cbd5e1',
                fontSize: 12
              }}
            />
          </div>
          <div>
            <label style={{ fontSize: 11, fontWeight: 700, color: '#475569', display: 'block', marginBottom: 4 }}>
              Optional Groq API Key (Enables real Llama-3.1-8B & 70B answers)
            </label>
            <input
              type="password"
              value={groqKey}
              onChange={(e) => setGroqKey(e.target.value)}
              placeholder="gsk_... (leave blank if using Colab Ollama)"
              style={{
                width: '100%',
                padding: '9px 12px',
                borderRadius: 8,
                border: '1px solid #cbd5e1',
                fontSize: 12
              }}
            />
          </div>
          <div>
            <button
              type="button"
              onClick={() => saveSettings(backendUrl, groqKey)}
              style={{
                padding: '9px 18px',
                borderRadius: 8,
                border: 'none',
                background: '#2563eb',
                color: '#ffffff',
                fontWeight: 700,
                fontSize: 12,
                cursor: 'pointer'
              }}
            >
              Save & Reconnect
            </button>
          </div>
        </div>
      )}

      {/* MAIN SPLIT VIEW: CLIENT CHATBOT (LEFT) + AETHEL X-RAY (RIGHT) */}
      <div className="demo-grid">
        {/* LEFT PANEL: CLIENT COMPANY CHAT APP */}
        <section
          className="chat-panel"
          style={{
            background: '#ffffff',
            border: '1px solid #e2e8f0',
            borderRadius: 18,
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
            boxShadow: '0 8px 24px rgba(15, 23, 42, 0.05)'
          }}
        >
          {/* Quick Test Prompt Chips */}
          <div
            style={{
              padding: '12px 16px',
              borderBottom: '1px solid #f1f5f9',
              background: '#f8fafc',
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              alignItems: 'center'
            }}
          >
            <span style={{ fontSize: 11, fontWeight: 700, color: '#64748b' }}>Try Prompt:</span>
            {QUICK_PROMPTS.map((q) => (
              <button
                key={q.label}
                type="button"
                onClick={() => sendPrompt(q.text)}
                style={{
                  fontSize: 11,
                  fontWeight: 600,
                  padding: '4px 10px',
                  borderRadius: 999,
                  background: '#ffffff',
                  border: '1px solid #cbd5e1',
                  color: '#1e293b',
                  cursor: 'pointer'
                }}
              >
                {q.label}
              </button>
            ))}
          </div>

          {/* Chat Feed */}
          <div style={{ flex: 1, overflowY: 'auto', padding: 18, display: 'flex', flexDirection: 'column', gap: 14 }}>
            {messages.map((m) => (
              <div
                key={m.id}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: m.role === 'user' ? 'flex-end' : 'flex-start'
                }}
              >
                <div
                  style={{
                    maxWidth: '86%',
                    padding: '12px 15px',
                    borderRadius: 14,
                    background: m.role === 'user' ? '#2563eb' : '#f1f5f9',
                    color: m.role === 'user' ? '#ffffff' : '#0f172a',
                    fontSize: 13.5,
                    lineHeight: 1.55,
                    whiteSpace: 'pre-wrap',
                    wordBreak: 'break-word',
                    overflowWrap: 'anywhere'
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4, fontSize: 11, opacity: 0.8 }}>
                    {m.role === 'user' ? <User size={12} /> : <Bot size={12} />}
                    <span style={{ fontWeight: 700 }}>{m.role === 'user' ? 'Customer / Developer' : 'NovaCare AI'}</span>
                    {m.modelUsed && (
                      <span
                        style={{
                          padding: '1px 7px',
                          borderRadius: 999,
                          background: m.tier === 'small_8b' ? '#dcfce7' : m.tier === 'medium_14b' ? '#e0f2fe' : '#fee2e2',
                          color: m.tier === 'small_8b' ? '#166534' : m.tier === 'medium_14b' ? '#075985' : '#991b1b',
                          fontWeight: 700,
                          fontSize: 10
                        }}
                      >
                        {m.modelUsed}
                      </span>
                    )}
                  </div>
                  {m.text}
                </div>
                {m.role === 'assistant' && m.powerW !== undefined && (
                  <div style={{ fontSize: 10.5, color: '#64748b', marginTop: 4, paddingLeft: 4 }}>
                    {m.powerW}W • ${m.costPer1M?.toFixed(2)}/1M tokens • {m.latencyMs} ms
                    {m.liveGenerated ? ' • Live AI Generated' : ''}
                  </div>
                )}
              </div>
            ))}
            <div ref={chatEndRef} />
          </div>

          {/* Chat Input Bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendPrompt();
            }}
            style={{
              padding: 14,
              borderTop: '1px solid #e2e8f0',
              display: 'flex',
              gap: 10,
              background: '#ffffff'
            }}
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask NovaCare AI anything (simple question or complex Python/SQL)..."
              style={{
                flex: 1,
                minWidth: 0,
                padding: '11px 14px',
                borderRadius: 10,
                border: '1px solid #cbd5e1',
                fontSize: 13.5,
                outline: 'none'
              }}
            />
            <button
              type="submit"
              disabled={loading}
              style={{
                padding: '11px 20px',
                borderRadius: 10,
                border: 'none',
                background: '#2563eb',
                color: '#ffffff',
                fontWeight: 700,
                fontSize: 13,
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                cursor: loading ? 'not-allowed' : 'pointer'
              }}
            >
              <Send size={15} />
              <span>{loading ? 'Routing...' : 'Send'}</span>
            </button>
          </form>
        </section>

        {/* RIGHT PANEL: AETHEL UNDER-THE-HOOD X-RAY */}
        <section
          style={{
            background: '#051f20',
            color: '#ffffff',
            borderRadius: 18,
            padding: 20,
            border: '1px solid rgba(187, 244, 81, 0.35)',
            boxShadow: '0 12px 32px rgba(2, 13, 14, 0.35)',
            display: 'flex',
            flexDirection: 'column',
            gap: 16
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <span style={{ fontSize: 10.5, fontWeight: 800, letterSpacing: 1.5, color: '#bbf451' }}>
                AETHEL GATEWAY X-RAY (LIVE)
              </span>
              <h2 style={{ fontFamily: "'Outfit', sans-serif", fontSize: 19, fontWeight: 800, marginTop: 2 }}>
                Behind the Scenes: 2-LLM Routing
              </h2>
            </div>
            <ShieldCheck size={22} color="#bbf451" />
          </div>

          {/* Live Cumulative Session Savings */}
          <div className="xray-2col">
            <div style={{ padding: 12, borderRadius: 12, background: 'rgba(2, 13, 14, 0.75)', border: '1px solid rgba(74, 222, 128, 0.35)' }}>
              <div style={{ fontSize: 10.5, color: '#8EB69B', display: 'flex', alignItems: 'center', gap: 4 }}>
                <Zap size={12} color="#bbf451" /> Session Power Cut
              </div>
              <div style={{ fontSize: 22, fontWeight: 800, color: '#bbf451', marginTop: 2 }}>
                {sessionPowerCutPct}%
              </div>
              <div style={{ fontSize: 10, color: '#4ade80' }}>
                {totalActualW.toFixed(1)}W vs {totalBaselineW.toFixed(1)}W (All 70B)
              </div>
            </div>

            <div style={{ padding: 12, borderRadius: 12, background: 'rgba(2, 13, 14, 0.75)', border: '1px solid rgba(56, 189, 248, 0.35)' }}>
              <div style={{ fontSize: 10.5, color: '#8EB69B', display: 'flex', alignItems: 'center', gap: 4 }}>
                <TrendingDown size={12} color="#38bdf8" /> Session Cost Cut
              </div>
              <div style={{ fontSize: 22, fontWeight: 800, color: '#38bdf8', marginTop: 2 }}>
                {sessionCostCutPct}%
              </div>
              <div style={{ fontSize: 10, color: '#DAF1DE' }}>
                ${totalActualCost.toFixed(2)} vs ${totalBaselineCost.toFixed(2)} /1M rate
              </div>
            </div>
          </div>

          {/* Latest Intercepted Request Breakdown */}
          {latest ? (
            <div style={{ padding: 14, borderRadius: 12, background: 'rgba(11, 43, 38, 0.85)', border: '1px solid rgba(187, 244, 81, 0.3)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 6 }}>
                <span style={{ color: '#bbf451', fontWeight: 800 }}>LAST INTERCEPTED PROMPT</span>
                <span style={{ color: '#8EB69B' }}>{latest.timestamp}</span>
              </div>
              <div style={{ fontSize: 12.5, fontWeight: 700, color: '#FFFFFF', marginBottom: 6 }}>
                Routed to: <span style={{ color: '#bbf451' }}>{latest.model}</span> ({latest.tier})
              </div>
              <div className="xray-2col" style={{ gap: 6, fontSize: 11, color: '#DAF1DE' }}>
                <div>Task: <strong>{latest.task}</strong></div>
                <div>Entropy: <strong>{latest.entropy}</strong></div>
                <div>Power: <strong style={{ color: '#4ade80' }}>{latest.powerW}W</strong> (vs {latest.baselinePowerW}W)</div>
                <div>Cache Reused: <strong style={{ color: '#38bdf8' }}>{latest.cacheTokens} tokens</strong></div>
              </div>
            </div>
          ) : (
            <div style={{ padding: 14, borderRadius: 12, background: 'rgba(2, 13, 14, 0.6)', border: '1px dashed rgba(142, 182, 155, 0.3)', fontSize: 12, color: '#8EB69B', textAlign: 'center' }}>
              Send a message on the left to watch AETHEL intercept, classify, and route between 8B & 70B models live.
            </div>
          )}

          {/* Scrolling Live Intercept Log */}
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: '#8EB69B', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
              <Activity size={13} color="#bbf451" />
              <span>INTERCEPTED REQUEST STREAM ({logs.length})</span>
            </div>
            <div style={{ maxHeight: 240, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 8 }}>
              {logs.map((l) => (
                <div
                  key={l.id}
                  style={{
                    padding: '9px 11px',
                    borderRadius: 10,
                    background: 'rgba(2, 13, 14, 0.75)',
                    border: '1px solid rgba(35, 83, 71, 0.5)',
                    fontSize: 11
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 3 }}>
                    <span style={{ fontWeight: 800, color: l.aethelEnabled ? '#bbf451' : '#fca5a5' }}>
                      {l.aethelEnabled ? `AETHEL → ${l.model}` : 'UNMANAGED → 70B'}
                    </span>
                    <span style={{ color: '#4ade80', fontWeight: 700 }}>
                      {l.savedPct > 0 ? `-${l.savedPct}% Power` : '0% Cut'}
                    </span>
                  </div>
                  <div style={{ color: '#DAF1DE', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    "{l.prompt}"
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
