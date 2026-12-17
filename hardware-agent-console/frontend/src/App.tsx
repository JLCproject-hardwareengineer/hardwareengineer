import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";

import { queryClient } from "@/api/QueryClient";
import { TooltipProvider } from "@/components/ui/tooltip";
import { router } from "./router";

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={180} skipDelayDuration={80}>
        <RouterProvider router={router} />
      </TooltipProvider>
    </QueryClientProvider>
  );
}

export default App;
