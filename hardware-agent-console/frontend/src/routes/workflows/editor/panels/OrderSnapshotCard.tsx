import { ExternalLinkIcon, LockClosedIcon, ReaderIcon } from "@radix-ui/react-icons";

import type { OrderSnapshot } from "@/api/types";
import { formatCurrency, formatTimeFromIso } from "@/lib/utils";
import { useHardwareGuards } from "../hardware/hooks";

/**
 * Right hardware panel: strictly read-only order snapshot.
 *
 * Safety invariants:
 * - No button, input, switch or select is rendered in this card.
 * - Selection mode is a static label; there is no auto-selection control.
 * - The only action is an external link to JLC for manual confirmation.
 * - No payment / recharge wording or entry point exists anywhere in this card.
 */
export function OrderSnapshotCard() {
  const { snapshot } = useHardwareGuards();
  const order: OrderSnapshot | null = snapshot?.artifacts.order_snapshot ?? null;

  return (
    <section
      className="panel"
      aria-label="订单快照"
      data-testid="order-snapshot-card"
      data-readonly="true"
    >
      <div className="panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-ink text-signal">
            <ReaderIcon className="h-3.5 w-3.5" />
          </div>
          <span className="whitespace-nowrap text-[13px] font-semibold tracking-[-0.01em]">
            订单快照
          </span>
          <span className="eyebrow hidden whitespace-nowrap text-[8px] text-muted 2xl:inline">
            ORDER SNAPSHOT
          </span>
        </div>
        <span className="inline-flex h-[21px] shrink-0 items-center gap-1 rounded-full border border-line bg-white/80 px-2 text-[9px] font-semibold text-ink-soft">
          <LockClosedIcon className="h-2.5 w-2.5 text-muted" />
          只读
        </span>
      </div>

      {!order ? (
        <div className="scroll-slim min-h-0 flex-1 space-y-2.5 overflow-y-auto px-3 py-2.5">
          <div className="h-4 w-40 animate-pulse rounded bg-ink/[0.07]" />
          <div className="h-[66px] animate-pulse rounded-lg border border-line/60 bg-white/50" />
          <div className="h-[102px] animate-pulse rounded-lg border border-line/60 bg-white/50" />
          <div className="text-[10px] text-muted">等待订单参数与购物车快照…</div>
        </div>
      ) : (
        <div
          className="scroll-slim min-h-0 flex-1 overflow-y-auto px-3 py-1.5"
          data-testid="order-snapshot-body"
        >
          {/* Order number */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-baseline gap-2">
              <span className="eyebrow shrink-0 text-[7.5px] text-muted">ORDER NO.</span>
              <span
                data-testid="order-no"
                title={`快照时间 ${formatTimeFromIso(order.snapshot_at)}`}
                className="truncate font-mono text-[13.5px] font-semibold leading-[18px] tracking-[-0.01em] text-ink"
              >
                {order.order_no}
              </span>
            </div>
            <span className="shrink-0 font-mono text-[8px] text-muted">
              {formatTimeFromIso(order.snapshot_at)}
            </span>
          </div>

          {/* Parameter snapshot */}
          <div className="mt-2">
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="eyebrow text-[7.5px] text-muted">参数快照 · PARAMS</span>
              <span
                data-testid="selection-mode"
                data-readonly="true"
                className="inline-flex items-center gap-1 text-[8.5px] font-semibold text-accent-dark"
              >
                <LockClosedIcon className="h-2.5 w-2.5" />
                人工选型 · 只读
              </span>
            </div>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-[3px] rounded-lg border border-line/75 bg-white/75 px-2 py-[5px]">
              {Object.entries(order.params).map(([key, value]) => (
                <div key={key} className="flex min-w-0 items-baseline justify-between gap-2">
                  <dt className="shrink-0 text-[9px] leading-[15px] text-muted">{key}</dt>
                  <dd className="truncate text-[9.5px] font-medium leading-[15px] text-ink" title={value}>
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Cart snapshot */}
          <div className="mt-2">
            <div className="mb-1 flex items-center justify-between">
              <span className="eyebrow text-[7.5px] text-muted">购物车快照 · CART</span>
              <span className="font-mono text-[8px] text-muted">{order.cart.length} ITEMS</span>
            </div>
            <div className="space-y-[3px] px-0.5">
              {order.cart.map((item) => (
                <div key={item.name} className="flex items-baseline justify-between gap-2">
                  <div className="flex min-w-0 flex-1 items-baseline gap-1.5">
                    <span className="shrink-0 text-[9.5px] leading-[14px] text-ink-soft">{item.name}</span>
                    <span className="truncate text-[8.5px] leading-[14px] text-muted">
                      {item.spec ? `${item.spec} · ` : ""}×{item.qty}
                    </span>
                  </div>
                  <span className="shrink-0 font-mono text-[9.5px] leading-[14px] tabular text-ink">
                    {formatCurrency(item.subtotal)}
                  </span>
                </div>
              ))}
            </div>

            <div className="mt-1.5 space-y-[2px] border-t border-dashed border-line pt-1.5">
              <div className="flex items-center justify-between text-[9px] leading-[13px] text-muted">
                <span>
                  物料小计 <span className="font-mono tabular text-ink-soft">{formatCurrency(order.subtotal)}</span>
                </span>
                <span>
                  工程费 <span className="font-mono tabular text-ink-soft">{formatCurrency(order.engineering_fee)}</span>
                </span>
              </div>
              <div className="flex items-baseline justify-between pt-[1px]">
                <span className="text-[10.5px] font-semibold text-ink">预估合计</span>
                <span
                  data-testid="order-total"
                  className="font-mono text-[15px] font-bold leading-[20px] tracking-[-0.02em] tabular text-ink"
                >
                  {formatCurrency(order.total)}
                </span>
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="flex h-[46px] shrink-0 items-center border-t border-line/80 bg-panel px-3">
        {order ? (
          <a
            data-testid="jlc-confirm-link"
            href={order.target_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-lg bg-ink px-3 text-[11.5px] font-semibold text-white transition-colors duration-150 hover:bg-ink-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/45 focus-visible:ring-offset-2 focus-visible:ring-offset-panel"
          >
            打开嘉立创页面人工确认
            <ExternalLinkIcon className="h-3 w-3" />
          </a>
        ) : (
          <span className="inline-flex h-8 w-full items-center justify-center rounded-lg border border-line bg-[#F4F1EA] text-[11px] font-medium text-muted/70">
            打开嘉立创页面人工确认
          </span>
        )}
      </div>
    </section>
  );
}
