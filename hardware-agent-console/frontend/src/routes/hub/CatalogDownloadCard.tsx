import { useEffect, useRef, useState } from "react";

interface DownloadFileInfo {
  name: string;
  group: string;
  bytes: number;
  local_exists: boolean;
}

interface DownloadStatus {
  ok: boolean;
  available: boolean;
  catalog: { total: number; shard_count?: number };
  base_url: string;
  configured: boolean;
  source_kind: string;
  release_tag: string;
  files: DownloadFileInfo[];
  job: {
    status: "idle" | "running" | "done" | "error" | "cancelled";
    current_file: string;
    done_bytes: number;
    total_bytes: number;
    files_done: number;
    files_total: number;
    speed_bps: number;
    percent: number;
    error: string;
    message: string;
  };
}

async function fetchStatus(urlParam = ""): Promise<DownloadStatus> {
  const qs = urlParam ? `?url=${encodeURIComponent(urlParam)}` : "";
  const r = await fetch(`/api/wb/catalog/download/status${qs}`);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return (await r.json()) as DownloadStatus;
}

export function CatalogDownloadCard({ onInstalled }: { onInstalled?: () => void }) {
  const [st, setSt] = useState<DownloadStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [urlInput, setUrlInput] = useState("");
  const [withStudio, setWithStudio] = useState(false);
  const [busy, setBusy] = useState(false);
  const [localErr, setLocalErr] = useState("");
  const wasRunning = useRef(false);

  useEffect(() => {
    let alive = true;
    fetchStatus()
      .then((d) => {
        if (!alive) return;
        setSt(d);
        if (!d.available) setOpen(true);
        if (d.base_url) setUrlInput(d.base_url);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!st || st.job.status !== "running") return;
    let alive = true;
    const timer = setInterval(() => {
      fetchStatus()
        .then((d) => {
          if (!alive) return;
          setSt(d);
        })
        .catch(() => undefined);
    }, 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [st?.job.status]);

  useEffect(() => {
    if (!st) return;
    const running = st.job.status === "running";
    if (wasRunning.current && !running) {
      if (st.job.status === "done") {
        onInstalled?.();
      }
      fetchStatus().then(setSt).catch(() => undefined);
    }
    wasRunning.current = running;
  }, [st, onInstalled]);

  const start = async () => {
    setBusy(true);
    setLocalErr("");
    try {
      const r = await fetch("/api/wb/catalog/download/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: withStudio ? "all" : "core",
          base_url: urlInput.trim(),
          include_studio: withStudio,
          only_missing: true,
        }),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
      const fresh = await fetchStatus(urlInput.trim());
      setSt(fresh);
      wasRunning.current = true;
    } catch (e) {
      setLocalErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    await fetch("/api/wb/catalog/download/cancel", { method: "POST" }).catch(() => undefined);
  };

  if (!st) return null;
  const running = st.job.status === "running";
  const coreFiles = st.files.filter((f) => f.group === "core");
  const coreDone = coreFiles.filter((f) => f.local_exists).length;
  const mb = (n: number) => (n / 1024 / 1024).toFixed(1);

  if (st.available && !open) {
    return (
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#26362d] bg-[#0d1511] px-3 py-2 text-[11px] text-[#8a9a91]">
        <span>
          <span className="mr-2 inline-block h-2 w-2 rounded-full bg-[#7ce8b4]" />
          硬件主库已就绪：<span className="font-mono text-[#c9f25c]">{st.catalog.total.toLocaleString()}</span> 颗料号 · 本地分片 {coreDone}/{coreFiles.length || 14}
        </span>
        <button type="button" onClick={() => setOpen(true)} className="rounded border border-[#2b3a31] px-2 py-0.5 text-[10px] hover:border-[#c9f25c] hover:text-[#c9f25c]">
          按需下载 / 补全管理
        </button>
      </div>
    );
  }

  return (
    <div className="mb-4 rounded-lg border border-[#344b3b] bg-[#0f1813] p-4" data-testid="catalog-download-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-[13px] font-semibold text-[#eef4ef]">
            {st.available ? "硬件库按需下载与分片管理" : "硬件库按需下载（代码包未附带大库文件）"}
          </div>
          <p className="mt-1 text-[11.5px] leading-5 text-[#8a9a91]">
            {st.available
              ? "主库已经在本地了。缺哪个分片就自动补哪个，也可以顺带下载 Studio 官方封装精简库。"
              : "新电脑克隆代码后不带几百 MB 的元件数据。点下面按钮即可从数据发布页自动拉取 729 万元件分片，支持断点续传，下完直接查，不用重启服务。"}
          </p>
        </div>
        {st.available && (
          <button type="button" onClick={() => setOpen(false)} className="text-[11px] text-[#8a9a91] hover:text-[#c9f25c]">
            收起
          </button>
        )}
      </div>

      <div className="mt-3 flex flex-col gap-2 sm:flex-row">
        <input
          value={urlInput}
          onChange={(e) => setUrlInput(e.target.value)}
          placeholder="下载源地址（GitHub 仓库/Release 地址或自建 HTTP 目录地址，留空自动识别 git 远端）"
          className="h-9 flex-1 rounded border border-[#26362d] bg-[#0a0f0c] px-3 font-mono text-[11.5px] text-[#eef4ef] outline-none placeholder:text-[#4d5c54] focus:border-[#c9f25c]"
        />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={running || busy}
          onClick={() => void start()}
          data-testid="catalog-download-start"
          className="rounded bg-[#c9f25c] px-4 py-1.5 text-[12px] font-semibold text-[#0b0e0c] hover:bg-[#d4fa78] disabled:opacity-40"
        >
          {running ? "正在下载…" : st.available ? "补全缺失分片" : "一键下载 729 万硬件库"}
        </button>
        {running && (
          <button type="button" onClick={() => void cancel()} className="rounded border border-[#7a3529] px-3 py-1.5 text-[12px] text-[#ff8b82]">
            取消下载
          </button>
        )}
        <label className="flex items-center gap-1.5 text-[11px] text-[#9fb0a6]">
          <input type="checkbox" checked={withStudio} onChange={(e) => setWithStudio(e.target.checked)} disabled={running} />
          同时下载 Studio 官方封装精简库（+82.6 MB）
        </label>
      </div>

      {!st.configured && !st.available && (
        <div className="mt-2 text-[11px] text-[#e8c468]">
          提示：自动识别下载源为「{st.source_kind}」。如果是你自己的仓库，先把上方输入框填成你的 GitHub Release 地址（形如 https://github.com/用户名/仓库名/releases/download/catalog-v1），点一次就会记住。
        </div>
      )}

      {(running || st.job.status === "done" || st.job.status === "error" || st.job.status === "cancelled") && (
        <div className="mt-3">
          <div className="h-2 w-full overflow-hidden rounded bg-[#16221b]">
            <div className="h-full bg-[#c9f25c] transition-all" style={{ width: `${Math.min(100, st.job.percent)}%` }} />
          </div>
          <div className="mt-1 flex flex-wrap justify-between gap-2 font-mono text-[10.5px] text-[#9fb0a6]">
            <span>
              {st.job.percent.toFixed(1)}% · {mb(st.job.done_bytes)} / {mb(st.job.total_bytes)} MB
              {running ? ` · ${mb(st.job.speed_bps)} MB/s` : ""}
            </span>
            <span>{st.job.current_file ? `当前文件：${st.job.current_file}` : `文件进度 ${st.job.files_done}/${st.job.files_total}`}</span>
          </div>
        </div>
      )}

      {st.job.message && st.job.status !== "running" && (
        <div className={`mt-2 text-[11px] ${st.job.status === "error" ? "text-[#ff8b82]" : "text-[#7ce8b4]"}`}>
          {st.job.message} {st.job.error}
        </div>
      )}
      {localErr && <div className="mt-2 text-[11px] text-[#ff8b82]">✗ {localErr}</div>}

      {coreFiles.length > 0 && (
        <div className="mt-3 grid grid-cols-7 gap-1 text-center font-mono text-[10px]">
          {coreFiles.filter((f) => f.name.endsWith(".lcs")).map((f) => (
            <span
              key={f.name}
              title={`${f.name} (${mb(f.bytes)} MB)`}
              className={`rounded border px-1 py-0.5 ${f.local_exists ? "border-[#2f5c43] text-[#7ce8b4]" : "border-[#2b3a31] text-[#5f6f67]"}`}
            >
              {f.name.slice(5, 8)} {f.local_exists ? "✓" : "—"}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
