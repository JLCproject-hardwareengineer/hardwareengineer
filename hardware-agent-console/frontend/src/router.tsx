import { createBrowserRouter, Link, useRouteError } from "react-router-dom";

import { HubPage } from "@/routes/hub/HubPage";
import { LabPage } from "@/routes/lab/LabPage";
import { OpenCodePage } from "@/routes/opencode/OpenCodePage";
import { RootLayout } from "@/routes/root/RootLayout";
import { StudioPage } from "@/routes/studio/StudioPage";
import { WorkbenchPage } from "@/routes/workbench/WorkbenchPage";
import { WorkflowPage } from "@/routes/workflows/WorkflowPage";

function RouteError() {
  const error = useRouteError();
  return (
    <div className="flex h-screen items-center justify-center bg-paper p-6">
      <div className="max-w-[420px] rounded-2xl border border-line bg-panel p-6 text-center shadow-panel">
        <div className="eyebrow text-[8px] text-muted">ROUTE ERROR</div>
        <h1 className="mt-2 text-base font-semibold text-ink">页面加载失败</h1>
        <p className="mt-2 break-words text-xs leading-relaxed text-muted">
          {error instanceof Error ? error.message : "未知路由错误"}
        </p>
        <Link
          to="/"
          className="mt-4 inline-flex h-8 items-center rounded-lg bg-ink px-3 text-xs font-medium text-white hover:bg-ink-soft"
        >
          返回工作台
        </Link>
      </div>
    </div>
  );
}

export const router = createBrowserRouter([
  {
    path: "/wb",
    element: <WorkbenchPage />,
    errorElement: <RouteError />,
  },
  {
    path: "/wb/*",
    element: <WorkbenchPage />,
    errorElement: <RouteError />,
  },
  {
    path: "/studio",
    element: <StudioPage />,
    errorElement: <RouteError />,
  },
  {
    path: "/workflows",
    element: <RootLayout />,
    errorElement: <RouteError />,
    children: [
      {
        index: true,
        element: <WorkflowPage />,
      },
    ],
  },
  {
    path: "/opencode",
    element: <OpenCodePage />,
    errorElement: <RouteError />,
  },
  {
    path: "/lab",
    element: <LabPage />,
    errorElement: <RouteError />,
  },
  {
    path: "/lab/*",
    element: <LabPage />,
    errorElement: <RouteError />,
  },
  {
    path: "/",
    element: <HubPage />,
    errorElement: <RouteError />,
  },
]);
