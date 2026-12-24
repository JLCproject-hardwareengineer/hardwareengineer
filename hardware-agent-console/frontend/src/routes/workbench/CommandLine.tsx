import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

export function CommandLine({
  onSubmit,
  busy = false,
  placeholder = "输入命令（/help）或直接向 Agent 描述需求…",
  focusKey,
  compact = false,
}: {
  onSubmit: (line: string) => void;
  busy?: boolean;
  placeholder?: string;
  focusKey?: string | number;
  compact?: boolean;
}) {
  const [value, setValue] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const idxRef = useRef<number>(-1);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, [focusKey]);

  const submit = () => {
    const line = value.trim();
    if (!line) return;
    setHistory((h) => [...h.filter((x) => x !== line).slice(-99), line]);
    idxRef.current = -1;
    setValue("");
    onSubmit(line);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      submit();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!history.length) return;
      const next = idxRef.current < 0 ? history.length - 1 : Math.max(0, idxRef.current - 1);
      idxRef.current = next;
      setValue(history[next]);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (idxRef.current < 0) return;
      const next = idxRef.current + 1;
      if (next >= history.length) {
        idxRef.current = -1;
        setValue("");
      } else {
        idxRef.current = next;
        setValue(history[next]);
      }
    }
  };

  return (
    <div
      className={cn(
        "shrink-0 border-t border-[#1d2a23] bg-[#0d1310]",
        compact ? "px-3 py-2" : "px-4 py-2.5 md:px-7",
      )}
    >
      <div className="flex items-center gap-2.5">
        <span className="font-mono text-sm font-semibold text-[#c9f25c]">›</span>
        <input
          ref={inputRef}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          spellCheck={false}
          autoComplete="off"
          placeholder={placeholder}
          aria-label="command line"
          className="h-8 min-w-0 flex-1 bg-transparent font-mono text-[13px] text-[#e8efe9] outline-none placeholder:text-[#4d5c54]"
        />
        {busy ? (
          <span className="flex shrink-0 items-center gap-1.5 font-mono text-[10px] text-[#c9f25c]">
            <span className="h-1.5 w-1.5 animate-soft-pulse rounded-full bg-[#c9f25c]" />
            RUNNING
          </span>
        ) : (
          <span className="hidden shrink-0 font-mono text-[10px] text-[#4d5c54] md:inline">ENTER ↵</span>
        )}
      </div>
    </div>
  );
}
