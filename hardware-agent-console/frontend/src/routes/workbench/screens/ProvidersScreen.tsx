import { useState } from "react";

import { wbApi } from "../wbApi";
import type { ProviderInfo, ScreenProps } from "../wbTypes";
import { CARD, INPUT, ScreenShell, WbBadge, WbButton, WbEmpty, WbError, WbSpinner, errText, useLoad } from "../ui";

interface EditState {
  api_key: string;
  model: string;
  base_url: string;
  make_default: boolean;
}

export function ProvidersScreen({ notify }: ScreenProps) {
  const { data, error, loading, reload } = useLoad(() => wbApi.providers(), []);
  const [editing, setEditing] = useState<string>("");
  const [form, setForm] = useState<EditState>({ api_key: "", model: "", base_url: "", make_default: false });
  const [busy, setBusy] = useState<string>("");
  const [testOut, setTestOut] = useState<Record<string, { ok: boolean; text: string }>>({});
  const [filter, setFilter] = useState("");
  const [cat, setCat] = useState("");

  const openEdit = (p: ProviderInfo) => {
    if (editing === p.id) {
      setEditing("");
      return;
    }
    setEditing(p.id);
    setForm({ api_key: "", model: p.model || "", base_url: p.base_url || "", make_default: false });
  };

  const save = async (p: ProviderInfo) => {
    setBusy(p.id);
    try {
      await wbApi.saveProvider(p.id, {
        api_key: form.api_key.trim() || undefined,
        model: form.model.trim() || undefined,
        base_url: form.base_url.trim() || undefined,
        make_default: form.make_default,
      });
      notify(`已保存 ${p.name_zh || p.name} 配置`, "ok");
      setEditing("");
      setForm({ api_key: "", model: "", base_url: "", make_default: false });
      reload();
    } catch (e) {
      notify(errText(e), "err");
    } finally {
      setBusy("");
    }
  };

  const clearKey = async (p: ProviderInfo) => {
    setBusy(p.id);
    try {
      await wbApi.clearProviderKey(p.id);
      notify(`已清除 ${p.name_zh || p.name} 的 Key`, "ok");
      reload();
    } catch (e) {
      notify(errText(e), "err");
    } finally {
      setBusy("");
    }
  };

  const setDefault = async (p: ProviderInfo) => {
    setBusy(p.id);
    try {
      await wbApi.setDefaultProvider(p.id, p.model || undefined);
      notify(`默认服务商已切换为 ${p.name_zh || p.name}`, "ok");
      reload();
    } catch (e) {
      notify(errText(e), "err");
    } finally {
      setBusy("");
    }
  };

  const test = async (p: ProviderInfo) => {
    setBusy(p.id);
    try {
      const r = await wbApi.testProvider(p.id, p.model || undefined);
      setTestOut((prev) => ({
        ...prev,
        [p.id]: r.ok
          ? { ok: true, text: `连接成功 · ${r.latency_ms ?? 0} ms · ${(r.content || "").slice(0, 120)}` }
          : { ok: false, text: r.error || "测试失败" },
      }));
    } catch (e) {
      setTestOut((prev) => ({ ...prev, [p.id]: { ok: false, text: errText(e) } }));
    } finally {
      setBusy("");
    }
  };

  const categories = Array.from(new Set((data?.providers || []).map((p) => p.category || "其他")));
  const providers = (data?.providers || []).filter((p) => {
    if (cat && (p.category || "其他") !== cat) return false;
    const q = filter.trim().toLowerCase();
    if (!q) return true;
    return `${p.id} ${p.name} ${p.name_zh} ${p.category || ""}`.toLowerCase().includes(q);
  });

  return (
    <ScreenShell
      eyebrow="PROVIDERS · AI 服务商"
      title="AI 服务商与 API Key"
      subtitle={
        data
          ? `默认 ${data.default} · 已配置 ${data.configured.length} / ${data.count} 个全球 AI 服务商（14 家常用置顶）· Key 仅保存在本机，界面只显示掩码`
          : "配置全球 AI 大模型厂商：OpenAI / Claude / Gemini / Grok / DeepSeek / 豆包 / GLM / Kimi / Qwen / Mistral / Llama / Azure / Vertex / OpenRouter / Ollama / vLLM 等 76 家"
      }
      actions={
        <>
          <input
            className={`${INPUT} w-[160px]`}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="筛选服务商"
            aria-label="filter providers"
          />
          <WbButton onClick={reload}>刷新</WbButton>
        </>
      }
    >
      {loading && !data && <WbSpinner label="读取服务商配置…" />}
      {error && <WbError error={error} onRetry={reload} />}
      {data && (
        <div className="mb-2 flex flex-wrap gap-1.5" role="group" aria-label="服务商分类">
          {["", ...categories].map((c) => (
            <button
              key={c || "all"}
              type="button"
              onClick={() => setCat(c)}
              className={`rounded border px-2 py-0.5 font-mono text-[10px] ${
                cat === c
                  ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                  : "border-[#2b3a31] bg-[#131c18] text-[#9fb0a6] hover:border-[#3f7a5f]"
              }`}
            >
              {c || "全部"} {(data.providers || []).filter((p) => !c || (p.category || "其他") === c).length}
            </button>
          ))}
        </div>
      )}
      {data && providers.length === 0 && <WbEmpty title="没有匹配的服务商" />}
      <div className="flex flex-col gap-2">
        {providers.map((p) => {
          const isEditing = editing === p.id;
          const out = testOut[p.id];
          const isDefault = data?.default === p.id;
          return (
            <div key={p.id} className={`${CARD} px-3.5 py-2.5`}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                <div className="flex min-w-[180px] items-center gap-2">
                  <span className="font-mono text-xs text-[#e8efe9]">{p.name_zh || p.name}</span>
                  <span className="font-mono text-[10px] text-[#5f6f67]">{p.id}</span>
                  {p.category && <WbBadge>{p.category}</WbBadge>}
                  {p.featured && <WbBadge tone="lime">推荐</WbBadge>}
                  {isDefault && <WbBadge tone="ok">默认</WbBadge>}
                </div>
                <div className="min-w-0 flex-1 font-mono text-[11px] text-[#9fb0a6]">
                  <span className="text-[#c9f25c]">{p.model || "—"}</span>
                  <span className="mx-1.5 text-[#3a4a42]">·</span>
                  {p.has_key ? (
                    <span className="text-[#7ce8b4]">
                      已配置 {p.key_masked} {p.key_source ? `(${p.key_source})` : ""}
                    </span>
                  ) : (
                    <span className="text-[#f5c26b]">未配置 Key · {p.env.join(" / ")}</span>
                  )}
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                  <WbButton onClick={() => openEdit(p)}>{isEditing ? "收起" : "设置"}</WbButton>
                  <WbButton onClick={() => void test(p)} disabled={busy === p.id || !p.has_key}>
                    {busy === p.id ? "…" : "测试"}
                  </WbButton>
                  <WbButton onClick={() => void setDefault(p)} disabled={busy === p.id || isDefault}>
                    设为默认
                  </WbButton>
                  {p.has_key && (
                    <WbButton variant="danger" onClick={() => void clearKey(p)} disabled={busy === p.id}>
                      清除 Key
                    </WbButton>
                  )}
                </div>
              </div>

              {out && (
                <div
                  className={`mt-2 rounded border px-2.5 py-1.5 font-mono text-[11px] ${
                    out.ok
                      ? "border-[#2c5a45] bg-[#10281f] text-[#7ce8b4]"
                      : "border-[#5c2f2c] bg-[#1c1211] text-[#ff8b82]"
                  }`}
                >
                  {out.ok ? "✓ " : "✗ "}
                  {out.text}
                </div>
              )}

              {isEditing && (
                <div className="mt-3 grid gap-2 border-t border-[#1f2b25] pt-3 md:grid-cols-2">
                  <div className="flex flex-col gap-1">
                    <label className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
                      API Key（留空则保持不变；环境变量 {p.env.join(" / ")} 也可提供）
                    </label>
                    <input
                      className={INPUT}
                      type="password"
                      autoComplete="off"
                      value={form.api_key}
                      onChange={(e) => setForm({ ...form, api_key: e.target.value })}
                      placeholder="sk-…"
                    />
                  </div>
                  <div className="flex flex-col gap-1">
                    <label className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">模型</label>
                    <input
                      className={INPUT}
                      list={`models-${p.id}`}
                      value={form.model}
                      onChange={(e) => setForm({ ...form, model: e.target.value })}
                      placeholder={p.models[0] || "model-id"}
                    />
                    <datalist id={`models-${p.id}`}>
                      {p.models.map((m) => (
                        <option key={m} value={m} />
                      ))}
                    </datalist>
                  </div>
                  <div className="flex flex-col gap-1 md:col-span-2">
                    <label className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
                      Base URL（兼容 OpenAI 协议，可留默认）
                    </label>
                    <input
                      className={INPUT}
                      value={form.base_url}
                      onChange={(e) => setForm({ ...form, base_url: e.target.value })}
                      placeholder={p.default_base_url}
                    />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 md:col-span-2">
                    <label className="flex items-center gap-1.5 font-mono text-[11px] text-[#9fb0a6]">
                      <input
                        type="checkbox"
                        checked={form.make_default}
                        onChange={(e) => setForm({ ...form, make_default: e.target.checked })}
                      />
                      同时设为默认服务商
                    </label>
                    <div className="flex items-center gap-2">
                      {p.docs && (
                        <a
                          href={p.docs}
                          target="_blank"
                          rel="noreferrer"
                          className="font-mono text-[11px] text-[#7ce8b4] hover:underline"
                        >
                          获取 Key ↗
                        </a>
                      )}
                      <WbButton variant="primary" onClick={() => void save(p)} disabled={busy === p.id}>
                        {busy === p.id ? "保存中…" : "保存配置"}
                      </WbButton>
                    </div>
                  </div>
                  {p.notes && <div className="text-[11px] text-[#8a9a91] md:col-span-2">{p.notes}</div>}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </ScreenShell>
  );
}
